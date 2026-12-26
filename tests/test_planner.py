import sqlite3
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app import planner
from app.agents.reply_reader import ReplyReading
from app.models import CaseStore, Promise

START, DUE = date(2026, 12, 25), date(2026, 12, 29)
LATE = DUE + timedelta(days=1)  # the first day the promise is broken


def new_case(tmp_path, due=DUE):
    store = CaseStore(tmp_path / "t.db")
    case_id = store.add_refund(Promise("IRCTC", Decimal("845"), due, "Refund in 4 days", False), START)
    return store, store.get(case_id)


def in_state(tmp_path, *steps):
    case = new_case(tmp_path)[1]
    for step in steps:
        case, _ = step(case)
    return case


def due(case):
    return planner.new_day(case, LATE)


def sent(case):
    return planner.message_sent(case, DUE)


def ready(case, level=1):
    return planner.message_ready(case, "Please pay {amount}.", level)


def test_quiet_until_the_promised_day_is_over(tmp_path):
    store, _ = new_case(tmp_path)
    assert planner.run_day(store, DUE) == []  # they still have the whole day
    assert [c.state for c in planner.run_day(store, LATE)] == ["due"]


def test_running_twice_on_one_day_changes_nothing(tmp_path):
    store, case = new_case(tmp_path)
    planner.run_day(store, LATE)
    before = store.history(case.id)
    assert planner.run_day(store, LATE) == []
    assert store.history(case.id) == before


def test_a_late_check_still_catches_the_date(tmp_path):
    store, _ = new_case(tmp_path)
    assert planner.run_day(store, DUE + timedelta(days=30))[0].state == "due"


def test_no_date_asks_the_user_then_watches(tmp_path):
    store, _ = new_case(tmp_path, due=None)
    case = planner.run_day(store, START)[0]
    assert case.state == "needs_you"
    case, _ = planner.set_date(case, DUE, START)
    assert (case.state, case.check_on) == ("watching", DUE)
    assert case.due is None  # your date is not the company's promise


def test_nothing_can_be_sent_without_approval(tmp_path):
    case = new_case(tmp_path)[1]
    for step in ([], [due], [due, ready, sent]):
        with pytest.raises(planner.NotAllowed):
            planner.message_sent(in_state(tmp_path, *step) if step else case, DUE)


def test_silence_after_a_message_asks_again(tmp_path):
    case = in_state(tmp_path, due, ready, sent)
    assert planner.new_day(case, DUE + timedelta(days=2))[0].state == "sent"
    assert planner.new_day(case, DUE + timedelta(days=3))[0].state == "due"


def test_company_saying_paid_does_not_close_the_case(tmp_path):
    case = in_state(tmp_path, due, ready, sent)
    case, _ = planner.reply_received(case, ReplyReading("paid", 0.99), DUE)
    assert case.state == "due"
    assert planner.money_arrived(case)[0].state == "recovered"


def test_new_date_becomes_the_deadline(tmp_path):
    case = in_state(tmp_path, due, ready, sent)
    new = date(2027, 1, 2)
    case, _ = planner.reply_received(case, ReplyReading("new_date", 0.9, new, "by 2 January"), DUE)
    assert (case.state, case.due, case.check_on, case.quote) == ("promised_again", new, new + timedelta(days=1), "by 2 January")
    assert planner.new_day(case, new)[0].state == "promised_again"
    assert planner.new_day(case, new + timedelta(days=1))[0].state == "due"


@pytest.mark.parametrize("reading,state", [
    (ReplyReading("dodge", 0.95), "dodged"),
    (ReplyReading("needs_info", 0.95), "needs_you"),
    (ReplyReading("refused", 0.95), "needs_you"),
    (ReplyReading("dodge", 0.79), "needs_you"),
    (ReplyReading("paid", 0.5), "needs_you"),
    (ReplyReading("new_date", 0.95), "needs_you"),
    (ReplyReading("new_date", 0.95, START), "needs_you"),
])
def test_reply_moves_the_case(tmp_path, reading, state):
    case = in_state(tmp_path, due, ready, sent)
    assert planner.reply_received(case, reading, DUE)[0].state == state


def test_dodge_then_escalation(tmp_path):
    case = in_state(tmp_path, due, ready, sent)
    case, _ = planner.reply_received(case, ReplyReading("dodge", 0.95), DUE)
    case, _ = planner.message_sent(ready(case, level=2)[0], DUE)
    assert (case.state, case.level, case.draft) == ("escalated", 2, "")


def test_escalation_cannot_skip_a_level(tmp_path):
    with pytest.raises(planner.NotAllowed):
        ready(in_state(tmp_path, due), level=2)


def test_a_reply_or_payment_cancels_a_waiting_message(tmp_path):
    case = in_state(tmp_path, due, ready)
    assert planner.money_arrived(case)[0].draft == ""
    case, _ = planner.reply_received(case, ReplyReading("dodge", 0.95), DUE)
    assert (case.state, case.draft) == ("dodged", "")


def test_your_answer_restarts_the_agent_and_is_saved(tmp_path):
    store, case = new_case(tmp_path)
    case, _ = planner.ask_user(due(case)[0], "How much?")
    case, _ = planner.user_answered(case, Decimal("900"), "Ajio")
    store.save(case, DUE, "you said", "900")
    saved = store.get(case.id)
    assert (saved.state, saved.amount, saved.company) == ("due", Decimal("900"), "Ajio")


@pytest.mark.parametrize("finish", [planner.money_arrived, planner.close])
def test_finished_cases_stay_finished(tmp_path, finish):
    case = finish(new_case(tmp_path)[1])[0]
    assert planner.new_day(case, DUE)[0] == case
    with pytest.raises(planner.NotAllowed):
        planner.reply_received(case, ReplyReading("dodge", 0.95), DUE)


def test_day_1_database_still_opens(tmp_path):
    path = tmp_path / "old.db"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE cases (id INTEGER PRIMARY KEY, kind TEXT, state TEXT, company TEXT,"
               " amount TEXT, message_date TEXT, due TEXT, quote TEXT, says_paid INTEGER)")
    db.execute("INSERT INTO cases VALUES (1,'refund','watching','Ajio','10','2026-12-25','2026-12-29','q',0)")
    db.commit()
    db.close()
    assert CaseStore(path).get(1).check_on == LATE
    assert CaseStore(path).get(1).check_on == LATE  # opening it again does not add another day


def test_a_paid_claim_is_checked_at_once(tmp_path):
    store = CaseStore(tmp_path / "t.db")
    store.add_refund(Promise("Ajio", Decimal("5"), START, "Refund credited", True), START)
    assert planner.run_day(CaseStore(tmp_path / "t.db"), START)[0].state == "due"
