"""Reply reader: works out what a company's reply really means.

Sarvam Prism picks one label and gives its probability. It writes no text, so a
trick message can at worst cause a wrong label, and no label can close a case.
"""

from dataclasses import dataclass
from datetime import date

from app.agents.promise_finder import find_promises
from app.privacy import MaskedText, mask
from app.sarvam_client import SarvamClient

SURE = 0.8  # below this, the user decides

QUESTION = "A customer in India is waiting for a refund. What does this reply from the company mean for the refund?"
LABELS = {
    "paid": "It says the refund has already been paid, credited or completed",
    "new_date": "It says the money is still to come and gives an exact date or a number of hours or days by which the "
    "money itself will reach the customer",
    "dodge": "It gives no payment and no exact time for the money: an apology, 'we are looking into it', 'please wait', 'soon', "
    "a ticket number, a transfer to another team, or a time only for an update or a call back",
    "needs_info": "It asks the customer to send or do something before the refund can go ahead, such as sharing "
    "an order ID, a document or bank details",
    "refused": "It says the refund will not be paid, was rejected, or the customer is not eligible",
}


@dataclass(frozen=True)
class ReplyReading:
    label: str
    probability: float
    due: date | None = None  # only for "new_date"
    quote: str = ""  # the company's words that give the new date

    @property
    def sure(self) -> bool:
        return self.probability >= SURE


def read_reply(text: str, reply_date: date, client: SarvamClient, known_names: tuple[str, ...] = ()) -> ReplyReading:
    message: MaskedText = mask(text, known_names)
    probabilities = client.ask_choice("read_reply", QUESTION, LABELS, message)
    label = max(probabilities, key=probabilities.get)
    reading = ReplyReading(label, probabilities[label])
    if label != "new_date" or not reading.sure:
        return reading

    # Prism cannot copy out a date, so the promise finder does that part.
    promises = find_promises(text, reply_date, client, known_names, is_reply=True)
    dated = [p for p in promises if p.due and p.due_sure]
    if len({p.due for p in dated}) != 1:
        return reading  # none, or several: the planner will ask the user
    return ReplyReading(label, reading.probability, dated[0].due, dated[0].quote)
