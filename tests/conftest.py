from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

FIXTURES = Path(__file__).parent / "fixtures"

DARAZ_URL = (
    "https://www.daraz.lk/products/"
    "12-pcs-plastic-cloth-hangers-dress-hangers-12pcs-quality-hanging-hangers-i412496560-s2182259626.html"
)
ALIEXPRESS_URL = "https://www.aliexpress.com/item/1005006123456789.html"


def read_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def load_json_fixture(name: str) -> Any:
    return json.loads(read_fixture(name))


class FakeResponse:
    def __init__(self, status_code: int = 200, text: str = "", json_data: Any = None, headers=None):
        self.status_code = status_code
        self.text = text
        self._json = json_data
        self.headers = headers or {}

    def json(self) -> Any:
        if self._json is None:
            raise ValueError("no json")
        return self._json


class FakeSession:
    """Stands in for requests.Session: records calls, returns queued responses or raises."""

    def __init__(self, *outcomes: Any) -> None:
        self.headers: dict[str, str] = {}
        self.calls: list[dict[str, Any]] = []
        self._outcomes = list(outcomes)

    def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append({"method": method, "url": url, **kwargs})
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


@pytest.fixture
def fake_session_factory():
    return FakeSession
