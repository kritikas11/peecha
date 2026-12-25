"""Scores the promise finder on invented messages with known answers.

    python -m evals.run_promises

Uses real Sarvam credits, but unchanged questions are answered from the saved copy.
"""

import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

from app.agents.promise_finder import find_promises
from app.sarvam_client import SarvamClient

MESSAGE_DATE = date(2026, 12, 25)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    cases = json.loads(Path(__file__).with_name("promise_cases.json").read_text(encoding="utf-8"))
    client, passed = SarvamClient(), 0
    for case in cases:
        found = find_promises(case["message"], MESSAGE_DATE, client)
        got = [(p.company.casefold(), p.amount, p.due) for p in found]
        want = [
            (e["company"].casefold(), Decimal(e["amount"]), date.fromisoformat(e["due"]) if e["due"] else None)
            for e in case["expect"]
        ]
        ok = sorted(got, key=str) == sorted(want, key=str)
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'}  {case['id']}")
        if not ok:
            print(f"      wanted {[tuple(map(str, w)) for w in want]}\n      got    {[tuple(map(str, g)) for g in got]}")
    total, today = client.ledger.spent()
    print(f"\n{passed} of {len(cases)} correct. Credits used: {today:.3f} today, {total:.3f} in total.")


if __name__ == "__main__":
    main()
