"""Trial planner: decides WHEN to warn you about a free trial or an automatic payment.

The mirror image of planner.py. A refund is checked AFTER its date; a trial must
be raised BEFORE its date, while you can still cancel. Plain code, no AI.

Peecha cannot cancel anything itself, and it never guesses "keep" or "cancel".
"""

import json
import re
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

from app.models import Case
from app.planner import NotAllowed

REMIND_BEFORE = (3, 1)  # days before the charge

NEXT_STEP = {
    "watching": "Nothing to do. Peecha reminds you before the charge.",
    "decision_needed": "Keep it or cancel it?",
    "keeping": "You are keeping it.",
    "cancelling": "Waiting for you to cancel it.",
    "cancelled": "Cancelled. Peecha checks that no money is taken.",
    "check_charge": "Did they charge you anyway?",
    "safe": "Cancelled, and no money was taken.",
    "charged": "They charged you after you cancelled. A refund case is open.",
    "closed": "Closed.",
}
FINISHED = {"keeping", "safe", "charged", "closed"}
ASKS_YOU = {"decision_needed", "cancelling", "check_charge"}

_STEPS = json.loads((Path(__file__).parent / "cancel_steps.json").read_text(encoding="utf-8"))


def cancel_steps(service: str) -> dict | None:
    """Steps we read on the service's own help page. None means we do not know."""
    words = " ".join(re.findall(r"[a-z0-9]+", service.lower()))
    return next((s for s in _STEPS if any(re.search(rf"\b{name}\b", words) for name in s["names"])), None)


def next_reminder(charge_day: date, today: date) -> date | None:
    """The next day to speak up, after today. The last one is the day after the charge."""
    days = [charge_day - timedelta(days=n) for n in REMIND_BEFORE] + [charge_day + timedelta(days=1)]
    return next((day for day in days if day > today), None)


def first_reminder(charge_day: date, today: date) -> date:
    """Three days before, or today if that has already passed."""
    return max(charge_day - timedelta(days=max(REMIND_BEFORE)), today)


def _require(case: Case, *states: str) -> None:
    if case.kind != "trial" or case.state not in states:
        raise NotAllowed("This step is not possible for this case now.")


def _when(charge_day: date, today: date) -> str:
    left = (charge_day - today).days
    if left < 0:
        return "The charge date has passed, so you may already have been charged."
    return {0: "It charges today.", 1: "It charges tomorrow."}.get(left, f"It charges in {left} days.")


def new_day(case: Case, today: date) -> tuple[Case, str]:
    if case.state not in {"watching", "decision_needed", "cancelling", "cancelled"}:
        return case, ""
    if case.check_on is None or today < case.check_on:
        return case, ""
    if case.state == "cancelled":
        return replace(case, state="check_charge", check_on=None), "The charge date has passed. Did they charge you anyway?"
    later = next_reminder(case.due, today)
    if case.state == "cancelling":
        return replace(case, check_on=later), f"{_when(case.due, today)} You chose to cancel, but I have no confirmation yet."
    return replace(case, state="decision_needed", check_on=later), f"{_when(case.due, today)} Keep it or cancel it?"


def keep(case: Case) -> tuple[Case, str]:
    _require(case, "watching", "decision_needed", "cancelling")
    return replace(case, state="keeping", check_on=None), "You chose to keep it."


def cancel(case: Case, today: date) -> tuple[Case, str]:
    _require(case, "watching", "decision_needed", "keeping")
    return replace(case, state="cancelling", check_on=next_reminder(case.due, today)), "You chose to cancel it."


def cancelled(case: Case, today: date, proof: str = "") -> tuple[Case, str]:
    """You cancelled it yourself. With no proof this is only your word, and Peecha says so."""
    _require(case, "cancelling")
    check_on = max(case.due, today) + timedelta(days=1)
    done = replace(case, state="cancelled", check_on=check_on, proof=proof, cancelled_on=today)
    return done, f"Saved as proof: {proof}" if proof else "You said you cancelled it. No proof is saved."


def not_charged(case: Case) -> tuple[Case, str]:
    _require(case, "check_charge")
    return replace(case, state="safe", check_on=None), "You said no money was taken."


def charged(case: Case, charged_on: date, today: date) -> tuple[Case, str]:
    """Charged after cancelling. The refund case is opened by CaseStore.add_wrong_charge."""
    _require(case, "cancelled", "check_charge", "safe")
    if charged_on > today:
        raise NotAllowed("The charge cannot be in the future.")
    if charged_on < case.cancelled_on:
        raise NotAllowed("That charge came before you cancelled, so it may be a fair charge. I will not claim it was wrong.")
    return replace(case, state="charged", check_on=None), "They charged you after you cancelled. I opened a refund case."


def close(case: Case) -> tuple[Case, str]:
    if case.state in FINISHED:
        raise NotAllowed("This case is already finished.")
    return replace(case, state="closed", check_on=None), "You closed the case."
