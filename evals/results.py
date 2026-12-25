"""Saves each eval run, so the first score can be compared with the latest."""

import json
from datetime import datetime
from pathlib import Path

FOLDER = Path(__file__).with_name("results")


def save_run(name: str, scores: dict, failures: list[str]) -> None:
    FOLDER.mkdir(exist_ok=True)
    path = FOLDER / f"{name}.jsonl"
    runs = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    run = {"time": datetime.now().isoformat(timespec="seconds"), "scores": scores, "failures": failures}
    with path.open("a", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(run, ensure_ascii=False) + "\n")
    if runs:
        print(f"First run:  {runs[0]['scores']}\nLast run:   {runs[-1]['scores']}")
    print(f"This run:   {scores}")
