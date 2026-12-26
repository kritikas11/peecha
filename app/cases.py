"""Follow your refund cases in the terminal, until the web page exists.

    python -m app.cases work                  check the dates and prepare messages
    python -m app.cases list
    python -m app.cases send 1                not received: approve the message shown by `list`
    python -m app.cases yes 1                 the money arrived
    python -m app.cases reply 1 reply.txt     read the company's answer
    python -m app.cases answer 1 "It was 1,499" [--amount 1499] [--company Amazon]
    python -m app.cases date 1 2027-01-05     when to check, if the company gave no date
    python -m app.cases close 1
    python -m app.cases history 1

Peecha has no way to contact a company: after `send`, you paste the message yourself.
Add --today 2026-12-29 to pretend it is another day.
"""

import argparse
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from app import planner, trials
from app.agents.case_agent import LEVELS, find_rule
from app.agents.reply_reader import read_reply
from app.models import Case, CaseStore
from app.orchestrator import finished_message, run_day, work
from app.privacy import mask
from app.sarvam_client import DB_PATH, CreditLimitReached, SarvamClient, SarvamProblem

NEEDS_TEXT = {"reply": "the file with the reply", "answer": "your answer", "date": "a date such as 2027-01-05"}


def without_secrets(text: str) -> str:
    """OTPs, PINs and passwords are deleted before anything is saved."""
    safe = mask(text)
    return safe.restore(safe.text).strip()


def show(case: Case, store: CaseStore, today: date) -> None:
    amount = "amount unknown" if case.amount is None else f"INR {case.amount:,}"
    print(f"{case.id}. {case.company or 'Unknown company'} | {amount} | {case.state}")
    next_step = (trials if case.kind == "trial" else planner).NEXT_STEP[case.state]
    print(f"   {next_step}" + (f" Next check: {case.check_on}" if case.check_on else ""))
    if case.state == "needs_you":
        print(f"   {store.history(case.id)[-1].note}")
    if case.draft:
        print(f"   --- To {LEVELS[case.draft_level]} ---\n   {finished_message(case, today)}")
        rule = find_rule(case.company)
        if rule and "{rule}" in case.draft:
            print(f"   (Rule: {rule['source']})")


def act(args, case: Case) -> tuple[str, Case, str]:
    """Returns what happened, the updated case and a note for its history."""
    if args.action == "yes":
        return "arrived", *planner.money_arrived(case)
    if args.action == "close":
        return "closed", *planner.close(case)
    if args.action == "date":
        return "you said", *planner.set_date(case, date.fromisoformat(args.text), args.today)
    if args.action == "send":
        updated, note = planner.message_sent(case, args.today)
        message = finished_message(case, args.today)
        return "sent", updated, f"{note} To {LEVELS[case.draft_level]}: {message}"
    if args.action == "answer":
        amount = Decimal(args.amount.replace(",", "")) if args.amount else None
        updated, _ = planner.user_answered(case, amount, args.company)
        return "you said", updated, without_secrets(args.text)
    text = Path(args.text).read_text(encoding="utf-8-sig")
    reading = read_reply(text, args.today, SarvamClient(), tuple(args.hide))
    print(f"Label: {reading.label} ({reading.probability:.0%} sure)")
    updated, note = planner.reply_received(case, reading, args.today)
    return "reply", updated, f"{note} They wrote: {without_secrets(text)}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Follow refund cases.")
    parser.add_argument(
        "action", choices=["work", "list", "send", "yes", "reply", "answer", "date", "close", "history"]
    )
    parser.add_argument("case", type=int, nargs="?")
    parser.add_argument("text", nargs="?", help="the reply file, your answer, or a date")
    parser.add_argument("--today", type=date.fromisoformat, default=date.today())
    parser.add_argument("--hide", action="append", default=[], help="a name to hide; can be repeated")
    parser.add_argument("--amount", default="")
    parser.add_argument("--company", default="")
    args = parser.parse_args()
    if args.action not in ("list", "work") and args.case is None:
        parser.error("give a case number")
    if args.action in NEEDS_TEXT and not args.text:
        parser.error(f"give {NEEDS_TEXT[args.action]}")
    sys.stdout.reconfigure(encoding="utf-8")

    store = CaseStore(DB_PATH)
    try:
        if args.action == "work":
            work(store, args.today, SarvamClient(), tuple(args.hide))
        else:
            run_day(store, args.today)
        if args.action == "history":
            for event in store.history(args.case):
                print(f"{event.day}  {event.kind}: {event.note}")
            return 0
        if args.action not in ("list", "work"):
            kind, case, note = act(args, store.get(args.case))
            store.save(case, args.today, kind, note)
            show(case, store, args.today)
            return 0
    except (planner.NotAllowed, KeyError, CreditLimitReached, SarvamProblem) as problem:
        print(problem.args[0])
        return 1
    except (OSError, ValueError, InvalidOperation) as problem:
        print(f"I could not read that: {problem}")
        return 1
    for case in store.all():
        show(case, store, args.today)
    return 0


if __name__ == "__main__":
    sys.exit(main())
