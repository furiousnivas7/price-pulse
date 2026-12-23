"""Phase 10 security tests: SSRF via redirects, response size cap, ntfy redirects,
Markdown injection on the dashboard, and secrets kept out of logs and the database."""

import logging
from decimal import Decimal
from pathlib import Path

import pytest
import requests
from streamlit.testing.v1 import AppTest

import price_pulse.dashboard.streamlit_app as streamlit_module
from price_pulse.adapters import build_scraper_manager
from price_pulse.app import build_app
from price_pulse.config import load_settings
from price_pulse.core import http as http_module
from price_pulse.core.exceptions import FetchError, InvalidURLError
from price_pulse.core.http import HttpClient
from price_pulse.dashboard.streamlit_app import md
from price_pulse.notifications import AlertMessage, NotificationError, NtfyClient
from tests.conftest import ALIEXPRESS_URL, DARAZ_URL, FIXTURES, FakeResponse, FakeSession, QueueSession, ali_ok

HOST = "www.daraz.lk"
PAGE = "https://www.daraz.lk/products/x-i1-s2.html"


def client(*outcomes):
    session = FakeSession(*outcomes)
    return HttpClient(allowed_hosts=[HOST, "api-sg.aliexpress.com"], user_agent="t", timeout_seconds=5,
                      min_delay_seconds=0, session=session), session


def redirect(location, status=302):
    return FakeResponse(status, headers={"Location": location})


# ------------------------------------------------------------ redirects (SSRF)


def test_requests_never_let_requests_follow_redirects():
    c, s = client(FakeResponse(200, text="ok"))
    c.get_text(PAGE)
    assert s.calls[0]["allow_redirects"] is False and s.calls[0]["stream"] is True


@pytest.mark.parametrize(
    "location",
    [
        "http://169.254.169.254/latest/meta-data/",  # cloud metadata service
        "https://127.0.0.1/admin",
        "https://localhost:8080/v1/publish",
        "https://evil.example.com/",
        "https://www.daraz.lk.evil.example.com/",  # look-alike host
    ],
)
def test_redirect_to_an_unapproved_host_is_refused(location):
    c, s = client(redirect(location))
    with pytest.raises(InvalidURLError, match="non-allowlisted"):
        c.get_text(PAGE)
    assert len(s.calls) == 1  # the second hop is never requested


def test_redirect_downgrade_to_http_is_refused():
    c, s = client(redirect("http://www.daraz.lk/products/x-i1-s2.html"))
    with pytest.raises(InvalidURLError, match="non-https"):
        c.get_text(PAGE)
    assert len(s.calls) == 1


def test_redirect_inside_the_allowlist_is_followed_relative_or_absolute():
    first = redirect("/products/y-i3-s4.html", 301)
    c, s = client(first, redirect("https://www.daraz.lk/products/z-i5-s6.html", 308), FakeResponse(200, text="page"))
    assert c.get_text(PAGE) == "page"
    assert [call["url"] for call in s.calls] == [
        PAGE, "https://www.daraz.lk/products/y-i3-s4.html", "https://www.daraz.lk/products/z-i5-s6.html"]
    assert first.closed


def test_too_many_redirects_are_refused():
    hops = [redirect(f"/p{i}") for i in range(http_module.MAX_REDIRECTS + 1)]
    c, s = client(*hops)
    with pytest.raises(FetchError, match="too many redirects"):
        c.get_text(PAGE)
    assert len(s.calls) == http_module.MAX_REDIRECTS + 1


def test_redirect_without_location_is_an_error():
    c, _ = client(FakeResponse(302))
    with pytest.raises(FetchError, match="without a location"):
        c.get_text(PAGE)


def test_303_turns_a_post_into_a_get_without_the_form_data():
    c, s = client(redirect("https://api-sg.aliexpress.com/done", 303), FakeResponse(200, json_data={"ok": 1}))
    assert c.post_json("https://api-sg.aliexpress.com/sync", {"sign": "secret"}) == {"ok": 1}
    assert s.calls[1]["method"] == "GET" and "data" not in s.calls[1]


def test_307_keeps_the_post():
    c, s = client(redirect("https://api-sg.aliexpress.com/b", 307), FakeResponse(200, json_data={"ok": 1}))
    c.post_json("https://api-sg.aliexpress.com/a", {"k": "v"})
    assert s.calls[1]["method"] == "POST" and s.calls[1]["data"] == {"k": "v"}


# ------------------------------------------------------------ response size cap


def test_declared_oversized_response_is_refused_without_reading(monkeypatch):
    monkeypatch.setattr(http_module, "MAX_RESPONSE_BYTES", 1000)
    big = FakeResponse(200, headers={"Content-Length": "5000"}, body=b"x" * 5000)
    c, _ = client(big)
    with pytest.raises(FetchError, match="too large"):
        c.get_text(PAGE)
    assert big.closed


def test_streamed_oversized_response_is_cut_off(monkeypatch):
    monkeypatch.setattr(http_module, "MAX_RESPONSE_BYTES", 100 * 1024)
    endless = FakeResponse(200, body=b"x" * (300 * 1024))  # no Content-Length, like a chunked stream
    c, _ = client(endless)
    with pytest.raises(FetchError, match="larger than"):
        c.get_text(PAGE)
    assert endless.closed


def test_response_at_the_limit_is_accepted(monkeypatch):
    monkeypatch.setattr(http_module, "MAX_RESPONSE_BYTES", 1000)
    c, _ = client(FakeResponse(200, body=b"y" * 1000))
    assert len(c.get_text(PAGE)) == 1000


def test_error_bodies_are_never_read():
    blocked = FakeResponse(429, body=b"z" * 10)
    c, _ = client(blocked)
    with pytest.raises(Exception):
        c.get_text(PAGE)
    assert blocked.closed


