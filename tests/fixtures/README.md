# Test fixtures

Tests never use the live network. Each fixture's origin is recorded here. Don't edit a fixture to make a test pass (CONSTRAINTS.md). Add a new one instead.

| File | Origin | Notes |
|------|--------|-------|
| `daraz_in_stock.html` | **Real** daraz.lk product page, captured 2026-12-23 | Trimmed to product data: JSON-LD Product + `__moduleData__` (tracking, globalConfig, primaryKey, one skuInfo). Description, images and site scripts removed. |
| `daraz_out_of_stock_no_price.html` | Derived from the real page | `availability` set to OutOfStock, `pdt_price` removed. Replace with a real out-of-stock page when you find one. |
| `daraz_missing_price.html` | Derived from the real page | `pdt_price` removed while InStock (simulates a site change). |
| `daraz_block_page.html` | Synthetic | A captcha/anti-bot page with no product data. |
| `aliexpress_productdetail_ok.json` | **Synthetic** | Shape follows the Affiliate API docs and SDKs. Replace with a real response once API keys work. |
| `aliexpress_productdetail_empty.json` | Synthetic | Success code with no product. |
| `aliexpress_error_response.json` | Synthetic | Gateway error (bad signature). |

## Adding a Daraz page (manual, in your browser)
1. Open the product page in your browser.
2. Save it with File > Save Page As > "Webpage, HTML Only".
3. Put it here as `daraz_<short-name>.html` and add a row to this table.
