from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from app import planner, trials, updates
from app.agents.case_agent import broke_second_promise, standard_message
from app.agents.fact_check import blanks_for, fill, problems_in
from app.agents.proof_reader import OPTIONS, amount_charged
from app.agents.trial_finder import find_trials
from app.models import CaseStore, Event
from app.orchestrator import run_day
from app.sarvam_client import Ledger, SarvamClient, SarvamProblem
from tests.test_case_agent import READ, FakeSarvam
from tests.test_web import page

START, CHARGE = date(2026, 12, 25), date(2027, 1, 5)


def new_trial(tmp_path, charge=CHARGE, today=START):
    store = CaseStore(tmp_path / "t.db")
    store.add_trial("Netflix", Decimal("499"), charge, "Free until 5 Jan", trials.first_reminder(charge, today), today)
    return store, store.get(1)


def reminders(store):
    return [event.day for event in store.history(1) if event.kind == "reminder"]


def live(store, first, last):
    for passed in range((last - first).days + 1):
        run_day(store, first + timedelta(days=passed))


def test_reminds_three_days_and_one_day_before_then_the_day_after(tmp_path):
    store, _ = new_trial(tmp_path)
    live(store, START, date(2027, 1, 20))
    assert reminders(store) == [date(2027, 1, 2), date(2027, 1, 4), date(2027, 1, 6)]
    assert store.get(1).state == "decision_needed"  # it never decides for you


def test_a_late_trial_is_raised_at_once(tmp_path):
    store, _ = new_trial(tmp_path, charge=date(2026, 12, 26))
    live(store, START, date(2026, 12, 30))
    assert reminders(store) == [START, date(2026, 12, 27)]


def test_a_laptop_that_was_off_gets_one_reminder_not_three(tmp_path):
    store, _ = new_trial(tmp_path)
    run_day(store, date(2027, 1, 10))
    assert len(reminders(store)) == 1 and "already" in store.history(1)[-1].note


def test_no_reminders_after_keep(tmp_path):
    store, case = new_trial(tmp_path)
    store.save(trials.keep(case)[0], START, "you said", "keep")
    live(store, START, date(2027, 1, 20))
    assert reminders(store) == []


def test_after_a_cancel_it_only_asks_about_the_charge(tmp_path):
    store, case = new_trial(tmp_path)
    case = trials.cancelled(trials.cancel(case, START)[0], START, "It is cancelled.")[0]
    store.save(case, START, "proof", "x")
    live(store, START, date(2027, 1, 20))
    assert reminders(store) == [date(2027, 1, 6)] and store.get(1).state == "check_charge"
    assert trials.not_charged(store.get(1))[0].state == "safe"


def test_choosing_cancel_without_doing_it_still_reminds(tmp_path):
    store, case = new_trial(tmp_path)
    store.save(trials.cancel(case, START)[0], START, "you said", "cancel")
    live(store, START, date(2027, 1, 20))
    assert len(reminders(store)) == 3 and store.get(1).state == "cancelling"


def test_a_charge_before_the_cancellation_is_not_called_wrong(tmp_path):
    case = trials.cancelled(trials.cancel(new_trial(tmp_path)[1], START)[0], date(2027, 1, 6))[0]
    with pytest.raises(planner.NotAllowed, match="fair charge"):
        trials.charged(case, CHARGE, date(2027, 1, 7))
    with pytest.raises(planner.NotAllowed):
        trials.charged(case, date(2027, 1, 9), date(2027, 1, 7))


def test_refund_steps_do_not_touch_trials_and_the_other_way_round(tmp_path):
    _, case = new_trial(tmp_path)
    for step in (planner.money_arrived, planner.close):
        with pytest.raises(planner.NotAllowed):
            step(case)
    with pytest.raises(planner.NotAllowed):
        trials.keep(replace(case, kind="refund"))


@pytest.mark.parametrize("name,known", [
    ("ChatGPT Plus", True), ("OpenAI", True), ("Google AI Pro", True), ("Gemini", True), ("NETFLIX", True),
    ("Spotify", False), ("", False),
])
def test_cancel_steps_only_for_services_we_read_about(name, known):
    steps = trials.cancel_steps(name)
    assert bool(steps) == known and (not known or steps["source"].startswith("https://"))


# --- finding trials ---

class FakeClient:
    def __init__(self, **item):
        self.item = {"service": "Netflix", "quote": "Netflix", "price_text": "", "status": "running", "length_text": "",
                     "start_text": "", "when_text": "", "when_type": "none", "when_number": None, "when_date": None} | item

    def ask_json(self, *_):
        return {"subscriptions": [self.item]}


def charge_day(message, **item):
    [trial] = find_trials(message, START, FakeClient(**item))
    return trial.due


