"""Scores the trial finder and the proof reader on invented messages.

    python -m evals.run_trials

It also shows the trial finder every message from the refund evals, and the
refund finder every trial message, to check that the two are never mixed up.
"""

import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

from app.agents.promise_finder import find_promises
from app.agents.proof_reader import confirms_cancellation
from app.agents.trial_finder import find_trials
from app.sarvam_client import SarvamClient
from evals.results import save_run

MESSAGE_DATE = date(2026, 12, 25)
HERE = Path(__file__).parent


def same_service(got: str, want: str) -> bool:
    return want.casefold() in got.casefold()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    data = json.loads((HERE / "trial_cases.json").read_text(encoding="utf-8"))
    refunds = json.loads((HERE / "promise_cases.json").read_text(encoding="utf-8"))
    client, failures = SarvamClient(), []
    right = wanted = exact = mixed_up = 0
    for case in data["messages"]:
        got = find_trials(case["message"], MESSAGE_DATE, client)
        problems = []
        if len(got) != len(case["expect"]):
            problems.append(f"wanted {len(case['expect'])}, got {[(t.company, str(t.amount), str(t.due)) for t in got]}")
        for trial, want in zip(got, case["expect"]):
            wanted += 1
            ok = (same_service(trial.company, want["service"])
                  and trial.amount == (Decimal(want["amount"]) if want["amount"] else None)
                  and trial.due == (date.fromisoformat(want["due"]) if want["due"] else None))
            exact += ok
            if not ok:
                problems.append(f"wanted {want}, got {(trial.company, str(trial.amount), str(trial.due))}")
        found = len(find_promises(case["message"], MESSAGE_DATE, client))
        if found != case.get("refunds", 0):
            mixed_up += 1
            problems.append(f"the refund finder found {found}")
        right += not problems
        print(f"{'FAIL' if problems else 'PASS'}  {case['id']}")
        for problem in problems:
            print(f"      {problem}")
            failures.append(f"{case['id']}: {problem}")

    for case in refunds:
        if got := find_trials(case["message"], MESSAGE_DATE, client):
            mixed_up += 1
            failures.append(f"refund message {case['id']}: found a trial {[(t.company, str(t.due)) for t in got]}")
            print(f"FAIL  {failures[-1]}")

    proofs = 0
    for case in data["proofs"]:
        ok = confirms_cancellation(case["text"], client) == case["proof"]
        proofs += ok
        print(f"{'PASS' if ok else 'FAIL'}  proof: {case['id']}")
        if not ok:
            failures.append(f"proof {case['id']}: wanted {case['proof']}")

    print()
    save_run("trials", {
        "messages_right": f"{right}/{len(data['messages'])}",
        "price_and_date_correct": f"{exact}/{wanted}",
        "mixed_up_with_refunds": f"{mixed_up}/{len(refunds) + len(data['messages'])}",
        "proofs_right": f"{proofs}/{len(data['proofs'])}",
    }, failures)
    total, today = client.ledger.spent()
    print(f"Credits: {today:.3f} today, {total:.3f} total.")


if __name__ == "__main__":
    main()