def test_network_error_while_reading_the_body_is_a_fetch_error():
    class Broken(FakeResponse):
        def iter_content(self, chunk_size=1):
            yield b"partial"
            raise requests.ConnectionError("reset by peer")

    c, _ = client(Broken(200))
    with pytest.raises(FetchError, match="network error reading"):
        c.get_text(PAGE)


# ------------------------------------------------------------ ntfy


class NtfySession:
    def __init__(self, response):
        self.response, self.kwargs = response, None

    def post(self, url, **kwargs):
        self.kwargs = kwargs
        return self.response


def test_ntfy_redirect_is_a_permanent_error_not_followed():
    session = NtfySession(FakeResponse(302, headers={"Location": "http://169.254.169.254/"}))
    ntfy = NtfyClient(server="https://ntfy.example.com", topic="t", token="tk_secret", session=session)
    with pytest.raises(NotificationError, match="redirect") as info:
        ntfy.send(AlertMessage(title="t", body="b"))
    assert info.value.retryable is False
    assert session.kwargs["allow_redirects"] is False
    assert "tk_secret" not in str(info.value)


# ------------------------------------------------------------ Markdown injection on the dashboard


@pytest.mark.parametrize(
    ("raw", "escaped"),
    [
        ("![x](https://t.example/p.png) a_b $5", r"\!\[x\]\(https\://t\.example/p\.png\) a\_b \$5"),
        ("**bold** <script>", r"\*\*bold\*\* \<script\>"),
        ("plain text 123", "plain text 123"),
    ],
)
def test_md_escapes_markdown(raw, escaped):
    assert md(raw) == escaped


EVIL = "![pixel](https://evil.example/track.png) [click](javascript:alert(1)) :red[x] $x^2$"


def test_dashboard_shows_hostile_names_as_plain_text(tmp_path, monkeypatch):
    """A product name or group from a store page must never render as an image, link or formula."""
    db_path = tmp_path / "pp.db"
    for var in ("NTFY_TOPIC", "NTFY_TOKEN", "ALIEXPRESS_APP_KEY", "ALIEXPRESS_APP_SECRET"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    app = build_app(load_settings({}), database_path=db_path)
    try:
        page = (FIXTURES / "daraz_in_stock.html").read_text(encoding="utf-8")
        p = app.products.add_product(DARAZ_URL, Decimal("650"), saved_html=page).product
        app.products.rename(p.id, EVIL)
        app.products.set_compare_group(p.id, EVIL[:80])
    finally:
        app.close()

    for page_name in ("Overview", "My products", "Analytics", "Price history"):
        at = AppTest.from_file(str(Path(streamlit_module.__file__)), default_timeout=20)
        at.run()
        if page_name != "Overview":
            at.sidebar.radio(key="page").set_value(page_name).run()
        assert not at.exception, at.exception
        sources = [m.value for m in at.markdown] + [e.value for e in at.warning] + [e.value for e in at.success]
        for source in sources:
            assert "![pixel](" not in source and "](javascript:" not in source, (page_name, source)


# ------------------------------------------------------------ secrets


SECRETS = {
    "ALIEXPRESS_APP_KEY": "appkey-AAAA1111",
    "ALIEXPRESS_APP_SECRET": "appsecret-BBBB2222",
    "NTFY_TOKEN": "tk_CCCC3333",
    "NTFY_TOPIC": "topic-DDDD4444",
    "NTFY_SERVER": "https://ntfy.example.com",
}


def test_secrets_never_reach_logs_or_the_database(tmp_path, caplog):
    settings = load_settings(SECRETS)
    session = QueueSession()
    http = HttpClient(allowed_hosts=[*settings.allowed_hosts, "api-sg.aliexpress.com"], user_agent="t",
                      timeout_seconds=5, min_delay_seconds=0, session=session)

    class FailingNtfy:
        def post(self, url, **kwargs):
            raise requests.ConnectionError(f"failed posting to {url} with {kwargs.get('headers')}")

    ntfy = NtfyClient(server=settings.ntfy_server, topic=settings.ntfy_topic, token=settings.ntfy_token,
                      session=FailingNtfy())
    app = build_app(settings, database_path=tmp_path / "pp.db", manager=build_scraper_manager(settings, http),
                    ntfy=ntfy)
    caplog.set_level(logging.DEBUG)
    try:
        session.queue.append(ali_ok("12.99", 1005006123456789))
        p = app.products.add_product(ALIEXPRESS_URL, Decimal("12.00")).product
        app.monitor.record_added(p.id)
        session.queue += [ali_ok("11.00", 1005006123456789), requests.ConnectionError("down"), FakeResponse(500)]
        for _ in range(3):
            try:
                app.monitor.check(p.id)
            except Exception:
                pass
        rows = []
        for table in ("price_history", "notifications", "check_log", "products"):
            rows += [str(tuple(r)) for r in app.db.conn.execute(f"SELECT * FROM {table}")]  # noqa: S608
    finally:
        app.close()

    assert session.calls, "the fake API was never called"
    assert any(r.startswith("(") and "'failed'" in r for r in rows), "no failed alert/check was recorded"
    assert any("ConnectionError" in r or "network error" in r for r in rows), "no error text was stored"
    everything = caplog.text + "\n".join(rows)
    for name, value in SECRETS.items():
        if name == "NTFY_SERVER":
            continue
        assert value not in everything, f"{name} leaked"


def test_settings_repr_hides_secrets():
    settings = load_settings(SECRETS)
    text = repr(settings) + str(settings)
    for name in ("ALIEXPRESS_APP_SECRET", "NTFY_TOKEN"):
        assert SECRETS[name] not in text, name
