# FLOW — how data moves

## 1. Add product
```
User(url, target, interval)
  -> validate_url (scheme, allowlist host, not private IP)   -- fail: InvalidURLError
  -> ScraperManager.get(url) -> adapter                       -- fail: UnsupportedStoreError
  -> adapter.extract_product(url) -> ProductData              -- fail: ScrapeError
  -> reject duplicate url
  -> INSERT products; INSERT first price_history row
```

## 2. Scheduled check (every interval, per product)
```
APScheduler tick (max_instances=1, coalesce)
  -> select active products that are due
  -> adapter.extract_product(url)
       error/None price -> log failed check, STOP (no alert, no history row)
       ok -> INSERT price_history
  -> PriceEngine.compare(current, previous, target, min/max)
  -> target reached AND not already alerted (state/cooldown)?
       yes -> ntfy POST -> INSERT notifications(status sent/failed, attempts)
              failed -> retry with backoff
```

## 3. Dashboard (P08)
Streamlit reads the same services and repositories. It never touches the scrapers directly except via "check now".

## Trust boundaries
User input and HTML from stores are untrusted: validate and sanitize both. Secrets (ntfy topic) are read from env at startup.
