"""The only file allowed to call Sarvam AI.

Every call: accepts masked text only, reserves its worst-case cost, is refused
if that would pass a limit, and is logged with exactly what was sent.
"""

import base64
import hashlib
import json
import os
import re
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.privacy import MaskedText

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "peecha.db"

TOTAL_LIMIT = 600.0  # credits; 1 credit = INR 1. The account holds 1,100.
DAILY_LIMIT = 150.0

# INR per 1M tokens, from docs.sarvam.ai pricing, checked 25 Dec 2026.
# 105B is at an introductory price until the end of 2026.
CHAT_MODEL = "sarvam-105b"
INPUT_PRICE, OUTPUT_PRICE = 10.0, 25.0
DECISION_MODEL = "sarvam-prism"
DECISION_PRICE = 4.0  # input only; it writes nothing. Checked 26 Dec 2026.
VOICE_MODEL = "bulbul:v4-flash"
VOICE_PRICE = 2.0  # INR per 1,000 characters. Checked 27 Dec 2026.
SCREENSHOT_MODEL = "document-ai parse"
SCREENSHOT_PRICE = 0.5  # INR per page. Checked 27 Dec 2026.
SCREENSHOT_WAIT = 90  # seconds
GST = 1.18


class CreditLimitReached(Exception):
    """Our own limit, reached before Sarvam's."""


class SarvamProblem(Exception):
    """A call failed. The message is safe to show to the user."""


class UnusableAnswer(SarvamProblem):
    """Sarvam answered, but the answer was cut off or in the wrong form."""


def chat_cost(input_tokens: int, output_tokens: int) -> float:
    return (input_tokens * INPUT_PRICE + output_tokens * OUTPUT_PRICE) / 1_000_000 * GST


def decision_cost(input_tokens: int) -> float:
    return input_tokens * DECISION_PRICE / 1_000_000 * GST


def read_api_key() -> str:
    key = os.environ.get("SARVAM_API_KEY", "")
    env_file = ROOT / ".env"
    if not key and env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "SARVAM_API_KEY":
                key = value.strip().strip("\"'")
    if not key:
        raise SarvamProblem("No API key found. Copy .env.example to .env and add your key there.")
    return key


