"""Orchestrator: one pass over all cases. This is what makes Peecha work on its own.

The planner decides WHEN (code), the case agent decides WHAT (AI), and you
decide whether it is sent. Nothing in this file can send a message.
"""

from datetime import date

from app import planner, trials
from app.agents.case_agent import TOP_LEVEL, decide, find_rule
from app.agents.fact_check import blanks_for, fill
from app.models import Case, CaseStore
from app.sarvam_client import SarvamClient

LAST_STEP = (
    "The company, its grievance officer and the National Consumer Helpline have all been contacted. "
    "The next step is legal help, which Peecha cannot give. Close the case, or tell me what to write."
)


def run_day(store: CaseStore, today: date) -> None:
    """Move every case to today. Refunds are checked after their date, trials before it. Free: no AI."""
    planner.run_day(store, today)
    for case in store.all():
        if case.kind == "trial":
            updated, note = trials.new_day(case, today)
            if updated != case:
                store.save(updated, today, "reminder", note)


def work(store: CaseStore, today: date, client: SarvamClient, known_names: tuple[str, ...] = ()) -> list[Case]:
    """Check the dates, then prepare whatever is needed. Returns the cases the agent worked on.

    If Sarvam fails or a limit is reached, the case stays as it was and is tried next time.
    """
    run_day(store, today)
    done = []
    for case in store.all():
        if case.state not in planner.AGENT_STATES:
            continue
        history = store.history(case.id)
        if case.level == TOP_LEVEL and history[-1].kind != "you said":
            updated, note = planner.ask_user(case, LAST_STEP)
        else:
            decision = decide(case, history, today, client, known_names)
            if decision.kind == "draft":
                updated, note = planner.message_ready(case, decision.text, decision.level)
                if decision.standard:
                    note += " It is a standard one, because the AI's own drafts did not pass the fact check."
            else:
                updated, note = planner.ask_user(case, decision.text)
        store.save(updated, today, "peecha", note)
        done.append(updated)
    return done


def finished_message(case: Case, today: date) -> str:
    """The waiting draft with its blanks filled from this case, and only this case."""
    rule = find_rule(case.company)
    return fill(case.draft, blanks_for(case, today, rule["text"] if rule else ""))
