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
from typing import Literal

import uvicorn
from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import planner, trials, updates
from app.agents.case_agent import LEVELS, find_rule
from app.agents.promise_finder import find_promises
from app.agents.proof_reader import amount_charged, confirms_cancellation
from app.agents.reply_reader import read_reply
from app.agents.trial_finder import find_trials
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
MAX_PICTURE = 5 * 1024 * 1024
PICTURES = {b"\x89PNG\r\n\x1a\n": "png", b"\xff\xd8\xff": "jpeg"}  # how each file type begins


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
    kind: Literal["refund", "trial"] = "refund"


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


class Language(BaseModel):
    language: Literal["en", "hi", "hinglish"]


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

    @property
    def language(self) -> str:
        """Empty until you choose. There is no default."""
        return self.store.setting("language")

    def check(self) -> None:
        with self.lock:
            work(self.store, self.today, self.client, self.names)

    def show(self, case: Case) -> dict:
        history = self.store.history(case.id)
        rule = find_rule(case.company)
        trial = case.kind == "trial"
        steps = trials.cancel_steps(case.company) if case.state == "cancelling" else None
        return {
            "id": case.id,
            "kind": case.kind,
            "update": updates.update(case, history, self.today, self.language) if self.language else "",
            "finished": case.state in (trials.FINISHED if trial else planner.FINISHED),
            "asks_you": case.state in (trials.ASKS_YOU if trial else ("waiting_approval", "needs_you")),
            "steps": steps,
            "reminder": history[-1].note if trial and history[-1].kind == "reminder" else "",
            "proof": case.proof,
            "wrong_charge": not trial and case.cancelled_on is not None,
            "cancelled_on": case.cancelled_on and case.cancelled_on.isoformat(),
            "charged_on": case.charged_on and case.charged_on.isoformat(),
            "company": case.company,
            "amount": None if case.amount is None else f"₹{case.amount:,}",
            "state": case.state,
            "next": (trials if trial else planner).NEXT_STEP[case.state],
            "due": case.due and case.due.isoformat(),
            "check_on": case.check_on and case.check_on.isoformat(),
            "says_paid": case.says_paid,
            "quote": case.quote,
            "message": finished_message(case, self.today) if case.draft else "",
            "to": LEVELS.get(case.draft_level, ""),
            "to_helpline": case.draft_level == max(LEVELS),
            "rule_source": rule["source"] if rule and "{rule}" in case.draft else "",
            "question": history[-1].note if case.state == "needs_you" else "",
            "needs_date": case.state == "needs_you" and case.due is None and case.level == 0
            and not case.cancelled_on,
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
                "language": self.language,
                "languages": updates.LANGUAGES,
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

    def find_trials(self, wanted: FindRequest) -> list[dict]:
        return [
            {
                "company": t.company,
                "amount": None if t.amount is None else str(t.amount),
                "due": t.due and t.due.isoformat(),
                "quote": t.quote,
                "to_check": t.to_check,
            }
            for t in find_trials(wanted.text, wanted.day or self.today, self.client, self.names)
        ]

    def add(self, new: NewCase) -> None:
        with self.lock:
            if new.kind == "trial":
                if new.due is None:
                    raise planner.NotAllowed("When will it charge you? Please add the date.")
                case_id = self.store.add_trial(new.company.strip(), new.amount, new.due, without_secrets(new.quote),
                                               trials.first_reminder(new.due, self.today), new.day or self.today)
                if self.demo:
                    company.assign(self.store, case_id, new.personality)
                return
            promise = Promise(new.company.strip(), new.amount, new.due, without_secrets(new.quote), new.says_paid)
            case_id = self.store.add_refund(promise, new.day or self.today)
            if self.demo:
                company.assign(self.store, case_id, new.personality)

    def trial_step(self, case: Case, action: str, step: Step) -> None:
        today, text = self.today, without_secrets(step.text)
        if action == "keep":
            kind, (updated, note) = "you said", trials.keep(case)
        elif action == "cancel":
            kind, (updated, note) = "you said", trials.cancel(case, today)
        elif action == "proof" and text:
            updated, note = trials.cancelled(case, today, text)  # checked first, so a wrong step costs nothing
            if not confirms_cancellation(step.text, self.client, self.names):
                raise planner.NotAllowed("I am not sure this message says it is cancelled, so I did not save it. "
                                         "Check the message, or choose \"I cancelled it, but have no message\".")
            kind = "proof"
        elif action == "no_proof":
            kind, (updated, note) = "you said", trials.cancelled(case, today)
        elif action == "not_charged":
            kind, (updated, note) = "you said", trials.not_charged(case)
        elif action == "charged":
            charged_on = step.day or today
            updated, note = trials.charged(case, charged_on, today)
            amount = step.amount or amount_charged(text)
            if amount is None:
                raise planner.NotAllowed("How much did they take? Please type the amount.")
            self.store.save(updated, today, "charge", f"{note} They wrote: {text}" if text else note)
            new_id = self.store.add_wrong_charge(case, amount, charged_on, today)
            if self.demo:
                company.follow(self.store, case.id, new_id)
            self.check()
            return
        elif action == "close":
            kind, (updated, note) = "closed", trials.close(case)
        else:
            raise planner.NotAllowed("Something is missing. Please fill in the box first.")
        self.store.save(updated, today, kind, note)

    def speak(self, case_id: int) -> bytes:
        if not self.language:
            raise planner.NotAllowed("Choose a language for your updates first.")
        with self.lock:
            case, history = self.store.get(case_id), self.store.history(case_id)
        return updates.speak(case, history, self.today, self.language, self.client, self.names)

    def step(self, case_id: int, action: str, step: Step) -> None:
        with self.lock:
            case, today = self.store.get(case_id), self.today
            if case.kind == "trial":
                return self.trial_step(case, action, step)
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
                if skip.until_needed and any(self.just_asked(case, before[case.id]) for case in self.store.all()):
                    break

    def just_asked(self, case: Case, before: str) -> bool:
        if case.kind == "trial":  # a second reminder does not change the state
            last = self.store.history(case.id)[-1]
            return case.state in trials.ASKS_YOU and last.kind == "reminder" and last.day == self.today
        return case.state in ("waiting_approval", "needs_you") and case.state != before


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
            "default-src 'self'; style-src 'self'; script-src 'self'; media-src 'self' blob:; frame-ancestors 'none'"
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    def explain(_: Request, problem: Exception) -> JSONResponse:
        return JSONResponse({"error": str(problem.args[0]) if problem.args else "Something went wrong."}, 400)

    for kind in (planner.NotAllowed, KeyError, ValueError, CreditLimitReached, SarvamProblem):
        app.add_exception_handler(kind, explain)

    for name in ("app.js", "left.js", "style.css"):
        app.add_api_route(f"/{name}", lambda name=name: FileResponse(WEB / name), include_in_schema=False)

    @app.get("/")
    def page():
        return FileResponse(WEB / "index.html")

    @app.get("/left")
    def left_page():
        return FileResponse(WEB / "left.html")

    @app.get("/api/left")
    def left():
        """What left my laptop. Private details were hidden before it was sent, and before it was saved here."""
        return {"calls": desk.client.ledger.recent()}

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
        return {"promises": desk.find(wanted), "trials": desk.find_trials(wanted)}

    @app.post("/api/cases")
    def add(new: NewCase):
        desk.add(new)
        desk.check()
        return desk.state()

    @app.post("/api/cases/{case_id}/{action}")
    def step(case_id: int, action: str, step: Step):
        desk.step(case_id, action, step)
        return desk.state()

    @app.post("/api/screenshot")
    async def screenshot(request: Request):
        picture = b""
        async for part in request.stream():
            picture += part
            if len(picture) > MAX_PICTURE:
                raise ValueError("This picture is too big. The limit is 5 MB.")
        kind = next((kind for start, kind in PICTURES.items() if picture.startswith(start)), None)
        if kind is None:
            raise ValueError("Please choose a PNG or JPG picture.")
        return {"text": without_secrets(await run_in_threadpool(desk.client.read_screenshot, picture, kind))}

    @app.post("/api/speak/{case_id}")
    def speak(case_id: int):
        return Response(desk.speak(case_id), media_type="audio/wav")

    @app.post("/api/language")
    def language(new: Language):
        desk.store.set_setting("language", new.language)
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
