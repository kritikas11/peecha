from datetime import date
from types import SimpleNamespace as NS

import pytest

from app.agents import reply_reader
from app.agents.reply_reader import LABELS, read_reply
from app.models import Promise
from app.sarvam_client import CreditLimitReached, Ledger, SarvamClient, SarvamProblem, decision_cost

TODAY = date(2026, 12, 25)


class FakePrism:
    def __init__(self, label="dodge", probability=0.9, options=LABELS):
        rest = (1 - probability) / (len(options) - 1)
        self.probabilities = {o: probability if o == label else rest for o in options}
        self.requests, self.decisions = [], self

    def create(self, **request):
        self.requests.append(request)
        answer = NS(probabilities=self.probabilities)
        return NS(answers={"read_reply": answer}, usage=NS(input_tokens=300))


def make(tmp_path, sdk, **limits):
    return SarvamClient(Ledger(tmp_path / "t.db", **limits), sdk)


def promise(due, sure=True):
    return Promise("", None, due, "quote", False, due_sure=sure)


def test_label_probability_and_cost(tmp_path):
    client = make(tmp_path, FakePrism())
    reading = read_reply("We are looking into it", TODAY, client)
    assert (reading.label, reading.sure) == ("dodge", True)
    assert client.ledger.spent()[0] == pytest.approx(decision_cost(300))


def test_private_details_never_reach_prism(tmp_path):
    sdk = FakePrism()
    read_reply("Dear Asha, call 9876543210. OTP is 482913", TODAY, make(tmp_path, sdk))
    sent = str(sdk.requests)
    assert not any(secret in sent for secret in ("Asha", "9876543210", "482913"))


def test_unmasked_text_is_refused(tmp_path):
    sdk = FakePrism()
    with pytest.raises(TypeError):
        make(tmp_path, sdk).ask_choice("t", "q", LABELS, "Call 9876543210")
    assert not sdk.requests


def test_credit_limit_stops_prism_too(tmp_path):
    sdk = FakePrism()
    with pytest.raises(CreditLimitReached):
        read_reply("hi", TODAY, make(tmp_path, sdk, total=0.0001))
    assert not sdk.requests


def test_answer_with_wrong_options_is_an_error(tmp_path):
    with pytest.raises(SarvamProblem):
        read_reply("hi", TODAY, make(tmp_path, FakePrism(options={"dodge": "", "other": ""})))


@pytest.mark.parametrize("found,due", [
    ([promise(date(2026, 12, 29))], date(2026, 12, 29)),
    ([], None),
    ([promise(None)], None),
    ([promise(date(2026, 12, 29), sure=False)], None),
    ([promise(date(2026, 12, 29)), promise(date(2026, 12, 31))], None),
])
def test_new_date_needs_one_clear_date(tmp_path, monkeypatch, found, due):
    monkeypatch.setattr(reply_reader, "find_promises", lambda *a, **k: found)
    assert read_reply("by 29 December", TODAY, make(tmp_path, FakePrism("new_date"))).due == due


def test_unsure_new_date_does_not_spend_more(tmp_path, monkeypatch):
    monkeypatch.setattr(reply_reader, "find_promises", lambda *a, **k: pytest.fail("should not be called"))
    assert not read_reply("maybe", TODAY, make(tmp_path, FakePrism("new_date", 0.6))).sure
