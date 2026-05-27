"""
diagnose_endpoints.py - Test each API endpoint in isolation.
Quick diagnostic to verify API calls work after CF fixes.

Usage:
    python diagnose_endpoints.py
    python diagnose_endpoints.py --broker 58 --symbol NABIL
"""
import asyncio
import json
import sys

import config
import logger
import login
import fetcher
from playwright.async_api import async_playwright


async def _launch_browser(playwright):
    return await playwright.chromium.launch(
        headless=config.HEADLESS,
        args=[
            "--disable-blink-features=AutomationControlled", "--disable-dev-shm-usage",
            "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
        ],
    )


async def _authenticate():
    """Perform login and return (playwright, browser, page) with authenticated session."""
    playwright = await async_playwright().start()
    browser = await _launch_browser(playwright)
    context = await browser.new_context(
        viewport={"width": config.VIEWPORT_WIDTH, "height": config.VIEWPORT_HEIGHT},
        user_agent=config.USER_AGENT, base_url=config.BASE_API_URL,
        locale="en-US", timezone_id="Asia/Kathmandu",
    )
    await context.set_extra_http_headers(config.API_HEADERS)
    page = await context.new_page()
    await login.apply_stealth(page)
    page.set_default_timeout(60000)
    page.set_default_navigation_timeout(60000)

    auth_success = await login.ensure_authenticated(context, page)
    if not auth_success:
        raise Exception("Authentication failed. Check credentials in .env")

    await page.goto(config.BASE_API_URL + config.ENDPOINT_TOP_ACCUMULATION, wait_until="domcontentloaded")
    if not await login.wait_for_cloudflare(page, timeout_ms=30000):
        raise Exception("Cloudflare challenge not resolved")

    logger.success("Authentication complete.")
    return playwright, browser, page


async def main():
    test_broker = "58"
    test_symbol = "SOHL"

    # Parse optional CLI args
    for i, arg in enumerate(sys.argv[1:], 1):
        if arg == "--broker" and i < len(sys.argv):
            test_broker = sys.argv[i + 1]
        elif arg == "--symbol" and i < len(sys.argv):
            test_symbol = sys.argv[i + 1]

    playwright, browser, page = await _authenticate()
    fetcher.set_browser_page(page)

    try:
        # 1. Test NEPSE Index
        logger.info("\n--- Test: NEPSE Index ---")
        try:
            data = await fetcher.fetch_nepse_index("NEPSE")
            logger.info(f"Type: {type(data).__name__}")
            if isinstance(data, dict):
                logger.info(f"  ltp={data.get('ltp')}, chg={data.get('chg')}")
            else:
                logger.warning(f"  Non-dict response: {str(data)[:200]}")
        except Exception as e:
            logger.error(f"  FAILED: {e}")

        # 2. Test Broker Picks
        logger.info(f"\n--- Test: Broker Picks (broker={test_broker}, today) ---")
        try:
            data = await fetcher.fetch_broker_picks(broker_id=test_broker, date_range="today")
            logger.info(f"Type: {type(data).__name__}")
            if isinstance(data, dict):
                logger.info(f"  Keys: {list(data.keys())}")
                top_buy = data.get("top_buy", [])
                top_sell = data.get("top_sell", [])
                logger.info(f"  top_buy: {len(top_buy)} items, top_sell: {len(top_sell)} items")
                if top_buy:
                    logger.info(f"  First buy: {json.dumps(top_buy[0], default=str)[:200]}")
            else:
                logger.warning(f"  Raw: {str(data)[:300]}")
        except Exception as e:
            logger.error(f"  FAILED: {e}")

        # 3. Test Dealer Cumulative (broker holding changes)
        logger.info(f"\n--- Test: Broker Holding Changes ({test_symbol}) ---")
        try:
            await page.goto(
                config.BASE_API_URL + "/sastoshare/dealers/cumulative",
                wait_until="domcontentloaded", timeout=30000,
            )
            await login.wait_for_cloudflare(page, timeout_ms=15000)
            await asyncio.sleep(2)
            data = await fetcher.fetch_broker_holding_changes(test_symbol)
            logger.info(f"Type: {type(data).__name__}")
            if isinstance(data, dict):
                logger.info(f"  Keys: {list(data.keys())}")
                for k, v in data.items():
                    if isinstance(v, list):
                        logger.info(f"  {k}: {len(v)} items")
                    elif isinstance(v, dict):
                        logger.info(f"  {k}: {len(v)} keys")
            else:
                logger.warning(f"  Raw: {str(data)[:300]}")
        except Exception as e:
            logger.error(f"  FAILED: {e}")

        # 4. Test Broker Holdings
        logger.info(f"\n--- Test: Broker Holdings ({test_symbol}, today) ---")
        try:
            await page.goto(
                config.BASE_API_URL + "/sastoshare/floorsheet/broker-holding",
                wait_until="domcontentloaded", timeout=30000,
            )
            await login.wait_for_cloudflare(page, timeout_ms=15000)
            await asyncio.sleep(2)
            data = await fetcher.fetch_broker_holdings(test_symbol, "today")
            logger.info(f"Type: {type(data).__name__}")
            if isinstance(data, dict):
                fs = data.get("floor_sheet", [])
                logger.info(f"  floor_sheet: {len(fs)} trades, ltp={data.get('ltp')}")
            else:
                logger.warning(f"  Raw: {str(data)[:300]}")
        except Exception as e:
            logger.error(f"  FAILED: {e}")

        # 5. Test Stock Fundamentals
        logger.info(f"\n--- Test: Stock Fundamentals ({test_symbol}) ---")
        try:
            await page.goto(
                config.BASE_API_URL + f"/sastoshare/tearsheet/{test_symbol}",
                wait_until="domcontentloaded", timeout=30000,
            )
            await login.wait_for_cloudflare(page, timeout_ms=15000)
            await asyncio.sleep(2)
            data = await fetcher.fetch_stock_fundamentals(test_symbol)
            logger.info(f"Type: {type(data).__name__}, fields: {len(data)}")
            if data:
                logger.info(f"  {json.dumps(data, default=str)[:300]}")
        except Exception as e:
            logger.error(f"  FAILED: {e}")

        logger.success("\nAll tests complete.")

    finally:
        fetcher.set_browser_page(None)
        await browser.close()
        await playwright.stop()


if __name__ == "__main__":
    asyncio.run(main())
