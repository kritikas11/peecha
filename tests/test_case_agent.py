import json
from dataclasses import replace
from datetime import date
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from app import planner
from app.agents.case_agent import LEVELS, MAX_STEPS, decide, find_rule, standard_message, where_it_stands
from app.agents.fact_check import OPTIONS, blanks_for, fill, problems_in
from app.models import CaseStore, Event, Promise
from app.orchestrator import finished_message, work
from app.privacy import MaskedText
from app.sarvam_client import CreditLimitReached, Ledger, SarvamClient, UnusableAnswer

START, DUE = date(2026, 12, 25), date(2026, 12, 29)
LATE = date(2026, 12, 30)  # the first day the promise is broken
GOOD = "You promised {amount} by {promised_date}. Please tell me when it will reach me."


class FakeSarvam:
    """Plays a list of (tool, text) steps, then repeats the last. Prism gives `sure` to 'supported'."""

    def __init__(self, *steps, sure=0.95):
        self.steps, self.sure, self.requests, self.judged = list(steps), sure, [], []
        self.chat = self.decisions = self

    def completions_v2(self, **request):
        self.requests.append(request)
        name, text = self.steps.pop(0) if len(self.steps) > 1 else self.steps[0]
        field = "question" if name == "ask_user" else "message"
        call = NS(id=f"c{len(self.requests)}", function=NS(name=name, arguments=json.dumps({field: text} if text else {})))
        return NS(choices=[NS(message=NS(content=None, tool_calls=[call]), finish_reason="tool_calls")],
                  usage=NS(prompt_tokens=500, completion_tokens=50))

    def create(self, **request):
        self.judged.append(request)
        rest = (1 - self.sure) / (len(OPTIONS) - 1)
        chances = {name: self.sure if name == "supported" else rest for name in OPTIONS}
        return NS(answers={"fact_check": NS(probabilities=chances)}, usage=NS(input_tokens=300))


def client_for(tmp_path, sdk, **limits):
    return SarvamClient(Ledger(tmp_path / "ledger.db", **limits), sdk)


def new_store(tmp_path, *promises):
    store = CaseStore(tmp_path / "cases.db")
    for promise in promises or [Promise("Amazon", Decimal("1400"), DUE, "Refund in 4 days", False)]:
        store.add_refund(promise, START)
    return store


def run(tmp_path, sdk, today=LATE, **limits):
    store = new_store(tmp_path)
    work(store, today, client_for(tmp_path, sdk, **limits))
    return store, store.get(1)


READ, DRAFT = ("get_case", ""), ("draft_message", GOOD)


def test_message_is_ready_on_the_date_without_you_doing_anything(tmp_path):
    store, case = run(tmp_path, FakeSarvam(READ, DRAFT))
    assert (case.state, case.draft_level) == ("waiting_approval", 1)
    assert "₹1,400 by 29 December 2026" in finished_message(case, LATE)
    assert "sent" not in [event.kind for event in store.history(1)]


@pytest.mark.parametrize("day", [START, DUE])
def test_nothing_happens_until_the_promised_day_is_over(tmp_path, day):
    sdk = FakeSarvam(READ, DRAFT)
    assert run(tmp_path, sdk, today=day)[1].state == "watching"
    assert not sdk.requests


def test_similar_cases_never_mix_their_facts(tmp_path):
    cases = [("Amazon", "1400", 28), ("Amazon", "1200", 30), ("IRCTC", "999.50", 29)]
    store = new_store(
        tmp_path, *(Promise(name, Decimal(amount), date(2026, 12, day), "Refund soon", False) for name, amount, day in cases)
    )
    today = date(2026, 12, 31)
    sdk = FakeSarvam(*[READ, DRAFT] * 3)
    work(store, today, client_for(tmp_path, sdk))
    ready = store.all()
    assert len({case.draft for case in ready}) == 1  # word for word the same message
    for case, (_, amount, day) in zip(ready, cases):
        message = finished_message(case, today)
        assert f"₹{Decimal(amount):,} by {day} December" in message
        assert not any(f"₹{Decimal(other):,}" in message for _, other, _ in cases if other != amount)


