"""A pretend company, so the whole story can be tested without contacting anyone.

Six personalities. Their replies are fixed text, not AI, so every run is the
same and costs nothing. Peecha still has to read and understand each reply.
"""

import json
from dataclasses import dataclass
from datetime import date, timedelta

from app import planner
from app.agents.reply_reader import read_reply
from app.models import Case, CaseStore
from app.sarvam_client import SarvamClient

PERSONALITIES = {
    "pays": "Pays when reminded",
    "polite": "Says sorry and gives a new date",
    "bot_loop": "Only a bot, until the grievance officer",
    "dodger": "Keeps saying 'please wait'",
    "refuser": "Refuses every time",
    "silent": "Never answers",
}
REPLY_AFTER = timedelta(days=1)


@dataclass(frozen=True)
class Answer:
    text: str
    pays_on: date | None = None


def answer(personality: str, level: int, today: date) -> Answer | None:
    """What this company says to a message sent to `level` (1 = support, 2 = grievance officer)."""

    def by(days: int) -> tuple[str, date]:
        day = today + timedelta(days=days)
        return f"{day.day} {day:%B %Y}", day

    if personality == "pays":
        return Answer("Sorry for the delay. Your refund has been credited to your account today.", today)
    if personality == "polite":
        words, day = by(2)
        return Answer(f"We are sorry for the delay. Your refund will reach your account by {words}.", day)
    if personality == "bot_loop":
        if level < 2:
            return Answer("Hi! I am your virtual assistant. Your request has been registered. We are looking into it. Please wait.")
        words, day = by(1)
        return Answer(f"This is Meera from the grievance team. I have approved it. The money will reach you by {words}.", day)
    if personality == "dodger":
        if level < 2:
            return Answer("We are looking into it. Our team is working on it. Please wait.")
        return Answer("We have checked your complaint. Your refund has been credited to your account today.", today)
    if personality == "refuser":
        return Answer("Your refund request has been rejected. This order is not eligible for a refund.")
    return None  # silent


def assign(store: CaseStore, case_id: int, personality: str) -> None:
    if personality not in PERSONALITIES:
        raise ValueError("There is no such pretend company.")
    store.set_setting(f"company:{case_id}", json.dumps({"personality": personality}))


def follow(store: CaseStore, trial_id: int, refund_id: int) -> None:
    """A wrong charge is answered by the same pretend company."""
    assign(store, refund_id, _company(store, trial_id).get("personality", "bot_loop"))


def _company(store: CaseStore, case_id: int) -> dict:
    return json.loads(store.setting(f"company:{case_id}", "{}"))


def money_is_in(store: CaseStore, case_id: int, today: date) -> bool:
    """The pretend bank account. Peecha never reads this; it is only shown to you."""
    pays_on = _company(store, case_id).get("pays_on")
    return bool(pays_on) and today >= date.fromisoformat(pays_on)


def deliver_replies(store: CaseStore, today: date, client: SarvamClient) -> list[Case]:
    """The pretend companies answer messages sent on an earlier day."""
    answered = []
    for case in store.all():
        company = _company(store, case.id)
        if case.state not in ("sent", "escalated") or not company:
            continue
        sent = [event.day for event in store.history(case.id) if event.kind == "sent"][-1]
        reply = answer(company["personality"], case.level, today) if today >= sent + REPLY_AFTER else None
        if reply is None:
            continue
        reading = read_reply(reply.text, today, client)
        updated, note = planner.reply_received(case, reading, today)
        if reply.pays_on:
            store.set_setting(f"company:{case.id}", json.dumps(company | {"pays_on": reply.pays_on.isoformat()}))
        store.save(updated, today, "reply", f"{note} They wrote: {reply.text}")
        answered.append(updated)
    return answered
