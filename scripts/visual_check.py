"""Visual check of the dashboard: demo data -> real Streamlit server -> headless Chrome screenshots.

    python scripts/visual_check.py              # writes build/visual-check/
    python scripts/visual_check.py --out DIR

What it does, with no network access to any store or ntfy server:
1. Builds a throwaway database with demo products. Prices go through the real
   Daraz parser (the saved test page with its price changed) and the real
   monitor, alert rules and scheduler bookkeeping. Alerts go to a stub sender.
2. Starts the dashboard on 127.0.0.1 and waits for it to be healthy.
3. Screenshots every page with headless Chrome, driven over the DevTools\n   protocol so it waits until each page has finished rendering.
4. Runs pytest, then writes report.html with the screenshots and the results.
Uses only what is already installed: Chrome, and `websockets` (a Streamlit dependency).
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import html
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from price_pulse.app import build_app  # noqa: E402
from price_pulse.cli import dashboard_command  # noqa: E402
from price_pulse.config import load_settings  # noqa: E402
from price_pulse.core.schedule import CheckStatus  # noqa: E402
from price_pulse.dashboard.streamlit_app import PAGES  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "daraz_in_stock.html"
DARAZ_URL = (
    "https://www.daraz.lk/products/"
    "12-pcs-plastic-cloth-hangers-dress-hangers-12pcs-quality-hanging-hangers-i412496560-s2182259626.html"
)
CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    shutil.which("google-chrome") or "",
    shutil.which("chromium") or "",
]
DEMO_ENV = {"NTFY_SERVER": "http://localhost:8080", "NTFY_TOPIC": "pp-demo-visual-check"}


class StubSender:
    """Stands in for the ntfy client: records alerts instead of sending them."""

    def __init__(self) -> None:
        self.sent: list[dict[str, str]] = []

    def send(self, message) -> str:  # type: ignore[no-untyped-def]
        self.sent.append({"title": message.title, "body": message.body})
        return f"demo-{len(self.sent)}"


def page_with_price(page: str, price: str, item_id: str = "412496560") -> str:
    out = page.replace('"pdt_price": "Rs. 700"', f'"pdt_price": "Rs. {price}"')
    return out.replace("412496560", item_id)


def seed(db_path: Path) -> dict[str, object]:
    """Demo data through the real code paths. Timestamps are moved back afterwards to spread the chart."""
    page = FIXTURE.read_text(encoding="utf-8")
    sender = StubSender()
    app = build_app(load_settings(DEMO_ENV), database_path=db_path, ntfy=sender)  # type: ignore[arg-type]
    try:
        hangers = app.products.add_product(
            DARAZ_URL, Decimal("650"), check_interval_hours=6, name="Cloth hangers (12 pcs)", saved_html=page
        ).product
        app.monitor.record_added(hangers.id)
        for price in ["690", "705", "675", "660", "640", "610"]:  # crosses the 650 target at 640 -> one alert
            app.monitor.check(hangers.id, saved_html=page_with_price(page, price))

        url2 = DARAZ_URL.replace("i412496560", "i412496561")
        rack = app.products.add_product(
            url2, Decimal("500"), check_interval_hours=12, name="Shoe rack (demo)",
            saved_html=page_with_price(page, "1250", "412496561"),
        ).product
        app.monitor.record_added(rack.id)
        for price in ["1190", "1220"]:
            app.monitor.check(rack.id, saved_html=page_with_price(page, price, "412496561"))

        # The same item from another seller, to show the cross-listing comparison on 'Analytics'.
        url4 = DARAZ_URL.replace("i412496560", "i412496563")
        other = app.products.add_product(
            url4, Decimal("650"), name="Cloth hangers (12 pcs), other seller",
            saved_html=page_with_price(page, "625", "412496563"),
        ).product
        app.monitor.record_added(other.id)
        app.products.set_compare_group(hangers.id, "Cloth hangers 12 pcs")
        app.products.set_compare_group(other.id, "cloth hangers 12 pcs")

        url3 = DARAZ_URL.replace("i412496560", "i412496562")
        paused = app.products.add_product(
            url3, Decimal("300"), name="Laundry basket (paused demo)",
            saved_html=page_with_price(page, "450", "412496562"),
        ).product
        app.monitor.record_added(paused.id)
        app.products.pause(paused.id)

        # A failed check, as the scheduler would log it (no price stored).
        now = datetime.now(UTC)
        app.schedule.record(
            rack.id, now, CheckStatus.FAILED, now + timedelta(minutes=30),
            error_type="ParseError", error="price not found on the saved page",
        )
        # One undelivered alert, to show the retry state.
        failed = app.notifications.add(rack.id, "PRICE PULSE ALERT! (demo: delivery failed)\nntfy was offline", now)
        app.notifications.mark_failed(failed.id, "connection refused (demo)")

        # Spread the observations over the past days so the chart has a time axis.
        with app.db.transaction() as conn:
            for pid in (hangers.id, rack.id, paused.id):  # 'other' keeps today's time: a fresh offer
                ids = [r[0] for r in conn.execute("SELECT id FROM price_history WHERE product_id = ? ORDER BY id", (pid,))]
                for i, rid in enumerate(ids):
                    when = now - timedelta(days=len(ids) - 1 - i, hours=2)
                    conn.execute("UPDATE price_history SET checked_at = ? WHERE id = ?", (when.isoformat(timespec="microseconds"), rid))
        return {"products": 4, "alerts_sent": len(sender.sent), "alerts": sender.sent}
    finally:
        app.close()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_healthy(port: int, timeout: float = 60) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=2) as r:
                if r.read().strip() == b"ok":
                    return
        except OSError:
            pass
        time.sleep(0.5)
    raise RuntimeError("the dashboard did not become healthy")


def find_chrome() -> str:
    for path in CHROME_CANDIDATES:
        if path and Path(path).exists():
            return path
    raise RuntimeError("no Chrome/Chromium/Brave found for headless screenshots")


READY_JS = """(() => {
  const main = document.querySelector('[data-testid="stMain"]');
  if (!main || !main.querySelector('h2')) return false;            // every page has a header
  const status = document.querySelector('[data-testid="stStatusWidget"]');
  if (status && /running/i.test(status.innerText)) return false;  // script still running
  return true;
})()"""
HEIGHT_JS = """Math.max(document.body.scrollHeight,
  ...[...document.querySelectorAll('[data-testid="stMain"], [data-testid="stMainBlockContainer"]')].map(e => e.scrollHeight))"""


class Browser:
    """Minimal Chrome DevTools Protocol client (websockets comes with Streamlit)."""

    def __init__(self, chrome: str, profile: Path) -> None:
        from websockets.sync.client import connect

        port = free_port()
        self.proc = subprocess.Popen(
            [chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
             "--no-default-browser-check", f"--user-data-dir={profile}", f"--remote-debugging-port={port}",
             "--window-size=1440,1000", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + 30
        while True:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as r:
                    pages = [t for t in json.load(r) if t.get("type") == "page"]
                if pages:
                    break
            except OSError:
                pass
            if time.monotonic() > deadline:
                raise RuntimeError("Chrome did not start")
            time.sleep(0.3)
        self._stack = contextlib.ExitStack()
        self.ws = self._stack.enter_context(connect(pages[0]["webSocketDebuggerUrl"], max_size=None, open_timeout=10))
        self._id = 0

    def call(self, method: str, **params):  # type: ignore[no-untyped-def]
        self._id += 1
        self.ws.send(json.dumps({"id": self._id, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv(timeout=60))
            if msg.get("id") == self._id:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    def evaluate(self, expression: str):  # type: ignore[no-untyped-def]
        return self.call("Runtime.evaluate", expression=expression, returnByValue=True)["result"].get("value")

    def screenshot(self, url: str, out: Path, width: int = 1440) -> None:
        self.call("Emulation.setDeviceMetricsOverride", width=width, height=1000, deviceScaleFactor=1, mobile=False)
        self.call("Page.navigate", url=url)
        deadline = time.monotonic() + 60
        while not self.evaluate(READY_JS):
            if time.monotonic() > deadline:
                raise RuntimeError(f"{url} did not finish rendering")
            time.sleep(0.3)
        time.sleep(2.0)  # charts and tables draw after the script finishes
        height = int(self.evaluate(HEIGHT_JS) or 1000) + 60
        self.call("Emulation.setDeviceMetricsOverride", width=width, height=min(max(height, 900), 6000),
                  deviceScaleFactor=1, mobile=False)
        time.sleep(0.8)
        data = self.call("Page.captureScreenshot", format="png")["data"]
        out.write_bytes(base64.b64decode(data))

    def close(self) -> None:
        try:
            self._stack.close()
        finally:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def run_pytest() -> tuple[bool, str]:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"], cwd=ROOT, capture_output=True, text=True, timeout=600
    )
    lines = [line for line in proc.stdout.strip().splitlines() if line.strip()]
    return proc.returncode == 0, lines[-1] if lines else "no output"


def write_report(out: Path, shots: list[tuple[str, str]], seeded: dict[str, object], tests: tuple[bool, str]) -> Path:
    ok, summary = tests
    cards = "\n".join(
        f'<section><h2>{html.escape(name)}</h2><img src="{html.escape(file)}" alt="{html.escape(name)} page"></section>'
        for name, file in shots
    )
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    report = out / "report.html"
    report.write_text(
        f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Price Pulse visual check</title>
<style>body{{font-family:system-ui,sans-serif;max-width:1500px;margin:2rem auto;padding:0 1rem}}
img{{width:100%;border:1px solid #ccc;border-radius:6px}}section{{margin:2rem 0}}
.ok{{color:#11703a}}.bad{{color:#b00020}}</style></head><body>
<h1>Price Pulse: dashboard visual check</h1>
<p>{stamp}. Demo database: {seeded["products"]} products, {seeded["alerts_sent"]} alert(s) through the real alert rules.</p>
<p class="{"ok" if ok else "bad"}">pytest: {html.escape(summary)}</p>
{cards}</body></html>""",
        encoding="utf-8",
    )
    (out / "summary.json").write_text(
        json.dumps({"tests_ok": ok, "tests": summary, "pages": [n for n, _ in shots], **seeded}, indent=2)
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "build" / "visual-check")
    parser.add_argument("--skip-tests", action="store_true")
    args = parser.parse_args()
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    chrome = find_chrome()

    with tempfile.TemporaryDirectory(prefix="pp-visual-") as tmp:
        tmpdir = Path(tmp)
        db_path = tmpdir / "demo.db"
        seeded = seed(db_path)
        print(f"seeded demo database: {seeded['products']} products, {seeded['alerts_sent']} alert(s)")

        port = free_port()
        argv, env = dashboard_command(str(db_path), port)
        env.update(DEMO_ENV)
        env.pop("NTFY_TOKEN", None)
        server = subprocess.Popen([*argv, "--server.headless", "true", "--theme.base", "light"], env=env, cwd=ROOT,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        shots: list[tuple[str, str]] = []
        try:
            wait_healthy(port)
            browser = Browser(chrome, tmpdir / "chrome-profile")
            try:
                for i, name in enumerate(PAGES, 1):
                    file = f"{i:02d}-{name.lower().replace(' ', '-')}.png"
                    url = f"http://127.0.0.1:{port}/?page={urllib.parse.quote(name)}"
                    browser.screenshot(url, out / file)
                    shots.append((name, file))
                    print(f"screenshot: {file}")
            finally:
                browser.close()
        finally:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()

    tests = (True, "skipped") if args.skip_tests else run_pytest()
    print(f"pytest: {tests[1]}")
    report = write_report(out, shots, seeded, tests)
    print(f"report: {report}")
    return 0 if tests[0] else 1


if __name__ == "__main__":
    raise SystemExit(main())
