from pathlib import Path

import pytest

from price_pulse.config import ConfigError, load_settings


def test_defaults_when_env_empty():
    s = load_settings({})
    assert s.default_currency == "LKR"
    assert s.database_path == Path("data/price_pulse.db")
    assert s.request_timeout_seconds == 15
    assert "www.daraz.lk" in s.allowed_hosts and "www.aliexpress.com" in s.allowed_hosts
    assert s.aliexpress_api_url == "https://api-sg.aliexpress.com/sync"
    assert not s.aliexpress_configured


def test_reads_values_from_env():
    s = load_settings(
        {
            "NTFY_SERVER": "https://ntfy.example.com/",
            "NTFY_TOPIC": "abc",
            "DATABASE_PATH": "/tmp/x.db",
            "LOG_LEVEL": "debug",
            "REQUEST_TIMEOUT_SECONDS": "30",
            "ALLOWED_HOSTS": " WWW.DARAZ.LK , ",
        }
    )
    assert s.ntfy_server == "https://ntfy.example.com"
    assert s.ntfy_topic == "abc"
    assert s.database_path == Path("/tmp/x.db")
    assert s.log_level == "DEBUG"
    assert s.request_timeout_seconds == 30
    assert s.allowed_hosts == ("www.daraz.lk",)


def test_secrets_hidden_from_repr():
    s = load_settings({"NTFY_TOKEN": "tk_secret", "ALIEXPRESS_APP_KEY": "k123", "ALIEXPRESS_APP_SECRET": "sec456"})
    assert s.ntfy_token == "tk_secret"
    assert s.aliexpress_configured
    for secret in ("tk_secret", "k123", "sec456"):
        assert secret not in repr(s)


@pytest.mark.parametrize(
    "env",
    [
        {"LOG_LEVEL": "LOUD"},
        {"DEFAULT_CURRENCY": "USD"},
        {"REQUEST_TIMEOUT_SECONDS": "abc"},
        {"REQUEST_TIMEOUT_SECONDS": "0"},
        {"MIN_REQUEST_DELAY_SECONDS": "-1"},
        {"ALIEXPRESS_API_URL": "http://api-sg.aliexpress.com/sync"},
    ],
)
def test_invalid_values_raise(env):
    with pytest.raises(ConfigError):
        load_settings(env)


def test_notification_settings():
    s = load_settings({"NTFY_SERVER": "https://ntfy.example.com", "NTFY_TOPIC": "pp_alerts-1",
                       "NOTIFY_COOLDOWN_HOURS": "0", "NOTIFY_MAX_ATTEMPTS": "5"})
    assert s.notifications_configured
    assert (s.notify_cooldown_hours, s.notify_max_attempts) == (0, 5)
    assert "pp_alerts-1" not in repr(s)
    assert not load_settings({}).notifications_configured


@pytest.mark.parametrize(
    "env",
    [
        {"NTFY_TOPIC": "has space"},
        {"NTFY_TOPIC": "a/b"},
        {"NTFY_TOPIC": "x" * 65},
        {"NTFY_SERVER": "ftp://ntfy.example.com"},
        {"NTFY_SERVER": "not a url"},
        {"NTFY_SERVER": "http://ntfy.example.com", "NTFY_TOKEN": "tk_x"},
        {"NOTIFY_MAX_ATTEMPTS": "0"},
        {"NOTIFY_COOLDOWN_HOURS": "-1"},
    ],
)
def test_invalid_notification_settings(env):
    with pytest.raises(ConfigError):
        load_settings(env)


def test_http_token_allowed_for_localhost():
    assert load_settings({"NTFY_SERVER": "http://localhost:8080", "NTFY_TOKEN": "tk_x"}).ntfy_token == "tk_x"


def test_scheduler_settings_defaults_and_bounds():
    s = load_settings({})
    assert (s.scheduler_tick_minutes, s.max_checks_per_tick) == (5, 20)
    s = load_settings({"SCHEDULER_TICK_MINUTES": "15", "MAX_CHECKS_PER_TICK": "50"})
    assert (s.scheduler_tick_minutes, s.max_checks_per_tick) == (15, 50)
    for env in ({"SCHEDULER_TICK_MINUTES": "0"}, {"SCHEDULER_TICK_MINUTES": "61"}, {"MAX_CHECKS_PER_TICK": "501"}):
        with pytest.raises(ConfigError):
            load_settings(env)