class Ledger:
    """Cost log, limits, saved answers, and the record of what left the laptop."""

    def __init__(self, path: Path = DB_PATH, total: float = TOTAL_LIMIT, daily: float = DAILY_LIMIT):
        self.path, self.total, self.daily = path, total, daily
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._open()) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS calls (id INTEGER PRIMARY KEY, day TEXT, time TEXT,"
                " purpose TEXT, model TEXT, sent TEXT, cost REAL, status TEXT)"
            )
            db.execute("CREATE TABLE IF NOT EXISTS answers (key TEXT PRIMARY KEY, answer TEXT)")

    def _open(self) -> sqlite3.Connection:
        # isolation_level=None: each statement saves at once unless we BEGIN.
        return sqlite3.connect(self.path, isolation_level=None, timeout=10)

    @staticmethod
    def _spent(db: sqlite3.Connection, day: str) -> tuple[float, float]:
        return db.execute(
            "SELECT COALESCE(SUM(cost), 0), COALESCE(SUM(CASE WHEN day = ? THEN cost END), 0) FROM calls",
            (day,),
        ).fetchone()

    def spent(self) -> tuple[float, float]:
        """(total, today)"""
        with closing(self._open()) as db:
            return self._spent(db, datetime.now().date().isoformat())

    def reserve(self, purpose: str, model: str, sent: str, worst_cost: float) -> int:
        now = datetime.now()
        day = now.date().isoformat()
        with closing(self._open()) as db:
            db.execute("BEGIN IMMEDIATE")  # two calls cannot both take the last credits
            total, today = self._spent(db, day)
            for name, used, limit in (("total", total, self.total), ("daily", today, self.daily)):
                if used + worst_cost > limit:
                    db.execute("ROLLBACK")
                    raise CreditLimitReached(
                        f"Stopped before spending: the {name} limit is {limit:g} credits, {used:.2f} are used, "
                        f"and this call could cost up to {worst_cost:.2f}."
                    )
            row = db.execute(
                "INSERT INTO calls (day, time, purpose, model, sent, cost, status) VALUES (?,?,?,?,?,?,?)",
                (day, now.isoformat(timespec="seconds"), purpose, model, sent, worst_cost, "reserved"),
            ).lastrowid
            db.execute("COMMIT")
            return row

    def settle(self, call_id: int, status: str, cost: float | None = None) -> None:
        """Record the real cost. With cost=None the worst case stays counted."""
        with closing(self._open()) as db:
            db.execute("UPDATE calls SET status = ?, cost = COALESCE(?, cost) WHERE id = ?", (status, cost, call_id))

    def recent(self, count: int = 200) -> list[dict]:
        """What left the laptop, newest first."""
        with closing(self._open()) as db:
            rows = db.execute("SELECT time, purpose, model, sent, cost, status FROM calls ORDER BY id DESC LIMIT ?", (count,))
            return [dict(zip(("time", "purpose", "model", "sent", "cost", "status"), row)) for row in rows]

    def saved_answer(self, key: str) -> str | None:
        with closing(self._open()) as db:
            row = db.execute("SELECT answer FROM answers WHERE key = ?", (key,)).fetchone()
            return row[0] if row else None

    def save_answer(self, key: str, answer: str) -> None:
        with closing(self._open()) as db:
            db.execute("INSERT OR REPLACE INTO answers VALUES (?, ?)", (key, answer))


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass(frozen=True)
class ToolTurn:
    """One step of an agent: the tool it chose, and what our code answered."""

    call: ToolCall
    result: MaskedText


