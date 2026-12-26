"""Planner: decides WHEN something must happen to a refund case.

Plain code, not AI: dates must be exact, free and testable. It never contacts
anyone. It only moves a case to a new state and says what is needed next.

`today` is always passed in, so tests and the demo can skip days.
"""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

from app.agents.reply_reader import ReplyReading
from app.models import Case, CaseStore, first_late_day

# Our own choice, not a legal rule: how long a company gets to answer a message.
DAYS_TO_ANSWER = 3

# The case agent works on these without being asked.
AGENT_STATES = {"due", "dodged"}
FINISHED = {"recovered", "closed"}

# The case agent looks for these notes in a case's history.
DODGE_NOTE = "They gave no date and no payment."
PAID_NOTE = "They say it is paid."
NEW_DATE_NOTE = "They promised again, now by"

# What each state needs next, in words the user sees.
NEXT_STEP = {
    "watching": "Nothing to do. Peecha checks once the promised date has passed.",
    "due": "It is time to check. Peecha is writing the message.",
    "waiting_approval": "Did the money arrive? If not, approve the message.",
    "sent": "Waiting for the company to answer.",
    "promised_again": "They gave a new date. Peecha checks once it has passed.",
    "dodged": "They avoided the question. Peecha is writing the next message.",
    "escalated": "Waiting for the higher level to answer.",
    "needs_you": "Peecha needs your help.",
    "recovered": "The money arrived.",
    "closed": "Closed.",
}


class NotAllowed(Exception):
    """This step does not make sense in the case's current state."""


def _require(case: Case, *states: str) -> None:
    if case.kind != "refund" or case.state not in states:
        raise NotAllowed(f"Case {case.id} is '{case.state}', so this step is not possible.")


def _require_open(case: Case) -> None:
    if case.kind != "refund":
        raise NotAllowed("This is a free trial, not a refund.")
    if case.state in FINISHED:
        raise NotAllowed(f"Case {case.id} is already {case.state}.")


def new_day(case: Case, today: date) -> tuple[Case, str]:
    """Has a date passed? Running this twice on the same day changes nothing more."""
    if case.state not in {"watching", "promised_again", "sent", "escalated"}:
        return case, ""
    if case.check_on is None:
        return replace(case, state="needs_you"), "No date is known. When should I check?"
    if today < case.check_on:
        return case, ""
    if case.state in {"sent", "escalated"}:
        return replace(case, state="due"), f"No answer in {DAYS_TO_ANSWER} days."
    late = case.due and case.due < today and not case.says_paid
    return replace(case, state="due"), "The promised date has passed." if late else "It is time to check."


def money_arrived(case: Case) -> tuple[Case, str]:
    _require_open(case)
    return replace(case, state="recovered", check_on=None, draft="", draft_level=0), "You said the money arrived."


def message_ready(case: Case, draft: str, level: int) -> tuple[Case, str]:
    """The case agent wrote a message that passed the fact check."""
    _require(case, *AGENT_STATES)
    if not draft or not 1 <= level <= case.level + 1:
        raise NotAllowed("An escalation level cannot be skipped.")
    ready = replace(case, state="waiting_approval", check_on=None, draft=draft, draft_level=level)
    return ready, "A message is ready for your approval."


def ask_user(case: Case, question: str) -> tuple[Case, str]:
    """The case agent cannot go on without you."""
    _require(case, *AGENT_STATES)
    return replace(case, state="needs_you", check_on=None), question


def user_answered(case: Case, amount: Decimal | None = None, company: str = "") -> tuple[Case, str]:
    """You answered a question, or asked for a different message. The agent tries again."""
    _require(case, "needs_you", "waiting_approval")
    if amount is not None and amount <= 0:
        raise NotAllowed("The amount must be more than zero.")
    changes = {"company": company or case.company, "amount": case.amount if amount is None else amount}
    return replace(case, state="due", check_on=None, draft="", draft_level=0, **changes), "You answered."


def message_sent(case: Case, today: date) -> tuple[Case, str]:
    """Your one tap: "not received, send it". Nothing is sent from any other state."""
    _require(case, "waiting_approval")
    sent = replace(
        case,
        state="escalated" if case.draft_level > 1 else "sent",
        check_on=today + timedelta(days=DAYS_TO_ANSWER),
        level=max(case.level, case.draft_level),
        tries=case.tries + 1 if case.draft_level == case.level else 1,
        draft="",
        draft_level=0,
    )
    return sent, "The money had not arrived, and you approved the message."


def set_date(case: Case, day: date, today: date) -> tuple[Case, str]:
    """You told Peecha when to check. This is not recorded as the company's promise."""
    _require(case, "watching", "needs_you")
    if day < today:
        raise NotAllowed("That date has already passed.")
    return replace(case, state="watching", check_on=day), f"You asked me to check on {day}."


def close(case: Case) -> tuple[Case, str]:
    _require_open(case)
    return replace(case, state="closed", check_on=None, draft="", draft_level=0), "You closed the case."


def reply_received(case: Case, reading: ReplyReading, today: date) -> tuple[Case, str]:
    _require_open(case)
    case = replace(case, draft="", draft_level=0)  # a waiting draft does not know about this reply
    needs_you = replace(case, state="needs_you", check_on=None)
    if not reading.sure:
        return needs_you, f"I am not sure what this reply means. My best guess is '{reading.label}'."
    if reading.label == "paid":
        # A company's word never closes a case. Only you can say it arrived.
        return replace(case, state="due", check_on=today), PAID_NOTE
    if reading.label == "new_date":
        if reading.due is None or reading.due < today:
            return needs_you, "They gave a new time, but I could not work out the date. When should I check?"
        return (
            replace(case, state="promised_again", due=reading.due, quote=reading.quote,
                    check_on=first_late_day(reading.due), says_paid=False),
            f"{NEW_DATE_NOTE} {reading.due}.",
        )
    if reading.label == "dodge":
        return replace(case, state="dodged", check_on=None), DODGE_NOTE
    if reading.label == "needs_info":
        return needs_you, "They want something from you. Never share an OTP, PIN or card number."
    if reading.label == "refused":
        return needs_you, "They refused. Do you want to take it higher or close the case?"
    raise ValueError(f"Unknown label: {reading.label}")


def run_day(store: CaseStore, today: date) -> list[Case]:
    """Check every case. Returns the ones that changed."""
    changed = []
    for case in store.all():
        if case.kind != "refund":
            continue
        updated, note = new_day(case, today)
        if updated != case:
            store.save(updated, today, updated.state, note)
            changed.append(updated)
    return changed
