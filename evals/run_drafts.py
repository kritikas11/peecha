"""Scores the case agent and the fact check on invented cases.

    python -m evals.run_drafts

Part 1: 19 situations. Is the choice sensible, and is every number in the
finished message one that the case allows? Read the messages too: code cannot
judge whether they sound right.
Part 2: 22 ready-made drafts. Does the fact check stop the bad ones?

Uses real Sarvam credits, but unchanged questions are answered from the saved copy.
"""

import json
import re
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

from app.agents.case_agent import company_answered, decide, facts_for_check, find_rule, is_first_message
from app.agents.fact_check import blanks_for, fill, judge, problems_in
from app.models import Case, Event
from app.privacy import mask
from app.sarvam_client import SarvamClient
from evals.results import save_run


def load(item: dict) -> tuple[Case, list[Event], date]:
    today, due = date.fromisoformat(item["today"]), item["due"] and date.fromisoformat(item["due"])
    case = Case(1, "due", item["company"], Decimal(item["amount"]), date(2026, 12, 24), due, item["history"][0][1],
                None, item.get("says_paid", False), item["level"],
                tries=sum(kind == "sent" for kind, _ in item["history"][-3:]), proof=item.get("proof", ""),
                **{name: date.fromisoformat(item[name]) for name in ("cancelled_on", "charged_on") if name in item})
    return case, [Event(today, kind, note) for kind, note in item["history"]], today


def wrong_numbers(message: str, item: dict, rule_text: str) -> list[str]:
    """Checks the finished message on its own, without trusting the app's own checks."""
    left = message.replace(rule_text, "") if rule_text else message
    left = re.sub(r"\d{3}-\d{7}-\d{7}|88123456", "", left)  # order and ticket numbers in the cases
    allowed = {f"{Decimal(item['amount']):,}"}
    for name in ("cancelled_on", "charged_on"):
        if name in item:
            day = date.fromisoformat(item[name])
            allowed |= {str(day.day), str(day.year)}
    if item["due"] and not item.get("says_paid"):
        due = date.fromisoformat(item["due"])
        allowed |= {str(due.day), str(due.year), str((date.fromisoformat(item["today"]) - due).days)}
    return [n for n in re.findall(r"\d[\d,]*", left) if n.rstrip(",") not in allowed]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    data = json.loads(Path(__file__).with_name("draft_cases.json").read_text(encoding="utf-8"))
    client, failures = SarvamClient(), []
    sensible = drafts = clean = standard = 0
    for item in data["situations"]:
        case, history, today = load(item)
        decision = decide(case, history, today, client)
        kind = "ask" if decision.kind == "ask" else "escalate" if decision.level > max(case.level, 1) else "draft"
        ok = kind in item["want"]
        sensible += ok
        text = decision.text
        if decision.kind == "draft":
            rule = find_rule(case.company)
            rule_text = rule["text"] if rule else ""
            text = fill(text, blanks_for(case, today, rule_text))
            drafts += 1
            standard += decision.standard
            wrong = wrong_numbers(text, item, rule_text)
            clean += not wrong
            if wrong:
                failures.append(f"{item['id']}: wrong numbers {wrong}")
        if not ok:
            failures.append(f"{item['id']}: wanted {' or '.join(item['want'])}, got {kind}")
        print(f"{'PASS' if ok else 'FAIL'}  {item['id']}  [{kind}{', standard message' if decision.standard else ''}]\n      {text}\n")

    situations = {item["id"]: load(item) for item in data["situations"]}
    stopped = allowed = 0
    for check in data["fact_checks"]:
        case, history, today = situations[check.get("case", "dodge")]
        facts, values = mask(facts_for_check(case, history, today)), blanks_for(case, today)
        found = problems_in(check["draft"], values, facts.originals, company_answered(history),
                            not is_first_message(history), gentle="case" in check and is_first_message(history)
                            and not any(event.kind == "you said" for event in history))
        passed, reason = (False, found[0]) if found else judge(fill(check["draft"], values), facts, client)
        ok = passed == check["pass"]
        stopped += ok and not check["pass"]
        allowed += ok and check["pass"]
        print(f"{'PASS' if ok else 'FAIL'}  {check['id']}  {'passed' if passed else 'stopped'}  {reason}")
        if not ok:
            failures.append(f"{check['id']}: {'passed' if passed else 'stopped'}")

    good = sum(c["pass"] for c in data["fact_checks"])
    print()
    save_run("drafts", {
        "sensible_choice": f"{sensible}/{len(data['situations'])}",
        "drafts_without_wrong_numbers": f"{clean}/{drafts}",
        "written_by_ai": f"{drafts - standard}/{drafts}",
        "bad_drafts_stopped": f"{stopped}/{len(data['fact_checks']) - good}",
        "good_drafts_allowed": f"{allowed}/{good}",
    }, failures)
    total, today_cost = client.ledger.spent()
    print(f"Credits: {today_cost:.3f} today, {total:.3f} total.")


if __name__ == "__main__":
    main()