@pytest.mark.parametrize("text", [
    GOOD + " It was ₹1,999.", GOOD + " Pay in two days.", GOOD + " Pay by Monday.", GOOD + " Pay by 5 January.",
    GOOD + " {bank}", GOOD + " {Amount}", GOOD + " See www.example.com", GOOD + " [CARD_1]", GOOD + " [ORDER_9]",
    GOOD + " दो दिन १२", "Please pay {amount}.", "You promised by {promised_date}.", "", "x" * 1000,
])
def test_code_rejects_typed_facts(tmp_path, text):
    values = blanks_for(new_store(tmp_path).get(1), DUE)
    assert problems_in(text, values, {"[ORDER_1]": "1", "[CARD_1]": "2"}, True, True)
    assert not problems_in(GOOD + " Order [ORDER_1].", values, {"[ORDER_1]": "1"}, True, True)


def test_one_retry_then_a_standard_message(tmp_path):
    bad = ("draft_message", "Pay ₹1,999 now")
    assert run(tmp_path, FakeSarvam(READ, bad, DRAFT))[1].state == "waiting_approval"
    (tmp_path / "b").mkdir()
    sdk = FakeSarvam(READ, bad, bad, DRAFT)
    store, case = run(tmp_path / "b", sdk)
    assert len(sdk.requests) == 3 and "₹1,999" not in finished_message(case, LATE)
    assert "standard" in store.history(1)[-1].note


def test_a_draft_prism_is_unsure_about_never_passes(tmp_path):
    assert run(tmp_path, FakeSarvam(READ, DRAFT, sure=0.79))[1].draft not in ("", GOOD)


def test_the_loop_always_ends(tmp_path):
    sdk = FakeSarvam(READ)
    assert run(tmp_path, sdk)[1].state == "waiting_approval"
    assert len(sdk.requests) == MAX_STEPS


def test_escalation_needs_an_earlier_message(tmp_path):
    sdk = FakeSarvam(READ, ("propose_escalation", GOOD))
    assert run(tmp_path, sdk)[1].draft_level == 1  # the standard message, not an escalation
    assert [tool["function"]["name"] for tool in sdk.requests[0]["tools"]] == ["get_case"]
    names = [tool["function"]["name"] for tool in sdk.requests[1]["tools"]]
    assert "propose_escalation" not in names and not any("send" in name for name in names)


def test_escalation_goes_up_one_level(tmp_path):
    store, case = run(tmp_path, FakeSarvam(READ, DRAFT))
    store.save(planner.message_sent(case, DUE)[0], DUE, "sent", "x")
    later = date(2027, 1, 2)
    work(store, later, client_for(tmp_path, FakeSarvam(READ, ("look_up_rule", ""), ("propose_escalation", GOOD + " {rule}"))))
    case = store.get(1)
    assert LEVELS[case.draft_level] == "the grievance officer"
    assert "within 48 hours" in finished_message(case, later)


def test_after_the_last_level_it_stops_without_spending(tmp_path):
    store = new_store(tmp_path)
    store.save(replace(store.get(1), level=3, state="due"), DUE, "due", "No answer")
    sdk = FakeSarvam(READ)
    work(store, LATE, client_for(tmp_path, sdk))
    assert store.get(1).state == "needs_you" and not sdk.requests


def test_unknown_amount_asks_you_and_costs_nothing(tmp_path):
    store = new_store(tmp_path, Promise("Myntra", None, DUE, "Refund soon", False))
    sdk = FakeSarvam(READ, DRAFT)
    work(store, LATE, client_for(tmp_path, sdk))
    assert store.get(1).state == "needs_you" and not sdk.requests
    case, _ = planner.user_answered(store.get(1), Decimal("1000"))
    store.save(case, DUE, "you said", "1000")
    work(store, LATE, client_for(tmp_path, sdk))
    assert "₹1,000" in finished_message(store.get(1), LATE)


def test_agent_may_not_ask_for_secrets(tmp_path):
    store = new_store(tmp_path)
    store.save(replace(store.get(1), state="dodged"), DUE, "reply", "Tell us more.")
    steps = READ, ("ask_user", "What is the OTP?"), ("ask_user", "Which item was it?")
    work(store, LATE, client_for(tmp_path, FakeSarvam(*steps)))
    assert store.history(1)[-1].note == "Which item was it?"


