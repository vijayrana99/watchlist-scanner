# Cloudflare Bypass — Quick Reference

> Whenever API calls fail with "Cloudflare detected", "Just a moment...", or Turnstile challenges — use these techniques.

## Root Cause

NepseAlpha uses Cloudflare Turnstile to block automated requests. Two different paths trigger it:
1. **Browser page navigation** — `page.goto()` to a URL gets a CF challenge page
2. **AJAX calls through browser page** — `page.evaluate()` → `fetch()` from a CF-blocked page

## Solution Matrix

| Scenario | Fix | Location |
|---|---|---|
| Page navigation hits CF | Copy auth cookies to context, navigate to safe page, wait | `run_analysis.py` fundamentals loop |
| AJAX calls hit CF (MOST COMMON) | Use `APIRequestContext` instead of browser page | `fetcher.py:_get()` fallback |

## Technique 1: APIRequestContext (Bypasses CF for most endpoints)

**The fix:** Playwright's `BrowserContext.request` creates an `APIRequestContext` that shares the browser's cookies but makes HTTP requests directly — no browser page, no Turnstile.

**NOTE:** Some endpoints (like `/ajax/signals`) may return 403 without proper browser referer headers. Test first with a single symbol before deploying broadly.

```python
# In run_analysis.py, after authentication:
request_ctx = context.request  # context is the authenticated BrowserContext
fetcher.set_request_context(request_ctx)

# Before AJAX calls that hit CF:
saved_page = fetcher._clear_browser_page()  # _get() will use request context
result = await fetcher.fetch_something()
fetcher._restore_browser_page(saved_page)
```

**How it works:** `fetcher.py:_get()` checks transports in order:
1. `_BROWSER_PAGE` → uses `page.evaluate()` → **hits CF**
2. `_REQUEST_CONTEXT` → uses Playwright HTTP → **no CF!**
3. `httpx` → no cookies → **401**

So clearing `_BROWSER_PAGE` before a call forces fallback to `_REQUEST_CONTEXT`.

**Reusable pattern for any step:**
```python
# Before batch of AJAX calls:
saved_page = fetcher._clear_browser_page()
try:
    for sym in symbols:
        data = await fetcher.fetch_stock_fundamentals(sym)
        # ... process ...
finally:
    fetcher._restore_browser_page(saved_page)
```

## Technique 2: Cookie Copy for Batch Contexts

When creating a new browser context for parallel page navigation, copy the auth cookies:

```python
ctx = await browser.new_context(**config.CONTEXT_OPTIONS)
auth_cookies = await authenticated_context.cookies()
await ctx.add_cookies(auth_cookies)
```

## Technique 3: Page Navigation CF Recovery (with safe-page retry)

If a `page.goto()` hits CF, navigate to safe page to clear state, then retry:**

```python
# First attempt
await page.goto(target_url, wait_until="domcontentloaded", timeout=30000)
await login.wait_for_cloudflare(page, timeout_ms=15000)

if not await login.verify_page_loaded(page, expected_path_fragment="..."):
    # Retry after clearing CF state
    await page.goto(config.BASE_API_URL, wait_until="domcontentloaded", timeout=15000)
    await login.wait_for_cloudflare(page, timeout_ms=30000)
    await asyncio.sleep(3)
    await page.goto(target_url, wait_until="domcontentloaded", timeout=30000)
    await login.wait_for_cloudflare(page, timeout_ms=15000)
```
## Technique 4: Simplicity — Single Page, No Batch Contexts

When batch contexts cause more problems (cookie copy, CF, auth expiry), use the main authenticated page directly with longer delays:

```python
# NO batch contexts. Single page loop with retry on CF:
for sym in symbols:
    await fetcher.human_delay(3.0, 6.0)
    await page.goto(f"/tearsheet/{sym}")
    await login.wait_for_cloudflare(page)
    if not login.verify_page_loaded(page):
        # Navigate to safe page, retry
        await page.goto(BASE_URL)
        await login.wait_for_cloudflare(page, timeout_ms=30000)
        await asyncio.sleep(3)
        await page.goto(f"/tearsheet/{sym}")
        await login.wait_for_cloudflare(page)
    await fetch_stock_fundamentals(sym)
```

## Rate Limiting Prevention

- Batch size: 5 symbols per context (was 10)
- Human delay between symbols: 3-6 seconds (was 1-3)
- Semaphore cap: `CONCURRENCY_LIMIT=3`

## Debug Checklist

1. Got "Cloudflare detected during fetch" → **Technique 1** (APIRequestContext)
2. Got "Page redirected to login" → **Technique 2** (copy cookies)
3. Got "Cloudflare challenge did not resolve" → **Technique 3** (recovery)
4. Getting CF on every request → reduce rate (delay, batch size)
