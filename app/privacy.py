"""Privacy filter: hides personal details before any text leaves the laptop.

Plain code, not AI, because asking an AI to hide details would mean sending
them out first. Each detail becomes a label such as [ORDER_1]; the real value
stays here so it can be put back later.

Known limit: names are only caught after a greeting ("Dear Asha") or when the
user lists them in `known_names`. Patterns cannot recognise every name.
"""

import re
from dataclasses import dataclass, field

REMOVED = "[SECRET_REMOVED]"


@dataclass(frozen=True)
class MaskedText:
    """Text that has been through the filter. The Sarvam client accepts only this."""

    text: str
    # label -> real value. Stays on the laptop; repr=False keeps it out of logs.
    originals: dict[str, str] = field(default_factory=dict, repr=False)

    def restore(self, text: str) -> str:
        """Put the real values back into text that contains our labels."""
        return re.sub(r"\[[A-Z]+_\d+\]", lambda m: self.originals.get(m[0], m[0]), text)


_SECRET_WORD = r"(?:otp|one[- ]time (?:password|code)|cvv|upi pin|m?pin|passcode|password|verification code)"

# Secrets are deleted, never stored, not even on the laptop.
_SECRETS = [
    # "OTP is 482913", "your UPI PIN: 1234", "password = abc123"
    re.compile(rf"(\b{_SECRET_WORD}\b(?:\s+(?:for|to)\b[^.\n\d]{{0,60}})?\s*(?:is|hai|:|=|-)?\s*)(?=\S*\d)(\S+)", re.I),
    # "482913 is your OTP"
    re.compile(rf"()\b(\d{{4,8}})\b(?=\s+(?:is|hai)\b[^.\n]{{0,60}}\b{_SECRET_WORD}\b)", re.I),
]

# Order matters: specific patterns first. Only the group named "v" is replaced.
_PATTERNS = [
    ("LINK", re.compile(r"(?P<v>\b(?:https?://|www\.)[^\s<>]+)", re.I)),
    ("EMAIL", re.compile(r"(?P<v>\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+)")),
    ("UPI", re.compile(r"(?P<v>\b[\w.-]{2,}@[A-Za-z]{2,})\b")),
    ("CARD", re.compile(r"(?<!\d)(?P<v>\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{4})(?!\d)")),
    ("ORDER", re.compile(r"(?<!\d)(?P<v>\d{3}-\d{7}-\d{7})(?!\d)")),
    # An ID after a word like order, PNR or UTR. It must contain a digit.
    ("ORDER", re.compile(
        r"\b(?:order|booking|pnr|ref(?:erence)?|txn|transaction|utr|rrn|ticket|complaint|case|request|refund id|arn)\b"
        r"(?:\s*(?:id|no|number|num))?\.?\s*(?:is\s+)?[:#=-]?\s*#?"
        r"(?P<v>(?=[A-Z0-9/-]*\d)[A-Z0-9][A-Z0-9/-]{5,})\b", re.I)),
    # Account or card endings: "A/c XX1234", "account ending 1234", "****1234"
    ("ACCOUNT", re.compile(
        r"(?:\b(?:a/c|acct?|account|card)\b\.?\s*(?:no\.?|number)?\s*(?:ending\s*(?:in|with)?)?\s*[:#]?\s*)"
        r"(?P<v>[Xx*]*\d{3,18})\b", re.I)),
    ("ACCOUNT", re.compile(r"(?P<v>(?:[Xx]{2,}|\*{2,})-?\d{3,6})\b")),
    ("PHONE", re.compile(r"(?<![\d.,])(?P<v>(?:\+?91[ -]?|0)?[6-9]\d{4}[ -]?\d{5})(?![\d,])")),
    # Any other long run of digits is treated as private.
    ("NUMBER", re.compile(r"(?<![\d.,])(?P<v>\d{9,18})(?![\d,])")),
    ("NAME", re.compile(
        r"\b(?:Dear|Hi|Hello|Hey|Namaste|Namaskar|Mr\.?|Mrs\.?|Ms\.?|DEAR|HI|HELLO)\s+"
        r"(?!(?:Customer|Sir|Madam|User|Team|Passenger|Member|There|All|CUSTOMER|SIR|MADAM|USER|PASSENGER)\b)"
        r"(?P<v>[A-Z][A-Za-z]+(?: [A-Z][A-Za-z]+){0,2})\b")),
]


def mask(text: str, known_names: tuple[str, ...] = ()) -> MaskedText:
    """Hide personal details. `known_names` are names the user asked us to hide."""
    originals: dict[str, str] = {}
    labels: dict[tuple[str, str], str] = {}
    counts: dict[str, int] = {}

    # A message could already contain text that looks like one of our labels.
    text = re.sub(r"\[([A-Z]+_\d+)\]", r"(\1)", text)

    for pattern in _SECRETS:
        text = pattern.sub(lambda m: m[1] + REMOVED, text)

    def label_for(kind: str, value: str) -> str:
        key = (kind, value)
        if key not in labels:
            counts[kind] = counts.get(kind, 0) + 1
            labels[key] = f"[{kind}_{counts[kind]}]"
            originals[labels[key]] = value
        return labels[key]

    def replacer(kind: str):
        def replace(m: re.Match) -> str:
            start, end = m.start("v") - m.start(), m.end("v") - m.start()
            return m[0][:start] + label_for(kind, m["v"]) + m[0][end:]
        return replace

    for name in sorted((n.strip() for n in known_names if n.strip()), key=len, reverse=True):
        text = re.sub(rf"(?<!\w)(?P<v>{re.escape(name)})(?!\w)", replacer("NAME"), text, flags=re.I)
    for kind, pattern in _PATTERNS:
        text = pattern.sub(replacer(kind), text)
    return MaskedText(text, originals)