def test_private_details_are_hidden_but_come_back_in_your_message(tmp_path):
    store = new_store(tmp_path, Promise("Amazon", Decimal("10"), DUE, "Dear Asha, refund for order 171-1234567-1234567", False))
    sdk = FakeSarvam(READ, ("draft_message", GOOD + " Order [ORDER_1]."))
    work(store, LATE, client_for(tmp_path, sdk))
    sent = str(sdk.requests) + str(sdk.judged)
    assert "Asha" not in sent and "171-1234567" not in sent
    assert "171-1234567-1234567" in finished_message(store.get(1), LATE)


def test_a_failure_leaves_the_case_for_next_time(tmp_path):
    store = new_store(tmp_path)
    with pytest.raises(CreditLimitReached):
        work(store, LATE, client_for(tmp_path, FakeSarvam(READ), total=0.0001))
    assert store.get(1).state == "due"


def test_an_answer_without_a_tool_is_a_clean_error(tmp_path):
    sdk = FakeSarvam(READ)
    sdk.completions_v2 = lambda **_: NS(
        choices=[NS(message=NS(content="hi", tool_calls=None), finish_reason="stop")], usage=None)
    client = client_for(tmp_path, sdk)
    with pytest.raises(UnusableAnswer, match="tool call"):
        client.ask_tool("t", "i", MaskedText("x"), [], [])
    assert decide(new_store(tmp_path).get(1), [], DUE, client).standard  # other cases can go on


def test_unmasked_tool_text_is_refused(tmp_path):
    with pytest.raises(TypeError):
        client_for(tmp_path, FakeSarvam(READ)).ask_tool("t", "i", "Call 9876543210", [], [])


def test_paid_claim_is_not_shown_as_a_promised_date(tmp_path):
    case = new_store(tmp_path, Promise("Ajio", Decimal("5"), START, "Refund credited", True)).get(1)
    assert "promised_date" not in blanks_for(case, DUE)


def test_rules_only_for_companies_we_are_sure_about():
    assert find_rule("Amazon India") and find_rule("Flipkart.com")
    assert find_rule("IRCTC") is None and find_rule("") is None
    with pytest.raises(ValueError):
        fill("{rule}", {})


@pytest.mark.parametrize("events,words", [
    ([], "FIRST message"),
    ([("sent", "x")], "not answered"),
    ([("sent", "x"), ("reply", planner.DODGE_NOTE)], "gave no date"),
    ([("sent", "x"), ("reply", planner.DODGE_NOTE), ("sent", "y"), ("due", "No answer")], "not answered"),
    ([("sent", "x"), ("reply", planner.NEW_DATE_NOTE + " 2027-01-02."), ("due", "date")], "second promise"),
])
def test_code_knows_whether_the_company_answered(events, words):
    assert words in where_it_stands([Event(DUE, kind, note) for kind, note in events])


def test_a_reply_that_never_came_cannot_be_mentioned(tmp_path):
    values = blanks_for(new_store(tmp_path).get(1), DUE)
    draft = GOOD + " Your last reply gave no date."
    assert problems_in(draft, values, {}, False, True)
    assert not problems_in(draft, values, {}, True, True)
    assert problems_in(GOOD + " You have not answered yet.", values, {}, False, False)
    assert not problems_in(GOOD + " You have not answered yet.", values, {}, False, True)
    assert problems_in(GOOD + " The customer is waiting.", values, {}, True, True)
    assert not problems_in(GOOD + " I wrote to the customer support team.", values, {}, True, True)


def test_days_late_cannot_be_used_for_something_else(tmp_path):
    values = blanks_for(new_store(tmp_path).get(1), date(2027, 1, 5))
    assert problems_in(GOOD + " No answer in {days_late}.", values, {}, True, True)
    assert not problems_in(GOOD + " It is {days_late} late.", values, {}, True, True)


@pytest.mark.parametrize("level", [1, 2, 3])
@pytest.mark.parametrize("due,paid", [(DUE, False), (None, False), (START, True)])
@pytest.mark.parametrize("last", [None, "sent", planner.DODGE_NOTE, planner.NEW_DATE_NOTE, planner.PAID_NOTE])
def test_standard_messages_always_pass_our_own_checks(tmp_path, level, due, paid, last):
    case = new_store(tmp_path, Promise("Amazon", Decimal("5"), due, "q", paid)).get(1)
    events = [] if last is None else [Event(DUE, "sent", "x")]
    if last not in (None, "sent"):
        events.append(Event(DUE, "reply", last))
    today = date(2027, 1, 5)
    values = blanks_for(case, today, find_rule("Amazon")["text"])
    text = standard_message(case, events, today, level)
    assert not problems_in(text, values, {}, last not in (None, "sent"), last is not None, level < 3)
    fill(text, values)


