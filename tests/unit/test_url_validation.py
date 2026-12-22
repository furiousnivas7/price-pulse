import pytest

from price_pulse.config import DEFAULT_ALLOWED_HOSTS
from price_pulse.core.exceptions import InvalidURLError
from price_pulse.core.url_validation import validate_url


def ok(url):
    return validate_url(url, DEFAULT_ALLOWED_HOSTS)


def test_normalizes_to_https_without_query_or_fragment():
    assert (
        ok("http://WWW.Daraz.lk/products/x-i1-s2.html?spm=a&from=search#top")
        == "https://www.daraz.lk/products/x-i1-s2.html"
    )


def test_accepts_explicit_default_port_and_trailing_dot():
    assert ok("https://www.aliexpress.com.:443/item/1.html") == "https://www.aliexpress.com/item/1.html"


@pytest.mark.parametrize(
    "url",
    [
        "",
        "   ",
        None,
        "ftp://www.daraz.lk/products/x.html",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "https://evil.example.com/products/x.html",
        "https://www.daraz.lk.evil.com/products/x.html",
        "https://user:pass@www.daraz.lk/products/x.html",
        "https://www.daraz.lk:8080/products/x.html",
        "https://127.0.0.1/products/x.html",
        "https://169.254.169.254/latest/meta-data",
        "https://[::1]/x",
        "https://10.0.0.5/x",
        "https:///nohost",
        "https://www.daraz.lk/products/x y.html",
        "https://www.daraz.lk/" + "a" * 3000,
        "https://www.daraz.lk:99999/x",
    ],
)
def test_rejects_unsafe_or_unapproved_urls(url):
    with pytest.raises(InvalidURLError):
        validate_url(url, DEFAULT_ALLOWED_HOSTS)


def test_allowlist_is_respected():
    with pytest.raises(InvalidURLError):
        validate_url("https://www.daraz.lk/products/x.html", ["www.aliexpress.com"])
