"""Fact check: every draft passes here before you see it.

The case agent never types facts. It writes blanks such as {amount}, and this
code fills them from the saved case. Then:
  1. Code rejects numbers, dates and links typed by the AI.
  2. Prism looks for what code cannot see: invented claims and threats.
"""

import re
from datetime import date

from app.models import Case
from app.privacy import MaskedText
from app.sarvam_client import SarvamClient

SURE = 0.8  # below this, the draft does not pass
MAX_LENGTH = 900

BLANK = re.compile(r"\{([a-z_]+)\}")
_LABEL = re.compile(r"\[([A-Z]+)_\d+\]")

_MONTHS = "January|February|March|April|June|July|August|September|October|November|December"
_TYPED_FACTS = re.compile(
    r"\d|₹|\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty|sixty"
    r"|seventy|eighty|ninety|hundred|thousand|lakh|crore|hazaar|hazar"
    r"|today|tomorrow|yesterday|monday|tuesday|wednesday|thursday|friday|saturday|sunday"
    rf"|{_MONTHS})\b",
    re.I,
)
_LINK = re.compile(r"https?:|www\.|@", re.I)

# Prism let a draft through that mentioned a reply that never came, so code checks it.
_LAST_REPLY = re.compile(r"\byour (?:last|latest|previous|recent) (?:reply|response|answer|message)\b", re.I)
_SILENCE = re.compile(r"(?:not|n't|never)(?: \w+)? (?:answered|replied|responded)|no (?:reply|response|answer)\b", re.I)
_TO_COMPANY = re.compile(
    r"\byou (?:have |had |also |now |already |still )*(?:promised|charged|told|said|gave|rejected|refused|answered|not|replied)\b"
    r"|\byour (?:last|latest|second|own|promise|grievance|support|company)\b", re.I)
_WRONG_VOICE = re.compile(r"\bthe customer(?:'s)?\b(?! (?:support|service|care))", re.I)

# The first message is a friendly reminder. Asking for a named person comes later.
_DEMANDS_A_PERSON = re.compile(r"\b(?:human|person|names?|named|manager|supervisor|representative)\b", re.I)

QUESTION = (
    "FACTS lists everything known about a customer's refund case. DRAFT is a message written for the customer to send. "
    "Asking for a refund, a date, a reason or a human is always fine. Is the DRAFT backed by the FACTS?"
)
OPTIONS = {
    "supported": "Everything the draft says happened is in the facts, and its tone is polite or firm",
    "invented": "The draft states something that is not in the facts, such as a phone call, an earlier complaint, "
    "a law, a loss, or something the company agreed to",
    "threat": "The draft threatens or insults, for example with police, court, legal action or bad reviews",
}


def blanks_for(case: Case, today: date, rule: str = "") -> dict[str, str]:
    """The only facts a message may contain, taken from this one case."""
    values = {}
    if case.company:
        values["company"] = case.company
    if case.amount is not None:
        values["amount"] = f"₹{case.amount:,}"
    if case.due and not case.says_paid:
        values["promised_date"] = f"{case.due.day} {case.due:%B %Y}"
        late = (today - case.due).days
        if late > 0:
            values["days_late"] = f"{late} day{'s' if late > 1 else ''}"
    if case.cancelled_on and case.charged_on:
        values["cancelled_date"] = f"{case.cancelled_on.day} {case.cancelled_on:%B %Y}"
        values["charged_date"] = f"{case.charged_on.day} {case.charged_on:%B %Y}"
    if rule:
        values["rule"] = rule
    return values


def fill(template: str, values: dict[str, str]) -> str:
    missing = set(BLANK.findall(template)) - set(values)
    if missing:
        raise ValueError(f"No value for: {', '.join(sorted(missing))}")
    return BLANK.sub(lambda m: values[m[1]], template)


def problems_in(
    template: str, values: dict[str, str], known_labels: dict[str, str], answered: bool, written: bool,
    to_company: bool = True, gentle: bool = False,
) -> list[str]:
    """What plain code can prove is wrong. The wording is for the agent, which gets one retry."""
    problems = []
    if not template.strip():
        return ["The message is empty."]
    if len(template) > MAX_LENGTH:
        problems.append(f"Keep the message under {MAX_LENGTH} characters.")
    unknown = sorted(set(BLANK.findall(template)) - set(values))
    if unknown:
        problems.append(f"These blanks do not exist for this case: {', '.join(unknown)}.")
    # A wrong charge has no promise yet, so the cancellation date is what makes the claim.
    claim = "promised_date" if "promised_date" in values else "cancelled_date"
    for needed in ("amount", claim):
        if needed in values and "{" + needed + "}" not in template:
            problems.append("The message must include {" + needed + "}.")
    # A right number can still be used wrongly, such as "no answer in {days_late}".
    if re.search(r"\{days_late\}(?! (?:late|overdue)\b)", template):
        problems.append('{days_late} may only be used as "{days_late} late".')
    for label in _LABEL.finditer(template):
        if label[0] not in known_labels or label[1] != "ORDER":
            problems.append(f"Do not use {label[0]}.")
    rest = _LABEL.sub("", BLANK.sub("", template))
    if "{" in rest or "}" in rest:
        problems.append("Curly brackets are only for the listed blanks.")
    if typed := _TYPED_FACTS.search(rest):
        problems.append(f'Do not type numbers, amounts, dates or days yourself ("{typed[0]}"). Use a listed blank or leave it out.')
    if not answered and _LAST_REPLY.search(rest):
        problems.append("The company has not replied, so do not mention a reply from it.")
    if not written and _SILENCE.search(rest):
        problems.append("This is the first message to the company, so do not say that it has not answered.")
    if gentle and _DEMANDS_A_PERSON.search(rest):
        problems.append("This is only a first reminder. Ask for a clear date, but not for a person or a name.")
    if not to_company and _TO_COMPANY.search(rest):
        problems.append("This goes to the helpline. Write about {company} by name, and never call it 'you'.")
    if not to_company and "{company}" not in template:
        problems.append("The message must include {company}.")
    if _WRONG_VOICE.search(rest):
        problems.append('Write as the customer, using "I" and "you". Do not write "the customer".')
    if _LINK.search(rest):
        problems.append("Do not include links or addresses.")
    return problems


def judge(message: str, facts: MaskedText, client: SarvamClient, to_company: bool = True) -> tuple[bool, str]:
    """Prism's check of the message with its blanks filled. Not sure counts as a fail."""
    reader = "the company" if to_company else "the National Consumer Helpline, not the company"
    voices = f'In the draft, "I" is the customer and "you" is {reader}.'
    text = MaskedText(f"FACTS\n{voices}\n{facts.text}\n\nDRAFT\n{message}", facts.originals)
    chances = client.ask_choice("fact_check", QUESTION, OPTIONS, text)
    if chances["supported"] >= SURE:
        return True, ""
    if chances["threat"] > chances["invented"]:
        return False, "The message may sound like a threat. Stay firm but polite."
    return False, "The message may state something that is not in the case. Only use what get_case returned."
