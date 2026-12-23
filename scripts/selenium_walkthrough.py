"""Watch Price Pulse being used: Selenium drives a visible Chrome window through the dashboard.

    python scripts/selenium_walkthrough.py               # visible browser, you watch every step
    python scripts/selenium_walkthrough.py --slow 2      # slower (seconds between steps)
    python scripts/selenium_walkthrough.py --headless    # no window (CI-style), same checks

It uses a fresh throwaway database and a random ntfy topic, so your real data and
topic are never touched. Prices come from the saved Daraz test page (with its price
changed), so no store is contacted. If the local ntfy server (deploy/ntfy) is running,
the alert is really delivered and shown in the ntfy web app; otherwise that step is skipped.

Every step is also a check. The script ends with a pass/fail summary, screenshots in
build/walkthrough/, and exit code 0 only if every check passed.
"""

from __future__ import annotations

import argparse
import platform
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support.ui import WebDriverWait

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from price_pulse.app import build_app  # noqa: E402
from price_pulse.cli import dashboard_command  # noqa: E402
from price_pulse.config import load_settings  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "daraz_in_stock.html"
DARAZ_URL = (
    "https://www.daraz.lk/products/"
    "12-pcs-plastic-cloth-hangers-dress-hangers-12pcs-quality-hanging-hangers-i412496560-s2182259626.html"
)
NTFY = "http://localhost:8080"
SELECT_ALL = Keys.COMMAND if platform.system() == "Darwin" else Keys.CONTROL

CAPTION_JS = """
let c = document.getElementById('pp-caption');
if (!c) {
  c = document.createElement('div'); c.id = 'pp-caption';
  c.style.cssText = 'position:fixed;top:12px;left:50%;transform:translateX(-50%);z-index:2147483647;' +
    'background:#111;color:#b8f5d0;font:600 18px/1.35 system-ui,sans-serif;padding:12px 20px;border-radius:10px;' +
    'box-shadow:0 6px 24px #0006;max-width:90vw;text-align:center;pointer-events:none';
  document.body.appendChild(c);
}
c.textContent = arguments[0];
"""
HIGHLIGHT_JS = """
const e = arguments[0]; e.scrollIntoView({block: 'center'});
const old = e.style.outline; e.style.outline = '4px solid #ff2d55'; e.style.outlineOffset = '3px';
setTimeout(() => { e.style.outline = old; }, 1400);
"""


@dataclass
class Result:
    checks: list[tuple[str, bool, str]] = field(default_factory=list)

    def add(self, name: str, ok: bool, detail: str = "") -> None:
        self.checks.append((name, ok, detail))
        print(f"  {'PASS' if ok else 'FAIL'}  {name}{f'  ({detail})' if detail else ''}")

    @property
    def ok(self) -> bool:
        return all(ok for _, ok, _ in self.checks)


