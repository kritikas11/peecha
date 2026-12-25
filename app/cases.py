"""Follow your refund cases in the terminal, until the web page exists.

    python -m app.cases list
    python -m app.cases yes 1                 the money arrived
    python -m app.cases no 1                  it did not
    python -m app.cases reply 1 reply.txt     read the company's answer
    python -m app.cases history 1

Add --today 2026-12-29 to pretend it is another day.
"""

import argparse
import sys
from datetime import date
from pathlib import Path

from app import planner
from app.agents.reply_reader import read_reply
from app.models import CaseStore
from app.privacy import mask
from app.sarvam_client import DB_PATH, CreditLimitReached, SarvamClient, SarvamProblem


def main() -> int:
    parser = argparse.ArgumentParser(description="Follow refund cases.")
    parser.add_argument("action", choices=["list", "yes", "no", "reply", "history"])
    parser.add_argument("case", type=int, nargs="?")
    parser.add_argument("file", type=Path, nargs="?")
    parser.add_argument("--today", type=date.fromisoformat, default=date.today())
    parser.add_argument("--hide", action="append", default=[], help="a name to hide; can be repeated")
    args = parser.parse_args()
    if args.action != "list" and args.case is None:
        parser.error("give a case number")
    if args.action == "reply" and args.file is None:
        parser.error("give the file with the reply")
    sys.stdout.reconfigure(encoding="utf-8")

    store = CaseStore(DB_PATH)
    planner.run_day(store, args.today)
    try:
        if args.action == "history":
            for event in store.history(args.case):
                print(f"{event.day}  {event.kind}: {event.note}")
            return 0
        if args.action != "list":
            case = store.get(args.case)
            if args.action == "yes":
                kind, (case, note) = "arrived", planner.money_arrived(case)
            elif args.action == "no":
                kind, (case, note) = "not arrived", planner.money_missing(case)
            else:
                text = args.file.read_text(encoding="utf-8-sig")
                reading = read_reply(text, args.today, SarvamClient(), tuple(args.hide))
                print(f"Label: {reading.label} ({reading.probability:.0%} sure)")
                kind, (case, note) = "reply", planner.reply_received(case, reading, args.today)
                safe = mask(text)  # OTPs, PINs and passwords are deleted before anything is saved
                note = f"{note} They wrote: {safe.restore(safe.text).strip()}"
            store.save(case, args.today, kind, note)
    except (planner.NotAllowed, KeyError, CreditLimitReached, SarvamProblem) as problem:
        print(problem.args[0])
        return 1

    for case in store.all() if args.action == "list" else [case]:
        amount = "amount unknown" if case.amount is None else f"INR {case.amount:,}"
        print(f"{case.id}. {case.company or 'Unknown company'} | {amount} | {case.state}")
        print(f"   {planner.NEXT_STEP[case.state]}" + (f" Next check: {case.check_on}" if case.check_on else ""))
        if case.state == "needs_you":
            print(f"   {store.history(case.id)[-1].note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
