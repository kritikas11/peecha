"""The web page's server. Runs on this laptop only.

    python -m app.main            your real cases, on the real date
    python -m app.main --demo     pretend cases, with "skip days" and a pretend company

The two never share cases. They do share one credit limit.
While it runs, it checks the dates by itself, so messages are ready before you look.
"""

import argparse
import json
import sys
import threading
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import planner
from app.agents.case_agent import LEVELS, find_rule
from app.agents.promise_finder import find_promises
from app.agents.reply_reader import read_reply
from app.models import Case, CaseStore, Promise
from app.orchestrator import finished_message, work
from app.privacy import mask
from app.sarvam_client import DB_PATH, CreditLimitReached, SarvamClient, SarvamProblem
from simulator import company

WEB = Path(__file__).with_name("web")
DEMO_DB = DB_PATH.with_name("demo.db")
DEMO_START = date(2026, 12, 25)
CHECK_EVERY = 30 * 60  # seconds
MAX_SKIP = 60  # days


class FindRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)
    day: date | None = None


class NewCase(BaseModel):
    company: str = Field(min_length=1, max_length=80)
    amount: Decimal | None = Field(default=None, gt=0)
    due: date | None = None
    quote: str = Field(max_length=2_000)
    says_paid: bool = False
    day: date | None = None
    personality: str = "bot_loop"


class Step(BaseModel):
    text: str = Field(default="", max_length=20_000)
    amount: Decimal | None = Field(default=None, gt=0)
    company: str = Field(default="", max_length=80)
    day: date | None = None


class Skip(BaseModel):
    days: int = Field(default=1, ge=1, le=MAX_SKIP)
    until_needed: bool = False


class Names(BaseModel):
    names: list[str] = Field(max_length=20)


def without_secrets(text: str) -> str:
    """OTPs, PINs and passwords are deleted before anything is saved."""
    safe = mask(text)
    return safe.restore(safe.text).strip()


class Desk:
    """Everything the page can do. One action at a time, so two clicks cannot clash."""

    def __init__(self, store: CaseStore, client: SarvamClient, demo: bool):
        self.store, self.client, self.demo = store, client, demo
        self.lock = threading.RLock()

    @property
    def today(self) -> date:
        return date.fromisoformat(self.store.setting("today", DEMO_START.isoformat())) if self.demo else date.today()

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(json.loads(self.store.setting("names", "[]")))

    def check(self) -> None:
        with self.lock:
            work(self.store, self.today, self.client, self.names)

    def show(self, case: Case) -> dict:
        history = self.store.history(case.id)
        rule = find_rule(case.company)
        return {
            "id": case.id,
            "company": case.company,
            "amount": None if case.amount is None else f"₹{case.amount:,}",
            "state": case.state,
            "next": planner.NEXT_STEP[case.state],
            "due": case.due and case.due.isoformat(),
            "check_on": case.check_on and case.check_on.isoformat(),
            "says_paid": case.says_paid,
            "quote": case.quote,
            "message": finished_message(case, self.today) if case.draft else "",
            "to": LEVELS.get(case.draft_level, ""),
            "to_helpline": case.draft_level == max(LEVELS),
            "rule_source": rule["source"] if rule and "{rule}" in case.draft else "",
            "question": history[-1].note if case.state == "needs_you" else "",
            "needs_date": case.state == "needs_you" and case.due is None and case.level == 0,
            "money_in": self.demo and company.money_is_in(self.store, case.id, self.today),
            "history": [{"day": e.day.isoformat(), "kind": e.kind, "note": e.note} for e in history],
        }

    def state(self) -> dict:
        with self.lock:
            total, today = self.client.ledger.spent()
            return {
                "demo": self.demo,
                "today": self.today.isoformat(),
                "names": self.names,
                "cases": [self.show(case) for case in self.store.all()],
                "credits": {"used": round(total, 2), "limit": self.client.ledger.total, "today": round(today, 2)},
                "personalities": company.PERSONALITIES if self.demo else {},
            }

    def find(self, wanted: FindRequest) -> list[dict]:
        promises = find_promises(wanted.text, wanted.day or self.today, self.client, self.names)
        return [
            {
                "company": p.company,
                "amount": None if p.amount is None else str(p.amount),
                "due": p.due and p.due.isoformat(),
                "quote": p.quote,
                "says_paid": p.says_paid,
                "to_check": p.to_check,
            }
            for p in promises
        ]

    def add(self, new: NewCase) -> None:
        with self.lock:
            promise = Promise(new.company.strip(), new.amount, new.due, without_secrets(new.quote), new.says_paid)
            case_id = self.store.add_refund(promise, new.day or self.today)
            if self.demo:
                company.assign(self.store, case_id, new.personality)

    def step(self, case_id: int, action: str, step: Step) -> None:
        with self.lock:
            case, today = self.store.get(case_id), self.today
            if action == "send":
                message = finished_message(case, today) if case.draft else ""
                updated, note = planner.message_sent(case, today)
                kind, note = "sent", f"{note} To {LEVELS[case.draft_level]}: {message}"
            elif action == "paid":
                kind, (updated, note) = "arrived", planner.money_arrived(case)
            elif action == "close":
                kind, (updated, note) = "closed", planner.close(case)
            elif action == "date" and step.day:
                kind, (updated, note) = "you said", planner.set_date(case, step.day, today)
            elif action == "answer" and (step.text.strip() or step.amount):
                kind, (updated, note) = "you said", planner.user_answered(case, step.amount, step.company.strip())
                note = without_secrets(step.text) or f"The amount is ₹{step.amount:,}."
            elif action == "reply" and step.text.strip():
                reading = read_reply(step.text, today, self.client, self.names)
                kind, (updated, note) = "reply", planner.reply_received(case, reading, today)
                note = f"{note} They wrote: {without_secrets(step.text)}"
            else:
                raise planner.NotAllowed("Something is missing. Please fill in the box first.")
            self.store.save(updated, today, kind, note)
            if action in ("answer", "reply"):
                self.check()

    def skip(self, skip: Skip) -> None:
        """Demo only. Lives through each day in turn, so nothing is jumped over."""
        if not self.demo:
            raise planner.NotAllowed("Days can only be skipped in the demo.")
        with self.lock:
            for _ in range(MAX_SKIP if skip.until_needed else skip.days):
                before = {case.id: case.state for case in self.store.all()}
                self.store.set_setting("today", (self.today + timedelta(days=1)).isoformat())
                company.deliver_replies(self.store, self.today, self.client)
                self.check()
                waiting = [c for c in self.store.all() if c.state in ("waiting_approval", "needs_you")]
                if skip.until_needed and any(before[case.id] != case.state for case in waiting):
                    break


