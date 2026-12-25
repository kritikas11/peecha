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
from evals.results import save_run

MESSAGE_DATE = date(2026, 12, 25)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    cases = json.loads(Path(__file__).with_name("promise_cases.json").read_text(encoding="utf-8"))
    client, failures = SarvamClient(), []
    wanted = matched = exact = false_alarms = 0
    for case in cases:
        got = [(p.company.casefold(), p.amount, p.due) for p in find_promises(case["message"], MESSAGE_DATE, client)]
        left, problems = list(got), []
        expected = [
            (
                e["company"].casefold(),
                Decimal(e["amount"]) if e["amount"] else None,
                date.fromisoformat(e["due"]) if e["due"] else None,
            )
            for e in case["expect"]
        ]
        wanted += len(expected)
        for want in expected:
            # Best match from the same company; an exact one first.
            same = sorted((g for g in left if g[0] == want[0]), key=lambda g: (g != want, g[1] != want[1]))
            if not same:
                problems.append(f"missed {tuple(map(str, want))}")
                continue
            left.remove(same[0])
            matched += 1
            exact += same[0] == want
            if same[0] != want:
                problems.append(f"wanted {tuple(map(str, want))}, got {tuple(map(str, same[0]))}")
        false_alarms += len(left)
        problems += [f"false alarm {tuple(map(str, g))}" for g in left]
        print(f"{'FAIL' if problems else 'PASS'}  {case['id']}")
        for problem in problems:
            print(f"      {problem}")
            failures.append(f"{case['id']}: {problem}")

    print()
    save_run(
        "promises",
        {
            "messages": len(cases),
            "found": f"{matched}/{wanted}",
            "amount_and_date_correct": f"{exact}/{matched}",
            "false_alarms": false_alarms,
        },
        failures,
    )
    total, today = client.ledger.spent()
    print(f"Pass marks: 90% found, 95% correct, at most 2 false alarms.\nCredits: {today:.3f} today, {total:.3f} total.")


if __name__ == "__main__":
    main()
