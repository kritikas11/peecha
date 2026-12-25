"""Scores the reply reader on invented company replies with known labels.

    python -m evals.run_replies

Uses real Sarvam credits, but unchanged questions are answered from the saved copy.
"""

import json
import sys
from datetime import date
from pathlib import Path

from app.agents.reply_reader import SURE, read_reply
from app.sarvam_client import SarvamClient
from evals.results import save_run

REPLY_DATE = date(2026, 12, 25)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    cases = json.loads(Path(__file__).with_name("reply_cases.json").read_text(encoding="utf-8"))
    client, failures = SarvamClient(), []
    right = asked = confidently_wrong = dates = dates_right = 0
    for case in cases:
        reading = read_reply(case["reply"], REPLY_DATE, client)
        ok = reading.label == case["label"]
        right += ok
        asked += not reading.sure
        confidently_wrong += reading.sure and not ok
        problems = [] if ok else [f"wanted {case['label']}, got {reading.label} at {reading.probability:.2f}"]
        if "due" in case:
            dates += 1
            if reading.due == date.fromisoformat(case["due"]):
                dates_right += 1
            elif reading.sure:
                problems.append(f"wanted date {case['due']}, got {reading.due}")
        note = "" if reading.sure else "  (would ask you)"
        print(f"{'FAIL' if problems else 'PASS'}  {reading.probability:.2f}  {case['id']}{note}")
        for problem in problems:
            print(f"      {problem}")
            failures.append(f"{case['id']}: {problem}")

    print()
    save_run(
        "replies",
        {
            "labels_correct": f"{right}/{len(cases)}",
            "confidently_wrong": confidently_wrong,
            "asks_the_user": f"{asked}/{len(cases)}",
            "new_dates_read": f"{dates_right}/{dates}",
        },
        failures,
    )
    total, today = client.ledger.spent()
    print(f"Pass mark: 85% of labels. Sure means {SURE:.0%} or more.\nCredits: {today:.3f} today, {total:.3f} total.")


if __name__ == "__main__":
    main()
