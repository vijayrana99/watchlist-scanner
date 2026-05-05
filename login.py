"""
login.py - Authentication for nepsealpha.com.
Handles session restoration and fresh login flows.
"""

import asyncio
import json
from playwright.async_api import BrowserContext, Page

import config
import logger


async def wait_for_cloudflare(page: Page, timeout_ms: int = 30000) -> bool:
    """
    Detects if the page is currently showing a Cloudflare challenge
    and waits for it to resolve.

    Uses a fast-path: if no CF indicators are present on first check,
    returns True immediately without entering the polling loop.
    """
    cloudflare_titles = ["Just a moment...", "Checking your browser", "Verify you are human"]
    try:
        title = await page.title()
        has_cf_element = await page.query_selector("#cf-content")

        # Fast-path: no CF challenge detected at all
        if not any(ct in title for ct in cloudflare_titles) and not has_cf_element:
            return True

        # CF actually detected — poll until resolved
        logger.info("Cloudflare challenge detected. Waiting for resolution...")
        start = asyncio.get_event_loop().time()
        timeout = timeout_ms / 1000
        while (asyncio.get_event_loop().time() - start) < timeout:
            try:
                title = await page.title()
                has_cf = await page.query_selector("#cf-content")
                if not any(ct in title for ct in cloudflare_titles) and not has_cf:
                    logger.info("Cloudflare challenge resolved \u2713")
                    return True
            except Exception:
                pass
            await asyncio.sleep(1)

        logger.warning("Cloudflare challenge did not resolve within timeout.")
        return False
    except Exception as e:
        logger.warning(f"Error while checking for Cloudflare: {e}")
        return False


async def ensure_authenticated(context: BrowserContext, page: Page) -> bool:
    """
    Ensures the browser context is authenticated with nepsealpha.com.
    Attempts session restore first, then performs fresh login if needed.

    Parameters:
        context: Playwright BrowserContext
        page:    Playwright Page

    Returns:
        True if authenticated successfully.

    Raises:
        Exception if fresh login fails.
    """
    session_file = config.SESSION_FILE

    # ATTEMPT SESSION RESTORE
    if session_file.exists():
        logger.info("Attempting session restore...")
        try:
            with open(session_file, "r") as f:
                cookies = json.load(f)
            await context.add_cookies(cookies)
            await page.goto(config.CHART_URL)
            await wait_for_cloudflare(page)
            await page.wait_for_load_state("domcontentloaded")

            current_url = page.url
            if "/login" in current_url:
                logger.warning("Session expired (redirected to /login). Performing fresh login...")
                session_file.unlink(missing_ok=True)
            else:
                # Check if login form is visible on the page
                login_form = await page.query_selector('input[name="email"], input[type="email"]')
                if login_form:
                    logger.warning("Session expired (login form visible). Performing fresh login...")
                    session_file.unlink(missing_ok=True)
                else:
                    logger.info("Session restored from disk ✓")
                    return True

        except json.JSONDecodeError as e:
            logger.warning(f"Session file is invalid JSON: {e}. Deleting and performing fresh login...")
            session_file.unlink(missing_ok=True)
        except Exception as e:
            logger.warning(f"Session restore failed: {e}. Performing fresh login...")
            session_file.unlink(missing_ok=True)

    return await _perform_fresh_login(context, page)


async def _perform_fresh_login(context: BrowserContext, page: Page) -> bool:
    """
    Performs a fresh credentials-based login to nepsealpha.com.
    Saves cookies to session.json on success.

    Parameters:
        context: Playwright BrowserContext
        page:    Playwright Page

    Returns:
        True if login successful.

    Raises:
        Exception if login fails.
    """
    logger.info("Performing fresh login...")

    try:
        # Step 1: Navigate to login page
        await page.goto(config.LOGIN_URL)
        await wait_for_cloudflare(page)

        # Step 2: Wait for login form to be visible
        await page.wait_for_selector(
            'input[name="email"], input[type="email"], input[type="text"]',
            state="visible",
            timeout=15000
        )
        logger.info("Login form visible")

        # Step 3: Fill email field (SastoShare uses text input, not email type)
        await page.fill('input[name="email"], input[type="email"], input[type="text"]', config.EMAIL)

        # Step 4: Fill password field
        await page.fill('input[type="password"], input[name="password"]', config.PASSWORD)

        # Step 5: Click submit button (text is "Sign In")
        await page.click('button[type="submit"]')

        # Step 6: Wait for navigation away from /login (timeout: 30 seconds)
        try:
            await page.wait_for_url(
                lambda url: "/login" not in url,
                timeout=30000
            )
        except Exception:
            # Still on /login — login might have failed or is still verifying
            # Check if still showing login form
            login_form = await page.query_selector('input[type="text"]:not([type="checkbox"]), input[name="email"]')
            if login_form:
                logger.error("Login failed: still on /login after 30 seconds. Check credentials.")
                raise Exception("Login failed: invalid credentials or login page did not redirect")
            # If no login form, we might have passed to another page
            pass

        # Step 7: Extract all cookies from the browser context
        cookies = await context.cookies()

        # Save to session.json as standard Playwright cookies array
        with open(config.SESSION_FILE, "w") as f:
            json.dump(cookies, f, indent=2)

        logger.info("Login successful. Session saved.")
        return True

    except Exception as e:
        logger.error(f"Login failed: {e}")
        raise
