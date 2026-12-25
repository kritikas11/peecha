from types import SimpleNamespace as NS

import pytest

from app.privacy import mask
from app.sarvam_client import CreditLimitReached, Ledger, SarvamClient, SarvamProblem, chat_cost

SCHEMA = {"type": "object"}


class FakeSarvam:
    """Stands in for the real SDK, so tests cost nothing."""

    def __init__(self, content='{"ok": true}', error=None, finish="stop"):
        self.content, self.error, self.finish, self.requests = content, error, finish, []
        self.chat = self

    def completions_v2(self, **request):
        self.requests.append(request)
        if self.error:
            raise self.error
        message = NS(content=self.content)
        return NS(choices=[NS(message=message, finish_reason=self.finish)],
                  usage=NS(prompt_tokens=1000, completion_tokens=100))


def make(tmp_path, sdk, **limits):
    return SarvamClient(Ledger(tmp_path / "t.db", **limits), sdk)


def http_error(code):
    error = Exception("x")
    error.status_code = code
    return error


def test_unmasked_text_is_refused(tmp_path):
    sdk = FakeSarvam()
    with pytest.raises(TypeError):
        make(tmp_path, sdk).ask_json("t", "i", "Call 9876543210", SCHEMA)
    assert not sdk.requests


@pytest.mark.parametrize("limits,word", [({"total": 0.01}, "total"), ({"daily": 0.01}, "daily")])
def test_stops_before_calling_when_a_limit_would_be_passed(tmp_path, limits, word):
    sdk = FakeSarvam()
    with pytest.raises(CreditLimitReached, match=word):
        make(tmp_path, sdk, **limits).ask_json("t", "i", mask("hi"), SCHEMA)
    assert not sdk.requests


def test_real_cost_replaces_the_reservation(tmp_path):
    client = make(tmp_path, FakeSarvam())
    client.ask_json("t", "i", mask("hi"), SCHEMA)
    assert client.ledger.spent()[0] == pytest.approx(chat_cost(1000, 100))


def test_same_question_is_not_paid_for_twice(tmp_path):
    sdk = FakeSarvam()
    client = make(tmp_path, sdk)
    assert client.ask_json("t", "i", mask("hi"), SCHEMA) == client.ask_json("t", "i", mask("hi"), SCHEMA)
    assert len(sdk.requests) == 1


def test_refused_call_costs_nothing(tmp_path):
    client = make(tmp_path, FakeSarvam(error=http_error(402)))
    with pytest.raises(SarvamProblem, match="no credits"):
        client.ask_json("t", "i", mask("hi"), SCHEMA)
    assert client.ledger.spent()[0] == 0


def test_timeout_keeps_the_worst_case_counted(tmp_path):
    client = make(tmp_path, FakeSarvam(error=TimeoutError()))
    with pytest.raises(SarvamProblem):
        client.ask_json("t", "i", mask("hi"), SCHEMA)
    assert client.ledger.spent()[0] >= chat_cost(0, 4000)


def test_cut_off_answer_is_an_error_and_not_saved(tmp_path):
    sdk = FakeSarvam(finish="length")
    client = make(tmp_path, sdk)
    for _ in range(2):
        with pytest.raises(SarvamProblem):
            client.ask_json("t", "i", mask("hi"), SCHEMA)
    assert len(sdk.requests) == 2