class Walk:
    """Small helpers that know Streamlit's page structure."""

    def __init__(self, driver: webdriver.Chrome, base: str, slow: float, shots: Path, visible: bool) -> None:
        self.d = driver
        self.base = base
        self.slow = slow
        self.shots = shots
        self.visible = visible
        self.step = 0
        self.result = Result()

    # ---- display
    def say(self, text: str) -> None:
        self.step += 1
        line = f"Step {self.step}: {text}"
        print(line)
        self.d.execute_script(CAPTION_JS, line)
        self.pause()

    def pause(self, factor: float = 1.0) -> None:
        time.sleep(self.slow * factor)

    def shot(self, name: str) -> None:
        self.d.save_screenshot(str(self.shots / f"{self.step:02d}-{name}.png"))

    def highlight(self, el: WebElement) -> None:
        self.d.execute_script(HIGHLIGHT_JS, el)
        self.pause(0.6)

    # ---- waiting
    def wait_idle(self, timeout: float = 30) -> None:
        """Wait until Streamlit has finished running the script and drawing."""
        def idle(d: webdriver.Chrome) -> bool:
            return bool(d.execute_script(
                "const m = document.querySelector('[data-testid=\"stMain\"]');"
                "const s = document.querySelector('[data-testid=\"stStatusWidget\"]');"
                "return !!(m && m.querySelector('h2')) && !(s && /running/i.test(s.innerText));"
            ))
        WebDriverWait(self.d, timeout).until(idle)
        time.sleep(0.4)

    def find(self, xpath: str, timeout: float = 15) -> WebElement:
        return WebDriverWait(self.d, timeout).until(lambda d: d.find_element(By.XPATH, xpath))

    # ---- actions
    def open(self, url: str) -> None:
        self.d.get(url)
        self.wait_idle(60)

    def go(self, page: str) -> None:
        label = self.find(f"//*[@data-testid='stSidebar']//label[.//p[normalize-space()='{page}']]")
        self.highlight(label)
        label.click()
        self.wait_idle()
        self.d.execute_script("document.getElementById('pp-caption')?.remove()")

    def type(self, label: str, text: str) -> None:
        el = self.find(f"//input[@aria-label='{label}']")
        self.highlight(el)
        el.click()
        el.send_keys(SELECT_ALL, "a")
        el.send_keys(Keys.BACKSPACE)
        if self.visible:
            for ch in text:  # human-speed typing so it can be followed
                el.send_keys(ch)
                time.sleep(0.03)
        else:
            el.send_keys(text)

    def click(self, text: str) -> None:
        button = self.find(f"//button[.//p[normalize-space()='{text}']]")
        WebDriverWait(self.d, 15).until(lambda d: button.is_enabled())
        self.highlight(button)
        button.click()
        self.wait_idle()

    def tick(self, text: str) -> None:
        label = self.find(f"//label[.//p[contains(normalize-space(), '{text}')]]")
        self.highlight(label)
        label.click()
        self.wait_idle()

    def upload(self, path: Path) -> None:
        drop = self.find("//*[@data-testid='stFileUploaderDropzone']")
        self.highlight(drop)
        self.d.find_element(By.CSS_SELECTOR, "input[type=file]").send_keys(str(path))
        self.find("//*[@data-testid='stFileChip' or @data-testid='stFileUploaderFile']", timeout=20)
        self.wait_idle()

    # ---- checks
    def expect_message(self, name: str, text: str, timeout: float = 20) -> None:
        try:
            alert = WebDriverWait(self.d, timeout).until(lambda d: next(
                (a for a in d.find_elements(By.CSS_SELECTOR, "[data-testid='stAlert']") if text in a.text), None
            ))
            self.d.execute_script("arguments[0].scrollIntoView({block: 'center'})", alert)  # show it to the viewer
            self.result.add(name, True)
        except TimeoutException:
            seen = [a.text for a in self.d.find_elements(By.CSS_SELECTOR, "[data-testid='stAlert']")]
            self.result.add(name, False, f"wanted '{text}', saw {seen}")
        self.pause()

    def expect_metric(self, name: str, label: str, value: str) -> None:
        metrics = self.d.find_elements(By.CSS_SELECTOR, "[data-testid='stMetric']")
        found = {m.find_element(By.CSS_SELECTOR, "[data-testid='stMetricLabel']").text.strip():
                 m.find_element(By.CSS_SELECTOR, "[data-testid='stMetricValue']").text.strip() for m in metrics}
        self.result.add(name, found.get(label) == value, f"{label} = {found.get(label)!r}")


def saved_page(price: str, folder: Path) -> Path:
    page = FIXTURE.read_text(encoding="utf-8").replace('"pdt_price": "Rs. 700"', f'"pdt_price": "Rs. {price}"')
    path = folder / f"daraz-saved-page-rs-{price}.html"
    path.write_text(page, encoding="utf-8")
    return path


def ntfy_running() -> bool:
    try:
        with urllib.request.urlopen(f"{NTFY}/v1/health", timeout=2) as r:
            return b"healthy" in r.read()
    except OSError:
        return False


