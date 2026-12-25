"""Planner: decides WHEN something must happen to a refund case.

Plain code, not AI: dates must be exact, free and testable. It never contacts
anyone. It only moves a case to a new state and says what is needed next.

`today` is always passed in, so tests and the demo can skip days.
"""

from dataclasses import replace
from datetime import date, timedelta

from app.agents.reply_reader import ReplyReading
from app.models import Case, CaseStore

# Our own choice, not a legal rule: how long a company gets to answer a message.
DAYS_TO_ANSWER = 3

FINISHED = {"recovered", "closed"}

# What each state needs next, in words the user sees.
NEXT_STEP = {
    "watching": "Nothing to do. Waiting for the promised date.",
    "due": "Did the money arrive?",
    "waiting_approval": "A message to the company needs your approval.",
    "sent": "Waiting for the company to answer.",
    "promised_again": "They gave a new date. Waiting for it.",
    "dodged": "They avoided the question. The next message will push harder.",
    "escalated": "Waiting for the higher level to answer.",
    "needs_you": "Peecha needs your help.",
    "recovered": "The money arrived.",
    "closed": "Closed.",
}


class NotAllowed(Exception):
    """This step does not make sense in the case's current state."""


def _require(case: Case, *states: str) -> None:
    if case.state not in states:
        raise NotAllowed(f"Case {case.id} is '{case.state}', so this step is not possible.")


def _require_open(case: Case) -> None:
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
    return replace(case, state="due"), "The promised date is here."


def money_arrived(case: Case) -> tuple[Case, str]:
    _require_open(case)
    return replace(case, state="recovered", check_on=None), "You said the money arrived."


def money_missing(case: Case) -> tuple[Case, str]:
    _require(case, "due")
    return replace(case, state="waiting_approval", check_on=None), "You said the money has not arrived."


def message_ready(case: Case) -> tuple[Case, str]:
    """A draft was written after a dodge, or after you answered a question."""
    _require(case, "dodged", "needs_you")
    return replace(case, state="waiting_approval", check_on=None), "The next message is ready for approval."


def message_sent(case: Case, today: date, escalation: bool = False) -> tuple[Case, str]:
    """Only possible from 'waiting_approval': nothing is sent without your approval."""
    _require(case, "waiting_approval")
    state = "escalated" if escalation else "sent"
    return replace(case, state=state, check_on=today + timedelta(days=DAYS_TO_ANSWER)), "You approved the message."


def set_date(case: Case, day: date, today: date) -> tuple[Case, str]:
    """You told Peecha when to check. This is not recorded as the company's promise."""
    _require(case, "watching", "needs_you")
    if day < today:
        raise NotAllowed("That date has already passed.")
    return replace(case, state="watching", check_on=day), f"You asked me to check on {day}."


def close(case: Case) -> tuple[Case, str]:
    _require_open(case)
    return replace(case, state="closed", check_on=None), "You closed the case."


def reply_received(case: Case, reading: ReplyReading, today: date) -> tuple[Case, str]:
    _require_open(case)
    ask_user = replace(case, state="needs_you", check_on=None)
    if not reading.sure:
        return ask_user, f"I am not sure what this reply means. My best guess is '{reading.label}'."
    if reading.label == "paid":
        # A company's word never closes a case. Only you can say it arrived.
        return replace(case, state="due", check_on=today), "They say it is paid."
    if reading.label == "new_date":
        if reading.due is None or reading.due < today:
            return ask_user, "They gave a new time, but I could not work out the date. When should I check?"
        return (
            replace(case, state="promised_again", due=reading.due, quote=reading.quote, check_on=reading.due),
            f"They promised again, now by {reading.due}.",
        )
    if reading.label == "dodge":
        return replace(case, state="dodged", check_on=None), "They gave no date and no payment."
    if reading.label == "needs_info":
        return ask_user, "They want something from you. Never share an OTP, PIN or card number."
    if reading.label == "refused":
        return ask_user, "They refused. Do you want to take it higher or close the case?"
    raise ValueError(f"Unknown label: {reading.label}")


def run_day(store: CaseStore, today: date) -> list[Case]:
    """Check every case. Returns the ones that changed."""
    changed = []
    for case in store.all():
        updated, note = new_day(case, today)
        if updated != case:
            store.save(updated, today, updated.state, note)
            changed.append(updated)
    return changed
