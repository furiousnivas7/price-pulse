import price_pulse
from price_pulse import main as main_module


def test_package_imports_with_version():
    assert price_pulse.__version__ == "0.1.0"


def test_main_runs_and_prints_banner(capsys, monkeypatch):
    for var in ("LOG_LEVEL", "DEFAULT_CURRENCY", "ALLOWED_HOSTS", "ALIEXPRESS_APP_KEY", "ALIEXPRESS_APP_SECRET"):
        monkeypatch.delenv(var, raising=False)
    assert main_module.main([]) == 0
    out = capsys.readouterr().out
    assert "PRICE PULSE" in out
    assert "Application initialized successfully." in out
    assert "daraz: saved pages only" in out
    assert "aliexpress: official API (keys missing)" in out


def test_main_returns_error_on_bad_config(capsys, monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "LOUD")
    assert main_module.main([]) == 1
    assert "Configuration error" in capsys.readouterr().err