@pytest.mark.parametrize("message,item,day", [
    ("Netflix ends 5 January", {"when_text": "5 January", "when_type": "date", "when_date": "2027-02-05"}, CHARGE),
    ("Netflix free for 3 months", {"length_text": "3 months"}, date(2027, 3, 25)),
    ("Netflix 14 day trial from 20 December", {"length_text": "14 day", "start_text": "20 December"}, date(2027, 1, 3)),
    ("Netflix 3 महीने free from today", {"length_text": "3 महीने", "start_text": "today"}, date(2027, 3, 25)),
    ("Netflix kal", {"when_text": "kal", "when_type": "days", "when_number": 1}, date(2026, 12, 26)),
    ("Netflix in 2 weeks", {"when_text": "2 weeks", "when_type": "days", "when_number": 14}, date(2027, 1, 8)),
    ("Netflix someday", {"when_text": "someday"}, None),
])
def test_charge_day(message, item, day):
    assert charge_day(message, **item) == day


def test_two_dates_that_disagree_ask_you():
    [trial] = find_trials("Netflix 14 day trial, ends tomorrow", START,
                          FakeClient(length_text="14 day", when_text="tomorrow", when_type="days", when_number=1))
    assert trial.due == date(2026, 12, 26) and any("right?" in question for question in trial.to_check)


def test_invitations_and_invented_quotes_are_dropped():
    assert find_trials("Netflix", START, FakeClient(status="invitation")) == []
    assert find_trials("Netflix", START, FakeClient(quote="Pay Rs 9,999")) == []


@pytest.mark.parametrize("text,amount", [
    ("Rs. 499 debited for Netflix", "499"), ("₹1,499.50 paid", "1499.50"), ("Rs 499 paid. Balance Rs 2,000", None), ("Paid", None),
])
def test_amount_charged(text, amount):
    assert amount_charged(text) == (Decimal(amount) if amount else None)


# --- a wrong charge becomes a refund case ---

def wrong_charge(tmp_path, proof="It is cancelled."):
    store, case = new_trial(tmp_path)
    case = trials.cancelled(trials.cancel(case, START)[0], START, proof)[0]
    return store, store.get(store.add_wrong_charge(case, Decimal("499"), CHARGE, date(2027, 1, 6)))


@pytest.mark.parametrize("level", [1, 2, 3])
@pytest.mark.parametrize("due", [None, date(2027, 1, 8)])
@pytest.mark.parametrize("proof", ["", "It is cancelled."])
@pytest.mark.parametrize("last", [None, "sent", planner.DODGE_NOTE, planner.NEW_DATE_NOTE, planner.PAID_NOTE])
def test_standard_wrong_charge_messages_pass_our_checks(tmp_path, level, due, proof, last):
    case = replace(wrong_charge(tmp_path, proof)[1], due=due)
    today = date(2027, 1, 10)
    events = [Event(today, "charge", "x")] + ([Event(today, "sent", "x")] if last else [])
    if last not in (None, "sent"):
        events.append(Event(today, "reply", last))
    values = blanks_for(case, today)
    text = standard_message(case, events, today, level)
    assert not problems_in(text, values, {}, last not in (None, "sent"), last is not None, level < 3)
    message = fill(text, values)
    assert "25 December 2026" in message and "5 January 2027" in message
    assert ("can share it" in message) == bool(proof)
    assert ("promised" in message) == bool(due)


def test_the_first_date_after_a_wrong_charge_is_not_a_second_promise():
    charge, sent = Event(START, "charge", "x"), Event(START, "sent", "x")
    reply = Event(START, "reply", planner.NEW_DATE_NOTE + " 2027-01-08.")
    assert not broke_second_promise([charge, sent, reply])
    assert broke_second_promise([charge, sent, reply, sent, reply])


# --- the page ---

CASE = {"kind": "trial", "company": "Netflix", "amount": "499", "due": "2027-01-05", "quote": "Free until 5 Jan", "personality": "pays"}
WRONG = "You charged {amount} on {charged_date} after I cancelled on {cancelled_date}. Please return it."


def with_proof_reader(sdk, label="confirmed"):
    judge = sdk.create

    def create(**request):
        if "read_proof" in request["questions"]:
            chances = {name: 0.96 if name == label else 0.02 for name in OPTIONS}
            return NS(answers={"read_proof": NS(probabilities=chances)}, usage=NS(input_tokens=9))
        return judge(**request)

    sdk.create = create
    return sdk


def test_story_from_trial_to_refund_case(tmp_path):
    web = page(tmp_path, sdk=with_proof_reader(FakeSarvam(READ, ("draft_message", WRONG))))
    web.post("/api/cases", json=CASE)
    state = web.post("/api/skip", json={"until_needed": True}).json()
    assert (state["today"], state["cases"][0]["state"]) == ("2027-01-02", "decision_needed")
    assert web.post("/api/cases/1/cancel", json={}).json()["cases"][0]["steps"]["service"] == "Netflix"
    case = web.post("/api/cases/1/proof", json={"text": "Your plan is cancelled."}).json()["cases"][0]
    assert (case["state"], case["proof"]) == ("cancelled", "Your plan is cancelled.")
    state = web.post("/api/skip", json={"until_needed": True}).json()
    assert (state["today"], state["cases"][0]["state"]) == ("2027-01-06", "check_charge")
    trial, refund = web.post("/api/cases/1/charged", json={"text": "Rs 499 paid to Netflix", "day": "2027-01-05"}).json()["cases"]
    assert (trial["state"], refund["state"], refund["proof"]) == ("charged", "waiting_approval", "Your plan is cancelled.")
    assert refund["message"] == "You charged ₹499 on 5 January 2027 after I cancelled on 2 January 2027. Please return it."
    assert not refund["needs_date"]