def make_app(desk: Desk) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    # Only this laptop's own address is accepted, so another website cannot reach Peecha.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.middleware("http")
    async def only_our_page(request: Request, call_next):
        # Browsers do not let other websites add this header without permission.
        if request.method == "POST" and request.headers.get("x-peecha") != "1":
            return JSONResponse({"error": "This request did not come from the Peecha page."}, 403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self'; script-src 'self'; frame-ancestors 'none'"
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    def explain(_: Request, problem: Exception) -> JSONResponse:
        return JSONResponse({"error": str(problem.args[0]) if problem.args else "Something went wrong."}, 400)

    for kind in (planner.NotAllowed, KeyError, ValueError, CreditLimitReached, SarvamProblem):
        app.add_exception_handler(kind, explain)

    for name in ("app.js", "style.css"):
        app.add_api_route(f"/{name}", lambda name=name: FileResponse(WEB / name), include_in_schema=False)

    @app.get("/")
    def page():
        return FileResponse(WEB / "index.html")

    @app.get("/api/state")
    def state():
        return desk.state()

    @app.get("/api/sample")
    def sample():
        return {"text": (WEB / "sample_messages.txt").read_text(encoding="utf-8") if desk.demo else ""}

    @app.post("/api/preview")
    def preview(wanted: FindRequest):
        return {"text": mask(wanted.text, desk.names).text}

    @app.post("/api/find")
    def find(wanted: FindRequest):
        return {"promises": desk.find(wanted)}

    @app.post("/api/cases")
    def add(new: NewCase):
        desk.add(new)
        desk.check()
        return desk.state()

    @app.post("/api/cases/{case_id}/{action}")
    def step(case_id: int, action: str, step: Step):
        desk.step(case_id, action, step)
        return desk.state()

    @app.post("/api/skip")
    def skip(skip: Skip):
        desk.skip(skip)
        return desk.state()

    @app.post("/api/names")
    def names(new: Names):
        desk.store.set_setting("names", json.dumps([n.strip()[:80] for n in new.names if n.strip()]))
        return desk.state()

    return app


def keep_checking(desk: Desk, stop: threading.Event) -> None:
    """The scheduler: this is what lets Peecha act without being asked."""
    while True:
        try:
            desk.check()
        except (CreditLimitReached, SarvamProblem) as problem:
            print(f"Will try again later: {problem}")
        if stop.wait(CHECK_EVERY):
            return


def main() -> None:
    parser = argparse.ArgumentParser(description="Open the Peecha page.")
    parser.add_argument("--demo", action="store_true", help="pretend cases, with skip days")
    parser.add_argument("--fresh", action="store_true", help="with --demo: start the demo again")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if args.demo and args.fresh:
        DEMO_DB.unlink(missing_ok=True)
    desk = Desk(CaseStore(DEMO_DB if args.demo else DB_PATH), SarvamClient(), args.demo)
    stop = threading.Event()
    threading.Thread(target=keep_checking, args=(desk, stop), daemon=True).start()
    print(f"Peecha is open at http://localhost:{args.port}  (Ctrl+C to stop)")
    uvicorn.run(make_app(desk), host="127.0.0.1", port=args.port, log_level="warning")
    stop.set()


if __name__ == "__main__":
    main()