def start_dashboard(db: Path, env_extra: dict[str, str]) -> tuple[subprocess.Popen, str]:
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    argv, env = dashboard_command(str(db), port)
    env.update(env_extra)
    env.pop("NTFY_TOKEN", None)
    proc = subprocess.Popen([*argv, "--server.headless", "true", "--theme.base", "light"], env=env, cwd=ROOT,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=2) as r:
                if r.read().strip() == b"ok":
                    return proc, f"http://127.0.0.1:{port}"
        except OSError:
            time.sleep(0.5)
    proc.terminate()
    raise RuntimeError("the dashboard did not start")


def walkthrough(w: Walk, files: Path, topic: str | None, db: Path) -> None:
    w.open(w.base)
    w.say("The dashboard opens on an empty database")
    w.expect_metric("starts with no products", "Tracked products", "0")
    w.shot("empty-overview")

    w.say("Add a product: first with a wrong target price, to see validation")
    w.go("Add product")
    w.type("Product URL", DARAZ_URL)
    w.type("Target price", "abc")
    w.upload(saved_page("700", files))
    w.click("Add product")
    w.expect_message("a non-numeric target is refused", "target price")
    w.shot("validation-error")

    w.say("Fix the target (Rs. 650) and add it again, with the saved Daraz page (Rs. 700)")
    w.type("Target price", "650")
    w.type("Name (optional)", "Cloth hangers (12 pcs)")
    w.click("Add product")
    w.expect_message("the product is added", "Tracking product 1")
    w.shot("product-added")

    w.say("My products: the new product, Rs. 50 above its target")
    w.go("My products")
    w.shot("my-products")

    w.say("Try an invalid change (target -5): nothing should be saved")
    w.type("Target price", "-5")
    w.click("Save changes")
    w.expect_message("a negative target is refused", "Error")

    w.say("Now a valid change: target Rs. 660")
    w.type("Target price", "660")
    w.click("Save changes")
    w.expect_message("the new target is saved", "Saved.")

    w.say("The price drops: record today's saved page at Rs. 640 (below the target)")
    w.upload(saved_page("640", files))
    w.click("Record price from saved page")
    w.expect_message("the new price is recorded", "Price recorded.")
    w.shot("price-recorded")

    w.say("Price history: Rs. 700 then Rs. 640, under the dashed target line")
    w.go("Price history")
    w.expect_metric("lowest price is the new one", "Lowest", "Rs. 640.00")
    w.d.execute_script("window.scrollTo(0, 400)")
    w.pause(1.5)
    w.shot("price-history")

    w.say("Alerts: the target was reached, so one alert was created")
    w.go("Alerts")
    w.pause(1.5)
    w.shot("alerts")

    if topic:
        w.say("The phone notification: open the ntfy web app on this topic")
        main = w.d.current_window_handle
        w.d.switch_to.new_window("tab")
        w.d.get(f"{NTFY}/{topic}")
        try:
            card = WebDriverWait(w.d, 30).until(lambda d: next(
                (e for e in d.find_elements(By.XPATH, "//*[contains(text(), 'Target price reached')]") if e.is_displayed()),
                None,
            ))
            w.result.add("the alert arrived in ntfy", True)
            time.sleep(1.0)  # let the web app finish drawing
            w.highlight(card)
        except TimeoutException:
            w.result.add("the alert arrived in ntfy", False, "not shown within 30 s")
        w.d.execute_script(CAPTION_JS, f"Step {w.step}: the alert as ntfy delivered it (your phone shows the same)")
        w.pause(3)
        w.shot("ntfy")
        w.d.close()
        w.d.switch_to.window(main)

    w.say("Pause tracking, then resume it")
    w.go("My products")
    w.click("Pause tracking")
    w.expect_message("the product is paused", "Paused.")
    w.click("Resume tracking")
    w.expect_message("the product is resumed", "Resumed.")

    check_database(db, w.result, topic)  # before removal: removing deletes the history too

    w.say("Settings: secrets are shown only as 'set' or 'not set'")
    w.go("Settings")
    body = w.d.find_element(By.TAG_NAME, "body").text
    w.result.add("the ntfy topic is not shown", topic is None or topic not in body)
    w.pause(1.5)
    w.shot("settings")

    w.say("Remove the product: the button stays disabled until you confirm")
    w.go("My products")
    remove = w.find("//button[.//p[normalize-space()='Remove product']]")
    w.result.add("remove needs confirmation", not remove.is_enabled())
    w.tick("Yes, delete this product")
    w.click("Remove product")
    w.expect_message("the product is removed", "Removed.")

    w.say("Back to the overview: no products left")
    w.go("Overview")
    w.expect_metric("the overview is empty again", "Tracked products", "0")
    w.shot("end")
    check_removed(db, w.result)


