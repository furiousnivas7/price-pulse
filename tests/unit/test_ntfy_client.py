import pytest
import requests

from price_pulse.notifications.ntfy import AlertMessage, NotificationError, NtfyClient
from tests.conftest import FakeResponse


class FakeNtfySession:
    def __init__(self, *outcomes):
        self.calls = []
        self._outcomes = list(outcomes)

    def post(self, url, **kwargs):
        self.calls.append({"url": url, **kwargs})
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


MSG = AlertMessage(title="Target price reached: ලැප්ටොප්", body="PRICE PULSE ALERT!", tags=("moneybag",), priority=4,
                   click="https://www.daraz.lk/products/x-i1.html")


def client(session, token=""):
    return NtfyClient(server="https://ntfy.example.com/", topic="pp-secret-topic", token=token, session=session)


def test_publishes_json_to_server_root():
    session = FakeNtfySession(FakeResponse(200, json_data={"id": "abc123"}))
    assert client(session).send(MSG) == "abc123"
    call = session.calls[0]
    assert call["url"] == "https://ntfy.example.com/"
    assert call["json"] == {
        "topic": "pp-secret-topic",
        "title": "Target price reached: ලැප්ටොප්",  # non-ASCII is fine in a JSON body
        "message": "PRICE PULSE ALERT!",
        "priority": 4,
        "tags": ["moneybag"],
        "click": "https://www.daraz.lk/products/x-i1.html",
    }
    assert call["timeout"] == 10
    assert "Authorization" not in call["headers"]


def test_token_sent_as_bearer():
    session = FakeNtfySession(FakeResponse(200, json_data={}))
    client(session, token="tk_abc").send(MSG)
    assert session.calls[0]["headers"]["Authorization"] == "Bearer tk_abc"


def test_optional_fields_omitted():
    session = FakeNtfySession(FakeResponse(200, text="ok"))
    assert client(session).send(AlertMessage(title="t", body="b")) is None
    assert "tags" not in session.calls[0]["json"] and "click" not in session.calls[0]["json"]


@pytest.mark.parametrize(
    "status, retryable",
    [(401, False), (403, False), (400, False), (413, False), (429, True), (500, True), (503, True)],
)
def test_http_errors(status, retryable):
    with pytest.raises(NotificationError) as exc:
        client(FakeNtfySession(FakeResponse(status))).send(MSG)
    assert exc.value.retryable is retryable
    assert "pp-secret-topic" not in str(exc.value)


@pytest.mark.parametrize("error", [requests.Timeout(), requests.ConnectionError("refused")])
def test_network_errors_are_retryable(error):
    with pytest.raises(NotificationError) as exc:
        client(FakeNtfySession(error)).send(MSG)
    assert exc.value.retryable is True


def test_secrets_not_in_repr():
    text = repr(client(FakeNtfySession(), token="tk_abc"))
    assert "pp-secret-topic" not in text and "tk_abc" not in text


@pytest.mark.parametrize("kwargs", [{"priority": 0}, {"priority": 6}, {"body": "  "}])
def test_message_validation(kwargs):
    base = {"title": "t", "body": "b"}
    base.update(kwargs)
    with pytest.raises(ValueError):
        AlertMessage(**base)
