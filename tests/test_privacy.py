"""All names, numbers and IDs here are invented."""
import pytest

from app.privacy import REMOVED, mask

HIDDEN = [
    ("Refund for order 402-1234567-7654321 is on its way", "402-1234567-7654321"),
    ("PNR 4512345678 cancelled", "4512345678"),
    ("Order ID: OD123456789012 returned", "OD123456789012"),
    ("Your booking no. NF7A2B99 is cancelled", "NF7A2B99"),
    ("UTR 412345678901 processed", "412345678901"),
    ("Credited to A/c XX4321", "XX4321"),
    ("Credited to account ending in 4321", "4321"),
    ("Refund to card ****9876", "9876"),
    ("Card 4111 1111 1111 1111 will be credited", "4111 1111 1111 1111"),
    ("Call 9876543210 for help", "9876543210"),
    ("Call +91 98765 43210 for help", "98765 43210"),
    ("Write to asha.rao@example.com", "asha.rao@example.com"),
    ("Refund to asha.rao@okbank", "asha.rao@okbank"),
    ("Dear Asha Rao, your refund is delayed", "Asha Rao"),
    ("Hi Asha, aapka refund 5 din mein aayega", "Asha"),
    ("Track: https://example.com/r?token=abc123", "token=abc123"),
    ("Bank account 123456789012 credited", "123456789012"),
]

SECRETS = [
    ("Your OTP is 482913. Do not share", "482913"),
    ("482913 is your OTP for payment", "482913"),
    ("482913 is the OTP", "482913"),
    ("OTP for refund: 4829", "4829"),
    ("UPI PIN 1234", "1234"),
    ("password: hunter22", "hunter22"),
    ("Aapka OTP 482913 hai", "482913"),
]

# Facts the promise finder needs must survive.
KEPT = [
    "Refund of Rs. 1,499 will reach you in 3-5 business days",
    "Rs 149900 refund by 28 Dec 2026",
    "Refund of INR 1499.00 initiated on 25-12-2026",
    "Dear Customer, aapka ₹250 refund 7 din mein aa jayega",
    "Your order has been cancelled and refund initiated",
]


@pytest.mark.parametrize("message,private", HIDDEN)
def test_hides_and_restores(message, private):
    masked = mask(message)
    assert private not in masked.text
    assert masked.restore(masked.text) == message


@pytest.mark.parametrize("message,secret", SECRETS)
def test_secrets_are_deleted_not_stored(message, secret):
    masked = mask(message)
    assert secret not in masked.text
    assert REMOVED in masked.text
    assert secret not in "".join(masked.originals.values())


@pytest.mark.parametrize("message", KEPT)
def test_keeps_amounts_and_dates(message):
    assert mask(message).text == message


def test_known_names_are_hidden_anywhere():
    masked = mask("Parcel returned by asha rao yesterday", known_names=("Asha", "Asha Rao"))
    assert "asha" not in masked.text.lower()


def test_same_value_gets_same_label():
    assert mask("Order AB123456. Again: order AB123456").text.count("[ORDER_1]") == 2


def test_fake_labels_in_a_message_are_not_restored():
    masked = mask("[ORDER_1] and order AB123456")
    assert masked.restore(masked.text) == "(ORDER_1) and order AB123456"


def test_originals_do_not_appear_when_printed():
    assert "9876543210" not in repr(mask("Call 9876543210"))
