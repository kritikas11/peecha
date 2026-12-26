"""The facts Peecha keeps about a refund or a free trial, and where they are saved."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path


@dataclass
class Promise:
    company: str
    amount: Decimal | None
    due: date | None
    quote: str  # the company's exact words
    says_paid: bool  # the company claims the money was already credited
    to_check: list[str] = field(default_factory=list)  # what the user must confirm or fill in
    due_sure: bool = True  # False if the date does not match the words in the message


@dataclass(frozen=True)
class Case:
    id: int
    state: str
    company: str
    amount: Decimal | None
    message_date: date
    due: date | None  # refund: the date the COMPANY promised. Trial: the day it will charge you
    quote: str
    check_on: date | None  # when Peecha looks at the case next
    says_paid: bool = False  # the company claims it already paid, so `due` is not a promise
    level: int = 0  # the highest escalation level already contacted
    draft: str = ""  # waiting for your approval; still has blanks such as {amount}
    draft_level: int = 0
    tries: int = 0  # messages already sent to the current level
    kind: str = "refund"  # or "trial"
    proof: str = ""  # the message that confirms a cancellation
    # On a refund case, these two mean: charged after cancelling, so nobody promised this refund.
    cancelled_on: date | None = None
    charged_on: date | None = None


@dataclass(frozen=True)
class Event:
    day: date
    kind: str
    note: str


def _day(text: str | None) -> date | None:
    return date.fromisoformat(text) if text else None


def first_late_day(due: date) -> date:
    """A promise "by 28 December" still has all of the 28th. It is broken on the 29th."""
    return due + timedelta(days=1)


class CaseStore:
    """Cases, plus a history of everything that happened to them (the agent's memory)."""

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS cases (id INTEGER PRIMARY KEY, kind TEXT, state TEXT, company TEXT,"
                " amount TEXT, message_date TEXT, due TEXT, quote TEXT, says_paid INTEGER, check_on TEXT)"
            )
            if "check_on" not in [row[1] for row in db.execute("PRAGMA table_info(cases)")]:
                # Databases made on Day 1 do not have this column yet.
                db.execute("ALTER TABLE cases ADD COLUMN check_on TEXT")
                db.execute("UPDATE cases SET check_on = due")
            columns = [row[1] for row in db.execute("PRAGMA table_info(cases)")]
            for name, kind in (
                ("level", "INTEGER"), ("draft", "TEXT"), ("draft_level", "INTEGER"), ("tries", "INTEGER"),
                ("proof", "TEXT"), ("cancelled_on", "TEXT"), ("charged_on", "TEXT"),
            ):
                if name not in columns:
                    default = "''" if kind == "TEXT" else "0"
                    db.execute(f"ALTER TABLE cases ADD COLUMN {name} {kind} NOT NULL DEFAULT {default}")
            # Older versions checked on the promised day itself, before it was over.
            db.execute(
                "UPDATE cases SET check_on = date(due, '+1 day')"
                " WHERE check_on = due AND says_paid = 0 AND kind = 'refund' AND state IN ('watching', 'promised_again')"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, case_id INTEGER, day TEXT,"
                " kind TEXT, note TEXT)"
            )
            db.execute("CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT)")

    def setting(self, name: str, default: str = "") -> str:
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT value FROM settings WHERE name = ?", (name,)).fetchone()
        return row[0] if row else default

    def set_setting(self, name: str, value: str) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (name, value))

    def add_refund(self, promise: Promise, message_date: date) -> int:
        due = promise.due.isoformat() if promise.due else None
        # "Already paid" can be checked at once. Anything else gets its whole promised day.
        check_on = first_late_day(promise.due).isoformat() if promise.due and not promise.says_paid else due
        with closing(sqlite3.connect(self.path)) as db, db:
            case_id = db.execute(
                "INSERT INTO cases (kind, state, company, amount, message_date, due, quote, says_paid, check_on)"
                " VALUES ('refund', 'watching', ?, ?, ?, ?, ?, ?, ?)",
                (
                    promise.company,
                    None if promise.amount is None else str(promise.amount),
                    message_date.isoformat(),
                    due,
                    promise.quote,
                    promise.says_paid,
                    check_on,
                ),
            ).lastrowid
            self._log(db, case_id, message_date, "promise", promise.quote)
            return case_id

    def add_trial(self, company: str, amount: Decimal | None, charge_day: date, quote: str, check_on: date,
                  message_date: date) -> int:
        with closing(sqlite3.connect(self.path)) as db, db:
            case_id = db.execute(
                "INSERT INTO cases (kind, state, company, amount, message_date, due, quote, says_paid, check_on)"
                " VALUES ('trial', 'watching', ?, ?, ?, ?, ?, 0, ?)",
                (company, None if amount is None else str(amount), message_date.isoformat(), charge_day.isoformat(),
                 quote, check_on.isoformat()),
            ).lastrowid
            self._log(db, case_id, message_date, "trial", quote)
            return case_id

    def add_wrong_charge(self, trial: Case, amount: Decimal, charged_on: date, today: date) -> int:
        """A trial that charged you after you cancelled becomes a refund case, with the proof."""
        with closing(sqlite3.connect(self.path)) as db, db:
            case_id = db.execute(
                "INSERT INTO cases (kind, state, company, amount, message_date, quote, says_paid, proof,"
                " cancelled_on, charged_on) VALUES ('refund', 'due', ?, ?, ?, '', 0, ?, ?, ?)",
                (trial.company, str(amount), today.isoformat(), trial.proof, trial.cancelled_on.isoformat(),
                 charged_on.isoformat()),
            ).lastrowid
            self._log(db, case_id, today, "charge",
                      f"The subscription was cancelled on {trial.cancelled_on}, but {trial.company} charged ₹{amount:,}"
                      f" on {charged_on}.")
            return case_id

    @staticmethod
    def _log(db: sqlite3.Connection, case_id: int, day: date, kind: str, note: str) -> None:
        db.execute(
            "INSERT INTO events (case_id, day, kind, note) VALUES (?, ?, ?, ?)", (case_id, day.isoformat(), kind, note)
        )

    def all(self) -> list[Case]:
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(
                "SELECT id, state, company, amount, message_date, due, quote, check_on, says_paid,"
                " level, draft, draft_level, tries, kind, proof, cancelled_on, charged_on FROM cases ORDER BY id"
            ).fetchall()
        return [
            Case(
                r[0], r[1], r[2], None if r[3] is None else Decimal(r[3]), _day(r[4]), _day(r[5]), r[6], _day(r[7]),
                bool(r[8]), *r[9:15], _day(r[15]), _day(r[16]),
            )
            for r in rows
        ]

    def get(self, case_id: int) -> Case:
        for case in self.all():
            if case.id == case_id:
                return case
        raise KeyError(f"There is no case {case_id}.")

    def save(self, case: Case, day: date, kind: str, note: str) -> None:
        """Save the case and what happened, together or not at all."""
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "UPDATE cases SET state = ?, company = ?, amount = ?, due = ?, quote = ?, check_on = ?, says_paid = ?,"
                " level = ?, draft = ?, draft_level = ?, tries = ?, proof = ?, cancelled_on = ? WHERE id = ?",
                (
                    case.state,
                    case.company,
                    None if case.amount is None else str(case.amount),
                    case.due.isoformat() if case.due else None,
                    case.quote,
                    case.check_on.isoformat() if case.check_on else None,
                    case.says_paid,
                    case.level,
                    case.draft,
                    case.draft_level,
                    case.tries,
                    case.proof,
                    case.cancelled_on.isoformat() if case.cancelled_on else "",
                    case.id,
                ),
            )
            self._log(db, case.id, day, kind, note)

    def history(self, case_id: int) -> list[Event]:
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT day, kind, note FROM events WHERE case_id = ? ORDER BY id", (case_id,)).fetchall()
        return [Event(date.fromisoformat(day), kind, note) for day, kind, note in rows]
