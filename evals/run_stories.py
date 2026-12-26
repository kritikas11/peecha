"""Plays six full refund stories against the pretend company, one per personality.

    python -m evals.run_stories

A pretend user follows simple rules: say "money came" when it did, approve the
message otherwise, ask to go higher after a refusal, and close a case when
nothing is left to try. Pass mark: 5 of 6 end correctly.
"""

import sys
import tempfile
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from app import planner
from app.models import CaseStore, Promise
from app.orchestrator import finished_message, work
from app.sarvam_client import SarvamClient
from evals.results import save_run
from simulator import company

START = date(2026, 12, 25)
MAX_DAYS = 60
MOST_DAYS = 25  # a story that takes longer went wrong somewhere
# personality -> (how it should end, the highest level that should be needed)
WANT = {"pays": ("recovered", 1), "polite": ("recovered", 1), "bot_loop": ("recovered", 2),
        "dodger": ("recovered", 2), "refuser": ("closed", 3), "silent": ("closed", 3)}


def play(personality: str, folder: Path, client: SarvamClient) -> CaseStore:
    store = CaseStore(folder / f"{personality}.db")
    promise = Promise("Amazon", Decimal("1499"), START + timedelta(days=4), "Your refund of Rs. 1,499 will come in 4 days.", False)
    company.assign(store, store.add_refund(promise, START), personality)
    for passed in range(MAX_DAYS):
        today = START + timedelta(days=passed)
        company.deliver_replies(store, today, client)
        work(store, today, client)
        case = store.get(1)
        if case.state == "waiting_approval":
            if company.money_is_in(store, 1, today):
                store.save(*_step(planner.money_arrived(case), today, "arrived"))
                break
            message = finished_message(case, today)
            store.save(*_step(planner.message_sent(case, today), today, "sent", f" To level {case.draft_level}: {message}"))
        elif case.state == "needs_you":
            if case.level >= 3:
                store.save(*_step(planner.close(case), today, "closed"))
                break
            updated, _ = planner.user_answered(case)
            store.save(updated, today, "you said", "They promised this refund. Please take it higher.")
            work(store, today, client)
    return store


def _step(result, today, kind, extra=""):
    case, note = result
    return case, today, kind, note + extra


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    client, failures, right = SarvamClient(), [], 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for personality, (state, level) in WANT.items():
            store = play(personality, Path(folder), client)
            case = store.get(1)
            # A misread date can still end well, only much later, so the length counts too.
            history = store.history(1)
            days = (history[-1].day - history[0].day).days
            ok = (case.state, case.level) == (state, level) and days <= MOST_DAYS
            right += ok
            print(f"\n{'PASS' if ok else 'FAIL'}  {personality}: {case.state} at level {case.level}")
            for event in store.history(1):
                print(f"   {event.day}  {event.kind}: {event.note}")
            if not ok:
                failures.append(f"{personality}: wanted {state} at level {level}, got {case.state} at level {case.level} after {days} days")
    print()
    save_run("stories", {"ended_correctly": f"{right}/{len(WANT)}"}, failures)
    total, today_cost = client.ledger.spent()
    print(f"Credits: {today_cost:.3f} today, {total:.3f} total.")


if __name__ == "__main__":
    main()