def test_a_doubtful_proof_is_not_saved(tmp_path):
    web = page(tmp_path, sdk=with_proof_reader(FakeSarvam(READ), "not_yet"))
    web.post("/api/cases", json=CASE)
    web.post("/api/cases/1/cancel", json={})
    assert web.post("/api/cases/1/proof", json={"text": "We got your request."}).status_code == 400
    case = web.post("/api/cases/1/no_proof", json={}).json()["cases"][0]
    assert (case["state"], case["proof"]) == ("cancelled", "")


def test_a_trial_needs_a_date(tmp_path):
    assert page(tmp_path).post("/api/cases", json=CASE | {"due": None}).status_code == 400


def test_language_is_your_choice(tmp_path):
    web = page(tmp_path)
    web.post("/api/cases", json=CASE)
    state = web.get("/api/state").json()
    assert (state["language"], state["cases"][0]["update"]) == ("", "")  # nothing is assumed
    assert web.post("/api/speak/1").status_code == 400
    assert web.post("/api/language", json={"language": "xx"}).status_code == 422
    case = web.post("/api/language", json={"language": "hi"}).json()["cases"][0]
    assert "₹499" in case["update"] and "5 जनवरी" in case["update"]


def test_every_state_has_an_update_in_every_language(tmp_path):
    trial, refund = new_trial(tmp_path)[1], wrong_charge(tmp_path / "b")[1]
    groups = [(trial, trials.NEXT_STEP), (refund, planner.NEXT_STEP)]
    for case, states in groups:
        for state in states:
            for language in updates.LANGUAGES:
                text = updates.update(replace(case, state=state, amount=None, check_on=CHARGE), [], START, language)
                assert text and "{" not in text and "None" not in text


# --- voice, screenshots and the record of what left ---

class FakeMedia:
    def __init__(self, status="completed"):
        self.text_to_speech = self.doc_ai = self
        self.status, self.calls = status, []

    def convert(self, **request):
        self.calls.append(request)
        return NS(audios=["UklGRg=="])

    def parse(self, **request):
        self.calls.append(request)
        return NS(job_id="j")

    def get_status(self, **_):
        return NS(status=self.status)

    def get_results(self, **_):
        blocks = [NS(text="in 4 days", reading_order=2), NS(text="<b>Refund</b>", reading_order=1)]
        return NS(documents=[NS(pages=[NS(blocks=blocks)])])


PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 50


def test_voice_speaks_the_finished_sentence_once(tmp_path):
    sdk = FakeMedia()
    web = page(tmp_path, sdk=sdk)
    web.post("/api/cases", json=CASE)
    web.post("/api/language", json={"language": "hinglish"})
    for _ in range(2):
        answer = web.post("/api/speak/1")
        assert answer.content == b"RIFF" and answer.headers["content-type"] == "audio/wav"
    assert len(sdk.calls) == 1 and "काटेगा" in sdk.calls[0]["text"]


def test_screenshot_becomes_text(tmp_path):
    web = page(tmp_path, sdk=FakeMedia())
    assert web.post("/api/screenshot", content=PNG).json()["text"].split() == ["Refund", "in", "4", "days"]
    [call] = web.get("/api/left").json()["calls"]
    assert call["purpose"] == "read_screenshot" and "cannot be hidden" in call["sent"]


@pytest.mark.parametrize("body", [b"GIF89a", b"", PNG + b"x" * (5 * 1024 * 1024)])
def test_wrong_pictures_cost_nothing(tmp_path, body):
    sdk = FakeMedia()
    assert page(tmp_path, sdk=sdk).post("/api/screenshot", content=body).status_code == 400
    assert not sdk.calls


def test_an_unreadable_picture_is_a_clean_error(tmp_path):
    client = SarvamClient(Ledger(tmp_path / "l.db"), FakeMedia("failed"))
    with pytest.raises(SarvamProblem, match="paste the text"):
        client.read_screenshot(PNG, "png")


def test_secrets_and_account_numbers_never_appear_in_what_left(tmp_path):
    class Finder(FakeSarvam):
        def completions_v2(self, **request):
            body = '{"refunds": [], "subscriptions": []}'
            return NS(choices=[NS(message=NS(content=body), finish_reason="stop")], usage=None)

    web = page(tmp_path, sdk=Finder(READ))
    web.post("/api/find", json={"text": "Dear Asha, OTP is 482913. Refund to A/c 123456789012 for order 171-1234567-1234567."})
    left = web.get("/api/left").text
    assert len(web.get("/api/left").json()["calls"]) == 2 and "[ORDER_1]" in left
    assert not any(secret in left for secret in ("482913", "123456789012", "Asha", "171-1234567"))
    assert web.get("/left").status_code == 200 and web.get("/left.js").status_code == 200