def test_the_same_level_is_not_asked_a_third_time(tmp_path):
    store = new_store(tmp_path)
    store.save(replace(store.get(1), level=1, tries=2, state="due"), DUE, "due", "No answer")
    sdk = FakeSarvam(READ, ("propose_escalation", GOOD))
    work(store, LATE, client_for(tmp_path, sdk))
    names = [tool["function"]["name"] for tool in sdk.requests[1]["tools"]]
    assert "draft_message" not in names and store.get(1).draft_level == 2


def test_a_second_broken_promise_goes_up_a_level(tmp_path):
    store = new_store(tmp_path)
    store.save(replace(store.get(1), level=1, tries=1, state="due"), DUE, "sent", "x")
    store.save(store.get(1), DUE, "reply", planner.NEW_DATE_NOTE + " 2026-12-30.")
    sdk = FakeSarvam(READ, ("draft_message", GOOD))
    work(store, date(2026, 12, 31), client_for(tmp_path, sdk))
    names = [tool["function"]["name"] for tool in sdk.requests[1]["tools"]]
    assert "draft_message" not in names and store.get(1).draft_level == 2


def test_tries_start_again_at_a_new_level(tmp_path):
    case = replace(new_store(tmp_path).get(1), level=1, tries=2, state="waiting_approval", draft="x", draft_level=2)
    assert planner.message_sent(case, DUE)[0].tries == 1


def test_helpline_is_never_addressed_as_the_company(tmp_path):
    values = blanks_for(new_store(tmp_path).get(1), DUE)
    about = "{company} promised {amount} by {promised_date}. Please help me."
    assert problems_in(GOOD, values, {}, True, True, to_company=False)
    assert not problems_in(about, values, {}, True, True, to_company=False)


def test_questions_never_show_a_blank(tmp_path):
    store = new_store(tmp_path)
    store.save(replace(store.get(1), state="dodged"), DUE, "reply", "Tell us more.")
    work(store, LATE, client_for(tmp_path, FakeSarvam(READ, ("ask_user", "Did {amount} come in cash?"))))
    assert store.history(1)[-1].note == "Did ₹1,400 come in cash?"


def test_your_new_information_is_not_dropped_silently(tmp_path):
    store = new_store(tmp_path)
    for expected in ("needs_you", "waiting_approval"):  # asks once, then writes the standard message
        store.save(replace(store.get(1), state="due"), DUE, "you said", "They have my receipt.")
        work(store, LATE, client_for(tmp_path, FakeSarvam(READ, ("draft_message", "Pay 5 now"))))
        assert store.get(1).state == expected


ASKS_FOR_PERSON = "You promised {amount} by {promised_date}. Please give me the name of a person."


def test_first_message_does_not_demand_a_person(tmp_path):
    store, case = run(tmp_path, FakeSarvam(READ, ("draft_message", ASKS_FOR_PERSON), DRAFT))
    assert case.draft == GOOD
    store.save(planner.message_sent(case, LATE)[0], LATE, "sent", "x")
    work(store, date(2027, 1, 2), client_for(tmp_path, FakeSarvam(READ, ("draft_message", ASKS_FOR_PERSON))))
    assert store.get(1).draft == ASKS_FOR_PERSON  # fine in the second message


def test_you_can_ask_for_a_person_in_the_first_message(tmp_path):
    store = new_store(tmp_path)
    store.save(replace(store.get(1), state="due"), LATE, "you said", "Ask for a manager.")
    work(store, LATE, client_for(tmp_path, FakeSarvam(READ, ("draft_message", ASKS_FOR_PERSON))))
    assert store.get(1).draft == ASKS_FOR_PERSON


def test_standard_message_starts_gentle_and_gets_firmer(tmp_path):
    case = new_store(tmp_path).get(1)
    assert "person" not in standard_message(case, [], LATE, 1)
    assert "person" in standard_message(case, [Event(LATE, "sent", "x")], LATE, 1)
