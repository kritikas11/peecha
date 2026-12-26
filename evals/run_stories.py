"""Plays six full refund stories against the pretend company, one per personality,
and one free trial that is charged after it was cancelled.

    python -m evals.run_stories

A pretend user follows simple rules: say "money came" when it did, approve the
message otherwise, ask to go higher after a refusal, and close a case when
nothing is left to try. Pass mark: 6 of 7 end correctly.
"""

import sys
import tempfile
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from app import planner, trials
from app.agents.proof_reader import amount_charged, confirms_cancellation
from app.agents.trial_finder import find_trials
from app.models import CaseStore, Promise
from app.orchestrator import finished_message, run_day, work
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
    case_id = store.add_refund(promise, START)
    company.assign(store, case_id, personality)
    chase(store, case_id, START, client)
    return store


def play_trial(folder: Path, client: SarvamClient) -> CaseStore:
    """Trial found, cancelled with proof, charged anyway, refund chased through a bot."""
    store = CaseStore(folder / "trial.db")
    [trial] = find_trials("Netflix: Your free trial ends on 5 January. After that you pay Rs 499 a month.", START, client)
    store.add_trial(trial.company, trial.amount, trial.due, trial.quote, trials.first_reminder(trial.due, START), START)
    today = START
    while store.get(1).state != "check_charge":
        today += timedelta(days=1)
        run_day(store, today)
        case = store.get(1)
        if case.state == "decision_needed":
            store.save(*_step(trials.cancel(case, today), today, "you said"))
            proof = "Your Netflix membership has been cancelled. You will not be charged again."
            assert confirms_cancellation(proof, client)
            store.save(*_step(trials.cancelled(store.get(1), today, proof), today, "proof"))
        assert today < START + timedelta(days=MAX_DAYS)
    case, charge = store.get(1), "Rs 499 was debited for Netflix."
    store.save(*_step(trials.charged(case, trial.due, today), today, "charge"))
    case_id = store.add_wrong_charge(case, amount_charged(charge), trial.due, today)
    company.assign(store, case_id, "bot_loop")
    chase(store, case_id, today, client)
    return store


def chase(store: CaseStore, case_id: int, first_day: date, client: SarvamClient) -> None:
    for passed in range(MAX_DAYS):
        today = first_day + timedelta(days=passed)
        company.deliver_replies(store, today, client)
        work(store, today, client)
        case = store.get(case_id)
        if case.state == "waiting_approval":
            if company.money_is_in(store, case_id, today):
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


def _step(result, today, kind, extra=""):
    case, note = result
    return case, today, kind, note + extra


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    client, failures, right = SarvamClient(), [], 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for personality, (state, level) in (WANT | {"trial": ("recovered", 2)}).items():
            trial = personality == "trial"
            store = play_trial(Path(folder), client) if trial else play(personality, Path(folder), client)
            case = store.get(2 if trial else 1)
            # A misread date can still end well, only much later, so the length counts too.
            history = store.history(case.id)
            days = (history[-1].day - history[0].day).days
            ok = (case.state, case.level) == (state, level) and days <= MOST_DAYS
            right += ok
            print(f"\n{'PASS' if ok else 'FAIL'}  {personality}: {case.state} at level {case.level}")
            for event in (store.history(1) if trial else []) + history:
                print(f"   {event.day}  {event.kind}: {event.note}")
            if not ok:
                failures.append(f"{personality}: wanted {state} at level {level}, got {case.state} at level {case.level} after {days} days")
    print()
    save_run("stories", {"ended_correctly": f"{right}/{len(WANT) + 1}"}, failures)
    total, today_cost = client.ledger.spent()
    print(f"Credits: {today_cost:.3f} today, {total:.3f} total.")


if __name__ == "__main__":
    main()
