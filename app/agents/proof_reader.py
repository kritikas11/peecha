"""Proof reader: does this message really confirm a cancellation, and what was charged?

Prism only picks a label. The amount is read by code.
"""

import re
from decimal import Decimal

from app.agents.promise_finder import read_amount
from app.privacy import mask
from app.sarvam_client import SarvamClient

SURE = 0.8  # below this, it is not saved as proof

QUESTION = "A customer in India says this message proves that their subscription or free trial was cancelled. Does it?"
OPTIONS = {
    "confirmed": "It says the subscription, trial, membership or automatic payment has been cancelled, turned off or will not renew",
    "not_yet": "The cancellation is not finished: it is only a request, needs another step, failed, or was undone",
    "other": "It is about something else, such as an advert, a renewal, a payment, or an order that was cancelled",
}

_PRICE = re.compile(r"(?:₹|\brs\.?|\binr)\s*(\d[\d,]*(?:\.\d{1,2})?)", re.I)


def confirms_cancellation(text: str, client: SarvamClient, known_names: tuple[str, ...] = ()) -> bool:
    chances = client.ask_choice("read_proof", QUESTION, OPTIONS, mask(text, known_names))
    return chances["confirmed"] >= SURE


def amount_charged(text: str) -> Decimal | None:
    """The amount, if the message has exactly one. A balance next to it makes it unclear, so you are asked."""
    amounts = {read_amount(found) for found in _PRICE.findall(text)}
    return amounts.pop() if len(amounts) == 1 else None
