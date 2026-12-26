from datetime import date
from decimal import Decimal

import pytest

from app.agents.promise_finder import add_working_days, find_promises, read_amount
from app.models import CaseStore

FRIDAY = date(2026, 12, 25)
MESSAGE = "Dear Asha, your Amazon refund of Rs. 1,499 for order 402-1234567-7654321 will reach you in 3-5 business days."


class FakeClient:
    def __init__(self, *items):
        self.items, self.sent = items, None

    def ask_json(self, purpose, instructions, user_text, schema):
        self.sent = user_text.text
        return {"refunds": list(self.items)}


def item(**changes):
    base = {
        "company": "Amazon",
        "quote": "your Amazon refund of Rs. 1,499 for order [ORDER_1] will reach you in 3-5 business days.",
        "amount_text": "Rs. 1,499", "status": "coming", "deadline_text": "3-5 business days",
        "deadline_type": "working_days", "deadline_number": 5, "deadline_date": None, "waits_for": "",
    }
    return base | changes


def find(*items, message=MESSAGE):
    return find_promises(message, FRIDAY, FakeClient(*items))


def test_good_promise():
    [p] = find(item())
    assert (p.company, p.amount, p.due, p.to_check) == ("Amazon", Decimal("1499"), date(2027, 1, 1), [])
    assert "402-1234567-7654321" in p.quote  # put back on the laptop


def test_private_details_are_not_sent():
    client = FakeClient()
    find_promises(MESSAGE, FRIDAY, client)
    assert "Asha" not in client.sent and "7654321" not in client.sent


def test_invented_quote_is_dropped():
    assert find(item(quote="We will refund Rs. 9,999 tomorrow")) == []


def test_invented_amount_is_not_used():
    [p] = find(item(amount_text="Rs. 9,999"))
    assert p.amount is None and p.to_check


def test_wrong_number_of_days_is_flagged():
    [p] = find(item(deadline_number=9))
    assert p.to_check


def test_other_event_asks_the_user():
    message = "Amazon refund in 5 days once we receive the item"
    [p] = find(item(quote=message, deadline_text="5 days", deadline_type="days", waits_for="once we receive the item"),
               message=message)
    assert p.due is None and p.to_check


def test_invented_event_is_ignored():
    [p] = find(item(waits_for="after inspection"))
    assert p.due == date(2027, 1, 1)


def test_business_days_are_recognised_even_if_the_model_says_days():
    [p] = find(item(deadline_type="days"))
    assert p.due == date(2027, 1, 1)


def test_claimed_paid_is_checked_the_same_day():
    [p] = find(item(status="paid"))
    assert p.says_paid and p.due == FRIDAY and p.to_check


@pytest.mark.parametrize("kind,number,words,due", [
    ("days", 7, "7 din", date(2027, 1, 1)),
    ("hours", 48, "48 hours", date(2026, 12, 27)),
    ("hours", 30, "30 hours", date(2026, 12, 27)),
])
def test_days_and_hours(kind, number, words, due):
    message = f"Amazon refund in {words}"
    [p] = find(item(quote=message, deadline_text=words, deadline_type=kind, deadline_number=number), message=message)
    assert p.due == due


@pytest.mark.parametrize("words,kind,number,due", [
    ("by tomorrow", "days", 1, date(2026, 12, 26)),
    ("by tomorrow", "none", None, date(2026, 12, 26)),
    ("kal tak", "date", None, date(2026, 12, 26)),
    ("कल तक", "days", 1, date(2026, 12, 26)),
    ("kal subah 10 baje tak", "days", 1, date(2026, 12, 26)),
    ("by 5 pm tomorrow", "days", 1, date(2026, 12, 26)),
    ("aaj raat tak", "days", 0, FRIDAY),
    ("आज", "days", 0, FRIDAY),
    ("day after tomorrow", "days", 2, date(2026, 12, 27)),
    ("parso tak", "days", 2, date(2026, 12, 27)),
    ("परसों तक", "days", 2, date(2026, 12, 27)),
    ("aaj se 5 din", "days", 5, date(2026, 12, 30)),
])
def test_tomorrow_and_kal(words, kind, number, due):
    message = f"Amazon refund of Rs. 1,499 {words}"
    [p] = find(item(quote=message, deadline_text=words, deadline_type=kind, deadline_number=number), message=message)
    assert (p.due, p.to_check) == (due, [])


@pytest.mark.parametrize("words,number", [("aaj se teen din", 3), ("kal", 5)])
def test_unclear_near_days_ask_the_user(words, number):
    message = f"Amazon refund of Rs. 1,499 {words}"
    [p] = find(item(quote=message, deadline_text=words, deadline_type="days", deadline_number=number), message=message)
    assert "Is this date right?" in p.to_check[0]


def test_tomorrow_after_something_else_still_asks():
    message = "Amazon refund tomorrow once we receive the item"
    [p] = find(item(quote=message, deadline_text="tomorrow", deadline_type="days", deadline_number=1,
                    waits_for="once we receive the item"), message=message)
    assert p.due is None and p.to_check


@pytest.mark.parametrize("words,due", [
    ("by 2 January 2027", date(2027, 1, 2)), ("by 2 January", date(2027, 1, 2)), ("Jan 2nd", date(2027, 1, 2)),
    ("2 जनवरी तक", date(2027, 1, 2)), ("28-Dec-2026", date(2026, 12, 28)), ("by 5 pm on 28 Dec", date(2026, 12, 28)),
])
def test_code_reads_a_written_date_even_if_the_ai_gets_the_month_wrong(words, due):
    message = f"Amazon refund of Rs. 1,499 {words}"
    [p] = find(item(quote=message, deadline_text=words, deadline_type="date", deadline_number=None,
                    deadline_date="2027-02-02"), message=message)
    assert (p.due, p.to_check) == (due, [])


def test_date_deadline():
    message = "Amazon refund by 28 Dec"
    [p] = find(item(quote=message, deadline_text="28 Dec", deadline_type="date", deadline_number=None,
                    deadline_date="2026-12-28"), message=message)
    assert p.due == date(2026, 12, 28)


def test_working_days_skip_the_weekend():
    assert add_working_days(FRIDAY, 1) == date(2026, 12, 28)


@pytest.mark.parametrize("text,amount", [("₹1,00,000", "100000"), ("Rs. 499.50", "499.50"), ("INR 250/-", "250")])
def test_amounts(text, amount):
    assert read_amount(text) == Decimal(amount)


def test_case_is_saved(tmp_path):
    [p] = find(item())
    assert CaseStore(tmp_path / "t.db").add_refund(p, FRIDAY) == 1
