"""
diagnose_endpoints.py - Test each failing enpdition in isolation.
Quick diagnostic to see if API calls work after our CF fixes.
"""
import asyncio
import json
import sys
sys.path.insert(0, ".")

import config
import logger
import login
import fetcher


async def main():
    logger.info("Logging in with browser...")
    try:
        await login.login_with_browser()
        logger.success("Login OK")
    except Exception as e:
        logger.error(f"Login failed: {e}")
        return

    # 1. Test NEPSE Index
    logger.info("\n--- Test: NEPSE Index ---")
    try:
        data = await fetcher.fetch_nepse_index("NEPSE")
        logger.info(f"Type: {type(data).__name__}, Value: {json.dumps(data, default=str)[:200]}")
        if isinstance(data, dict):
            logger.info(f"  ltp={data.get('ltp')}, chg={data.get('chg')}")
        else:
            logger.warning(f"  Non-dict response: {data}")
    except Exception as e:
        logger.error(f"  FAILED: {e}")

    # 2. Test Broker Picks - today for broker 58
    logger.info("\n--- Test: Broker Picks (broker=58, today) ---")
    try:
        data = await fetcher.fetch_broker_picks(broker_id="58", date_range="today")
        logger.info(f"Type: {type(data).__name__}")
        if isinstance(data, dict):
            logger.info(f"  Keys: {list(data.keys())}")
            top_buy = data.get("top_buy", [])
            top_sell = data.get("top_sell", [])
            logger.info(f"  top_buy: {len(top_buy)} items")
            logger.info(f"  top_sell: {len(top_sell)} items")
            if top_buy:
                logger.info(f"  First buy: {json.dumps(top_buy[0], default=str)[:200]}")
        else:
            logger.warning(f"  Raw: {str(data)[:300]}")
    except Exception as e:
        logger.error(f"  FAILED: {e}")

    # 3. Test Dealer Cumulative for SOHL (had empty data)
    logger.info("\n--- Test: Dealer Cumulative (SOHL) ---")
    try:
        # Need to navigate to dealer page first
        await login.page.goto(
            config.BASE_URL + "/sastoshare/dealers/cumulative",
            wait_until="domcontentloaded",
            timeout=config.PAGE_LOAD_TIMEOUT,
        )
        import time
        time.sleep(2)
        data = await fetcher.fetch_broker_holding_changes("SOHL")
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

    # 4. Test Dealer Cumulative for a symbol that had partial data (SOHL inner)
    logger.info("\n--- Test: Dealer Cumulative (RLEL - was empty) ---")
    try:
        data = await fetcher.fetch_broker_holding_changes("RLEL")
        logger.info(f"Type: {type(data).__name__}")
        if isinstance(data, dict):
            logger.info(f"  Keys: {list(data.keys())}")
        else:
            logger.warning(f"  Raw: {str(data)[:300]}")
    except Exception as e:
        logger.error(f"  FAILED: {e}")

    logger.success("\nDone.")


if __name__ == "__main__":
    asyncio.run(main())