class SarvamClient:
    def __init__(self, ledger: Ledger | None = None, sdk=None):
        self.ledger = ledger or Ledger()
        self._sdk = sdk  # tests pass a fake here, so they never spend credits

    def _connect(self):
        if self._sdk is None:
            from sarvamai import SarvamAI

            self._sdk = SarvamAI(api_subscription_key=read_api_key(), timeout=90)
        return self._sdk

    def _run(self, call_id: int, call, request: dict):
        """Make one reserved call. If it fails, record that and explain it simply."""
        try:
            # No automatic retries: every attempt must pass the credit check.
            return call(**request, request_options={"max_retries": 0})
        except Exception as error:
            code = getattr(error, "status_code", None)
            # Sarvam refused it, so nothing ran. Otherwise it may have been charged.
            refused = code is not None and 400 <= code < 500
            self.ledger.settle(call_id, f"failed ({code or type(error).__name__})", 0.0 if refused else None)
            reasons = {
                402: "Sarvam says the account has no credits left.",
                403: "Sarvam did not accept the API key. Check it in .env.",
                429: "Sarvam is busy or we are calling too fast. Try again in a minute.",
            }
            raise SarvamProblem(reasons.get(code, f"Sarvam call failed ({code or type(error).__name__}).")) from error

    def speak(self, text: MaskedText, language: str, voice: str) -> bytes:
        """Turn a short update into speech with Bulbul. Returns WAV audio."""
        if not isinstance(text, MaskedText):
            raise TypeError("Text must go through app.privacy.mask() before it can be sent.")
        request = {
            "text": text.text, "language_code": language, "speaker": voice, "model": VOICE_MODEL,
            "enable_preprocessing": True,  # reads amounts and dates as words
        }
        key = hashlib.sha256(json.dumps(request, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if (saved := self.ledger.saved_answer(key)) is not None:
            return base64.b64decode(saved)

        sdk = self._connect()
        cost = len(text.text) * VOICE_PRICE / 1000 * GST
        call_id = self.ledger.reserve("speak", VOICE_MODEL, text.text, cost)
        response = self._run(call_id, sdk.text_to_speech.convert, request)
        audio = "".join(response.audios or [])
        if not audio:
            self.ledger.settle(call_id, "unusable answer", cost)
            raise UnusableAnswer("Sarvam sent no sound.")
        self.ledger.settle(call_id, "ok", cost)
        self.ledger.save_answer(key, audio)
        return base64.b64decode(audio)

    def read_screenshot(self, picture: bytes, kind: str) -> str:
        """Turn one picture into text with Document AI.

        The only call that sends something unmasked: details inside a picture
        cannot be hidden first. The page warns the user before every upload.
        """
        if kind not in ("png", "jpeg"):
            raise ValueError("Please choose a PNG or JPG picture.")
        sdk = self._connect()
        cost = SCREENSHOT_PRICE * GST
        sent = f"One screenshot ({len(picture) // 1024 + 1} KB). It was sent as it is: details in a picture cannot be hidden."
        call_id = self.ledger.reserve("read_screenshot", SCREENSHOT_MODEL, sent, cost)
        job = self._run(call_id, sdk.doc_ai.parse, {
            "file": [(f"screenshot.{kind}", picture, f"image/{kind}")], "language": "hi-IN", "output_format": "md",
        })  # hi-IN reads the English in a message too
        deadline = time.monotonic() + SCREENSHOT_WAIT
        while True:
            status = self._run(call_id, sdk.doc_ai.get_status, {"job_id": job.job_id}).status
            if status in ("completed", "partially_completed"):
                break
            if status in ("failed", "rejected") or time.monotonic() > deadline:
                self.ledger.settle(call_id, f"failed ({status})", cost)
                raise SarvamProblem("Sarvam could not read this picture. Try a clearer one, or paste the text instead.")
            time.sleep(1.5)
        result = self._run(call_id, sdk.doc_ai.get_results, {"job_id": job.job_id})
        self.ledger.settle(call_id, "ok", cost)
        blocks = [block for document in result.documents for page in document.pages
                  for block in sorted(page.blocks, key=lambda block: block.reading_order or 0)]
        text = "\n\n".join(re.sub(r"<[^>]+>", " ", block.text or "").strip() for block in blocks)
        if not text.strip():
            raise UnusableAnswer("I found no text in this picture.")
        return text.strip()

    def ask_json(
        self, purpose: str, instructions: str, user_text: MaskedText, schema: dict, max_tokens: int = 4000
    ) -> dict:
        """Ask Sarvam 105B for an answer in a fixed JSON format.

        `instructions` must be our own fixed text, never text from the user.
        """
        if not isinstance(user_text, MaskedText):
            raise TypeError("Text must go through app.privacy.mask() before it can be sent.")

        request = {
            "model": CHAT_MODEL,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": user_text.text},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": purpose, "strict": True, "schema": schema},
            },
            # Thinking must stay off here. On 25 Dec 2026, strict JSON with thinking on
            # returned empty or endless answers; with it off, the same prompt worked.
            "reasoning_effort": "none",
            "temperature": 0.0,
            "max_tokens": max_tokens,
        }
        return self._chat(purpose, request, user_text.text, lambda message: json.loads(message.content), "valid JSON")

    def ask_tool(
        self, purpose: str, instructions: str, user_text: MaskedText, turns: list[ToolTurn], tools: list[dict],
        max_tokens: int = 1500, temperature: float = 0.0,
    ) -> ToolCall:
        """Ask Sarvam 105B to choose one tool. Our code runs it; the model never can.

        `instructions` and `tools` must be our own text, never text from the user.
        """
        if not all(isinstance(text, MaskedText) for text in [user_text, *(turn.result for turn in turns)]):
            raise TypeError("Text must go through app.privacy.mask() before it can be sent.")

        messages = [{"role": "system", "content": instructions}, {"role": "user", "content": user_text.text}]
        for turn in turns:
            function = {"name": turn.call.name, "arguments": json.dumps(turn.call.arguments, ensure_ascii=False)}
            messages.append(
                {"role": "assistant", "tool_calls": [{"id": turn.call.id, "type": "function", "function": function}]}
            )
            messages.append({"role": "tool", "tool_call_id": turn.call.id, "content": turn.result.text})
        request = {
            "model": CHAT_MODEL,
            "messages": messages,
            "tools": tools,
            "tool_choice": "required",
            "parallel_tool_calls": False,
            "reasoning_effort": "none",
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        def read(message) -> dict:
            call = message.tool_calls[0]
            arguments = json.loads(call.function.arguments or "{}")
            if not isinstance(arguments, dict):
                raise ValueError("arguments")
            return {"id": call.id, "name": call.function.name, "arguments": arguments}

        sent = json.dumps(messages[1:], ensure_ascii=False)
        return ToolCall(**self._chat(purpose, request, sent, read, "a tool call"))

    def _chat(self, purpose: str, request: dict, sent: str, read, wanted: str) -> dict:
        """One chat call: saved answer first, then the credit check, the call and the log."""
        as_text = json.dumps(request, sort_keys=True, ensure_ascii=False)
        key = hashlib.sha256(as_text.encode()).hexdigest()
        if (saved := self.ledger.saved_answer(key)) is not None:
            return json.loads(saved)

        sdk = self._connect()
        # A token is at least one byte, so the byte count is a safe upper bound.
        worst = chat_cost(len(as_text.encode()), request["max_tokens"])
        call_id = self.ledger.reserve(purpose, CHAT_MODEL, sent, worst)
        response = self._run(call_id, sdk.chat.completions_v2, request)

        usage = response.usage
        cost = chat_cost(usage.prompt_tokens, usage.completion_tokens) if usage else None
        choice = response.choices[0]
        try:
            if choice.finish_reason not in ("stop", "tool_calls"):
                raise ValueError(choice.finish_reason)
            answer = read(choice.message)
        except (TypeError, ValueError, IndexError, AttributeError) as error:
            self.ledger.settle(call_id, "unusable answer", cost)
            raise UnusableAnswer(f"Sarvam's answer was cut off or was not {wanted}.") from error
        self.ledger.settle(call_id, "ok", cost)
        self.ledger.save_answer(key, json.dumps(answer, ensure_ascii=False))
        return answer

    def ask_choice(self, purpose: str, question: str, options: dict[str, str], text: MaskedText) -> dict[str, float]:
        """Ask Sarvam Prism to pick one option. Returns a probability for each.

        `question` and `options` must be our own fixed text, never text from the user.
        """
        if not isinstance(text, MaskedText):
            raise TypeError("Text must go through app.privacy.mask() before it can be sent.")

        request = {
            "model": DECISION_MODEL,
            "state": text.text,
            "questions": {purpose: {"type": "choice", "instructions": question, "criteria": options}},
        }
        as_text = json.dumps(request, sort_keys=True, ensure_ascii=False)
        key = hashlib.sha256(as_text.encode()).hexdigest()
        if (saved := self.ledger.saved_answer(key)) is not None:
            return json.loads(saved)

        sdk = self._connect()
        # Byte count as an upper bound, plus room for the model's own fixed wording.
        worst = decision_cost(len(as_text.encode()) + 1000)
        call_id = self.ledger.reserve(purpose, DECISION_MODEL, text.text, worst)
        response = self._run(call_id, sdk.decisions.create, request)

        cost = decision_cost(response.usage.input_tokens) if response.usage else None
        answer = (response.answers or {}).get(purpose)
        probabilities = dict(getattr(answer, "probabilities", None) or {})
        if set(probabilities) != set(options):
            self.ledger.settle(call_id, "unusable answer", cost)
            raise SarvamProblem("Sarvam's answer did not match the options we gave.")
        self.ledger.settle(call_id, "ok", cost)
        self.ledger.save_answer(key, json.dumps(probabilities))
        return probabilities
