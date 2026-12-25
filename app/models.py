"""The facts Peecha keeps about a refund, and where they are saved."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date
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


class CaseStore:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS cases (id INTEGER PRIMARY KEY, kind TEXT, state TEXT, company TEXT,"
                " amount TEXT, message_date TEXT, due TEXT, quote TEXT, says_paid INTEGER)"
            )

    def add_refund(self, promise: Promise, message_date: date) -> int:
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(
                "INSERT INTO cases (kind, state, company, amount, message_date, due, quote, says_paid)"
                " VALUES ('refund', 'watching', ?, ?, ?, ?, ?, ?)",
                (
                    promise.company,
                    None if promise.amount is None else str(promise.amount),
                    message_date.isoformat(),
                    promise.due.isoformat() if promise.due else None,
                    promise.quote,
                    promise.says_paid,
                ),
            ).lastrowid
