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
    """Stands in for requests.Response, including the streamed body the HttpClient reads."""

    def __init__(self, status_code: int = 200, text: str = "", json_data: Any = None, headers=None, body: bytes | None = None):
        self.status_code = status_code
        self.text = text
        self._json = json_data
        self.headers = headers or {}
        self.encoding = "utf-8"
        self.closed = False
        if body is None:
            body = json.dumps(json_data).encode() if json_data is not None else text.encode("utf-8")
        self.content = body

    def json(self) -> Any:
        if self._json is None:
            raise ValueError("no json")
        return self._json

    def iter_content(self, chunk_size: int = 1):
        for i in range(0, len(self.content), chunk_size):
            yield self.content[i : i + chunk_size]

    def close(self) -> None:
        self.closed = True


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


class QueueSession:
    """Fake requests.Session whose responses can be queued at any time."""

    def __init__(self) -> None:
        self.headers: dict[str, str] = {}
        self.calls: list[str] = []
        self.queue: list[object] = []

    def request(self, method, url, **kwargs):
        self.calls.append(url)
        outcome = self.queue.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def ali_ok(price: str = "12.99", product_id: int = 1005006123456789) -> FakeResponse:
    data = load_json_fixture("aliexpress_productdetail_ok.json")
    product = data["aliexpress_affiliate_productdetail_get_response"]["resp_result"]["result"]["products"]["product"][0]
    product["target_sale_price"] = price
    product["product_id"] = product_id
    product["product_detail_url"] = f"https://www.aliexpress.com/item/{product_id}.html"
    return FakeResponse(200, json_data=data)