def check_removed(db: Path, result: Result) -> None:
    app = build_app(load_settings({}), database_path=db)
    try:
        counts = [app.db.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("products", "price_history", "notifications", "check_log")]
        result.add("database: removing deleted the product, its prices, alerts and check log", counts == [0, 0, 0, 0],
                   f"rows left: {counts}")
    finally:
        app.close()


def check_database(db: Path, result: Result, topic: str | None) -> None:
    """Confirm what the browser showed, straight from the database (WAL lets us read while the dashboard runs)."""
    app = build_app(load_settings({}), database_path=db)
    try:
        alerts = app.notifications.list_recent(limit=10)
        result.add("database: exactly one alert was created", len(alerts) == 1, f"{len(alerts)} alert(s)")
        if topic and alerts:
            result.add("database: the alert is marked sent", alerts[0].status.value == "sent", alerts[0].status.value)
        stats = app.schedule.stats()
        result.add("database: the checks were logged", stats.ok >= 2, f"{stats.ok} ok, {stats.failed} failed")
    finally:
        app.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Watch Selenium use the Price Pulse dashboard.")
    parser.add_argument("--headless", action="store_true", help="no browser window")
    parser.add_argument("--slow", type=float, default=1.2, help="seconds between steps (visible mode)")
    parser.add_argument("--hold", type=float, default=8, help="seconds to keep the window open at the end")
    args = parser.parse_args()
    visible = not args.headless
    slow = args.slow if visible else 0.1

    shots = ROOT / "build" / "walkthrough"
    shots.mkdir(parents=True, exist_ok=True)
    for old in shots.glob("*.png"):
        old.unlink()

    topic = f"pp-walkthrough-{secrets.token_hex(6)}" if ntfy_running() else None
    print(f"ntfy: {'alerts go to ' + NTFY + '/' + topic if topic else 'not running, alert delivery step skipped'}")

    with tempfile.TemporaryDirectory(prefix="pp-walk-") as tmp:
        files = Path(tmp)
        db = files / "walkthrough.db"
        env = {"NTFY_SERVER": NTFY, "NTFY_TOPIC": topic or ""}
        server, base = start_dashboard(db, env)

        options = webdriver.ChromeOptions()
        options.add_argument("--window-size=1400,1000")
        options.add_argument("--no-first-run")
        if args.headless:
            options.add_argument("--headless=new")
        driver = webdriver.Chrome(options=options)  # Selenium Manager finds the matching driver
        w = Walk(driver, base, slow, shots, visible)
        try:
            walkthrough(w, files, topic, db)
        except Exception as exc:  # show what broke instead of a bare traceback
            w.result.add(f"walkthrough stopped at step {w.step}", False, f"{type(exc).__name__}: {str(exc)[:200]}")
            w.shot("error")
        finally:
            passed = sum(ok for _, ok, _ in w.result.checks)
            summary = f"Finished: {passed}/{len(w.result.checks)} checks passed"
            try:
                driver.execute_script(CAPTION_JS, summary)
                if visible:
                    time.sleep(args.hold)
            finally:
                driver.quit()
                server.terminate()
                server.wait(timeout=10)

    passed = sum(ok for _, ok, _ in w.result.checks)
    print(f"\n{passed}/{len(w.result.checks)} checks passed. Screenshots: {shots}")
    for name, ok, detail in w.result.checks:
        if not ok:
            print(f"  FAILED: {name}  {detail}")
    return 0 if w.result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
