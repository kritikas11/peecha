"""Try the promise finder in the terminal.

    python -m app.find message.txt [--date 2026-12-20] [--hide "Asha Rao"]
"""

import argparse
import sys
from datetime import date
from pathlib import Path

from app.agents.promise_finder import find_promises
from app.models import CaseStore
from app.privacy import mask
from app.sarvam_client import DB_PATH, CreditLimitReached, SarvamClient, SarvamProblem


def main() -> int:
    parser = argparse.ArgumentParser(description="Find refund promises in a message file.")
    parser.add_argument("file", type=Path)
    parser.add_argument("--date", type=date.fromisoformat, default=date.today(), help="when the message came")
    parser.add_argument("--hide", action="append", default=[], help="a name to hide; can be repeated")
    parser.add_argument("--preview", action="store_true", help="show the masked text and send nothing")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    text, names = args.file.read_text(encoding="utf-8-sig"), tuple(args.hide)
    print("--- What Sarvam will see ---\n" + mask(text, names).text.strip() + "\n")
    if args.preview:
        return 0

    client = SarvamClient()
    try:
        promises = find_promises(text, args.date, client, names)
    except (CreditLimitReached, SarvamProblem) as problem:
        print(problem)
        return 1

    if not promises:
        print("No refund promises found.")
    store = CaseStore(DB_PATH)
    for p in promises:
        amount = "amount unknown" if p.amount is None else f"INR {p.amount:,}"
        print(f"{p.company or 'Unknown company'} | {amount} | check on {p.due or 'date unknown'}")
        print(f'  They said: "{p.quote}"')
        for question in p.to_check:
            print(f"  To check: {question}")
        if input("  Watch this refund? (y/n) ").strip().lower() == "y":
            print(f"  Saved as case {store.add_refund(p, args.date)}.")
    total, today = client.ledger.spent()
    print(f"\nCredits used: {today:.3f} today, {total:.3f} in total (limit {client.ledger.total:g}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
