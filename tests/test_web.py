from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.agents.reply_reader import LABELS
from app.main import DEMO_START, Desk, make_app
from app.models import CaseStore
from app.sarvam_client import Ledger, SarvamClient
from tests.test_case_agent import DRAFT, READ, FakeSarvam

HEADERS = {"X-Peecha": "1"}
CASE = {"company": "IRCTC", "amount": "845", "due": "2026-12-29", "quote": "Refund in 4 days", "personality": "silent"}


def page(tmp_path, demo=True, sdk=None):
    client = SarvamClient(Ledger(tmp_path / "ledger.db"), sdk or FakeSarvam(*[READ, DRAFT] * 9))
    desk = Desk(CaseStore(tmp_path / "cases.db"), client, demo)
    return TestClient(make_app(desk), base_url="http://localhost", headers=HEADERS)


def test_story_from_promise_to_one_tap(tmp_path):
    web = page(tmp_path)
    assert web.post("/api/cases", json=CASE).json()["cases"][0]["state"] == "watching"
    state = web.post("/api/skip", json={"until_needed": True}).json()
    case = state["cases"][0]
    assert (state["today"], case["state"]) == ("2026-12-30", "waiting_approval")
    assert "₹845 by 29 December 2026" in case["message"]
    case = web.post("/api/cases/1/send", json={}).json()["cases"][0]
    assert case["state"] == "sent" and "₹845" in case["history"][-1]["note"]
    assert web.post("/api/cases/1/paid", json={}).json()["cases"][0]["state"] == "recovered"


def test_other_websites_are_refused(tmp_path):
    web = page(tmp_path)
    assert web.post("/api/cases", json=CASE, headers={"X-Peecha": ""}).status_code == 403
    assert web.get("/api/state", headers={"Host": "evil.example"}).status_code == 400


def test_real_mode_has_no_pretend_days_or_companies(tmp_path):
    web = page(tmp_path, demo=False)
    assert web.post("/api/skip", json={"days": 1}).status_code == 400
    state = web.get("/api/state").json()
    assert state["today"] == date.today().isoformat() and not state["personalities"]


@pytest.mark.parametrize("path,body", [
    ("/api/cases/1/send", {}), ("/api/cases/9/paid", {}), ("/api/cases/1/nonsense", {}),
    ("/api/cases/1/answer", {}), ("/api/cases/1/reply", {"text": " "}),
])
def test_wrong_steps_explain_themselves(tmp_path, path, body):
    web = page(tmp_path)
    web.post("/api/cases", json=CASE)
    answer = web.post(path, json=body)
    assert answer.status_code == 400 and answer.json()["error"]


def test_secrets_are_not_saved(tmp_path):
    web = page(tmp_path)
    web.post("/api/cases", json=CASE | {"quote": "Refund soon. OTP is 482913"})
    assert "482913" not in web.get("/api/state").text


def test_page_files_load(tmp_path):
    web = page(tmp_path)
    for path in ("/", "/app.js", "/style.css"):
        assert web.get(path).status_code == 200
    assert "IRCTC" in web.get("/api/sample").json()["text"]


def test_pretend_reply_arrives_the_next_day(tmp_path):
    from types import SimpleNamespace as NS

    sdk = FakeSarvam(*[READ, DRAFT] * 9)
    judge = sdk.create

    def create(**request):
        if "read_reply" in request["questions"]:
            chances = {label: 0.95 if label == "dodge" else 0.0125 for label in LABELS}
            return NS(answers={"read_reply": NS(probabilities=chances)}, usage=NS(input_tokens=9))
        return judge(**request)

    sdk.create = create
    web = page(tmp_path, sdk=sdk)
    web.post("/api/cases", json=CASE | {"personality": "dodger", "due": DEMO_START.isoformat()})
    web.post("/api/skip", json={"days": 1})
    web.post("/api/cases/1/send", json={})
    case = web.post("/api/skip", json={"days": 1}).json()["cases"][0]
    assert "reply" in [event["kind"] for event in case["history"]] and case["state"] == "waiting_approval"
