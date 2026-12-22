import pytest
import requests

from price_pulse.core.exceptions import BlockedError, FetchError, InvalidURLError, ProductNotFoundError
from price_pulse.core.http import HttpClient
from tests.conftest import FakeResponse, FakeSession


class FakeClock:
    def __init__(self):
        self.now = 100.0
        self.slept: list[float] = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


def make_client(session, clock=None, delay=5):
    clock = clock or FakeClock()
    return HttpClient(
        allowed_hosts=["www.example.com", "api.example.com"],
        user_agent="PricePulse/test",
        timeout_seconds=7,
        min_delay_seconds=delay,
        session=session,
        clock=clock,
        sleep=clock.sleep,
    )


def test_get_sets_user_agent_and_timeout():
    session = FakeSession(FakeResponse(200, text="hello"))
    assert make_client(session).get_text("https://www.example.com/a") == "hello"
    assert session.headers["User-Agent"] == "PricePulse/test"
    assert session.calls[0]["timeout"] == 7


def test_post_json_returns_parsed_body():
    session = FakeSession(FakeResponse(200, json_data={"ok": True}))
    assert make_client(session).post_json("https://api.example.com/sync", {"a": "b"}) == {"ok": True}
    assert session.calls[0]["data"] == {"a": "b"}


def test_post_json_non_json_body_is_fetch_error():
    with pytest.raises(FetchError):
        make_client(FakeSession(FakeResponse(200, text="<html>"))).post_json("https://api.example.com/sync", {})


def test_refuses_non_allowlisted_host_without_request():
    session = FakeSession()
    with pytest.raises(InvalidURLError):
        make_client(session).get_text("https://169.254.169.254/latest")
    assert session.calls == []


@pytest.mark.parametrize("status", [403, 429])
def test_blocked_statuses(status):
    session = FakeSession(FakeResponse(status, headers={"Retry-After": "120"}))
    with pytest.raises(BlockedError) as exc:
        make_client(session).get_text("https://www.example.com/a")
    assert exc.value.status_code == status
    assert exc.value.retry_after == 120.0


def test_404_is_product_not_found():
    with pytest.raises(ProductNotFoundError):
        make_client(FakeSession(FakeResponse(404))).get_text("https://www.example.com/a")


def test_500_is_fetch_error():
    with pytest.raises(FetchError):
        make_client(FakeSession(FakeResponse(503))).get_text("https://www.example.com/a")


@pytest.mark.parametrize("error", [requests.Timeout("slow"), requests.ConnectionError("down")])
def test_network_errors_become_fetch_error(error):
    with pytest.raises(FetchError):
        make_client(FakeSession(error)).get_text("https://www.example.com/a")


def test_waits_between_requests_to_same_host_only():
    clock = FakeClock()
    session = FakeSession(*(FakeResponse(200, text="x") for _ in range(3)))
    client = make_client(session, clock=clock, delay=5)
    client.get_text("https://www.example.com/a")
    clock.now += 2
    client.get_text("https://www.example.com/b")  # 2s later: must wait 3s more
    client.get_text("https://api.example.com/c")  # other host: no wait
    assert clock.slept == [3.0]
