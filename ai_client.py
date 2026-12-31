"""
ai_client.py - OpenRouter API integration (OpenAI-compatible).

Rules:
  - Always use the model from config.OPENROUTER_MODEL - never hardcode.
  - Always validate that the response is parseable JSON.
  - Retry up to 3 times on failure.
  - Save raw response to output/ for debugging if parsing fails.
"""

import asyncio
import json
import re
from datetime import datetime
from openai import AsyncOpenAI

import config
import logger


async def call_ai(system_prompt: str, user_message: str, date_str: str = None, model: str = None) -> dict:
    """
    Sends the prompt to OpenRouter and returns the parsed watchlist JSON.

    Parameters:
        system_prompt: System role instructions (from prompt_builder.py)
        user_message:  JSON data payload string (from prompt_builder.py)
        date_str:      Analysis date (YYYY-MM-DD) — used for prompt snapshot filename
        model:         OpenRouter model ID. Defaults to config.OPENROUTER_MODEL.

    Returns:
        Parsed dict matching the watchlist schema.

    Raises:
        Exception if API call fails after all retries.
    """
    client = AsyncOpenAI(
        api_key=config.OPENROUTER_API_KEY,
        base_url=config.OPENROUTER_BASE_URL,
    )
    max_retries = 2
    model_id = model or config.OPENROUTER_MODEL

    # Save prompt snapshot for inspection on first attempt
    _save_prompt_snapshot(system_prompt, user_message, date_str, model_id)

    for attempt in range(1, max_retries + 1):
        try:
            logger.info(
                f"OpenRouter [{model_id}] attempt {attempt}/{max_retries} "
                f"— prompt: ~{len(system_prompt)+len(user_message)} chars"
            )

            create_kwargs = {
                "model": model_id,
                "temperature": 0.2,
                "max_tokens": config.OPENROUTER_MAX_TOKENS,
                "timeout": 120,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
            }
            if config.OPENROUTER_REASONING_EFFORT:
                create_kwargs["extra_body"] = {
                    "reasoning": {"effort": config.OPENROUTER_REASONING_EFFORT},
                }

            response = await asyncio.wait_for(
                client.chat.completions.create(**create_kwargs),
                timeout=180,
            )

            if not response.choices or not response.choices[0].message:
                logger.error(
                    f"Unexpected API response structure: choices={response.choices!r}"
                )
                raise Exception("API returned empty or malformed response")

            raw_content = response.choices[0].message.content
            if raw_content is None:
                finish_reason = response.choices[0].finish_reason
                logger.error(
                    f"API returned None content. Finish reason: {finish_reason}"
                )
                raise Exception(f"No content in response (finish_reason={finish_reason})")
            logger.debug(f"Raw AI response length: {len(raw_content)} chars")

            parsed = _parse_json_response(raw_content)
            logger.success("AI response parsed successfully.")
            return parsed

        except Exception as e:
            logger.error(f"OpenRouter API attempt {attempt} failed: {e}")
            if attempt == max_retries:
                _save_raw_response_on_error(str(e))
                raise Exception(
                    f"OpenRouter API failed after {max_retries} attempts. "
                    f"Check output/ai_error_*.txt for details."
                )
            await asyncio.sleep(10)

    raise Exception("AI call failed unexpectedly.")


def _parse_json_response(raw: str) -> dict:
    """
    Extracts and parses JSON from the AI response.
    Handles cases where the model wraps JSON in markdown fences despite instructions.
    Normalises old schema keys (buy_watchlist/sell_watchlist) to new schema if present.
    """
    cleaned = raw.strip()

    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-z]*\n?", "", cleaned)
        cleaned = re.sub(r"\n?```$", "", cleaned)
        cleaned = cleaned.strip()

    if not cleaned.startswith("{"):
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match:
            cleaned = match.group()
        else:
            raise json.JSONDecodeError(
                "No JSON object found in AI response", cleaned, 0
            )

    parsed = json.loads(cleaned)

    # Normalise structured_watchlist → flat keys expected by downstream code
    if "structured_watchlist" in parsed:
        sw = parsed.pop("structured_watchlist")
        if isinstance(sw, dict):
            parsed["watchlist"] = sw.get("buy", [])
            parsed["sell_list"] = sw.get("sell", [])
            if sw.get("market_comment"):
                parsed["market_comment"] = sw["market_comment"]
            if sw.get("sector_sentiment"):
                parsed["sector_sentiment"] = sw["sector_sentiment"]

    required_keys = ["watchlist"]
    missing = [k for k in required_keys if k not in parsed]

    if missing and "buy_watchlist" not in parsed:
        logger.warning(f"AI response missing expected watchlist keys: {missing}")

    if "buy_watchlist" in parsed and "watchlist" not in parsed:
        parsed["watchlist"] = parsed.pop("buy_watchlist")

    if "sell_watchlist" in parsed and "excluded_caution_stocks" not in parsed:
        caution = parsed.pop("caution_stocks", [])
        parsed.setdefault("excluded_caution_stocks", caution)

    if "market_summary" in parsed and "market_comment" not in parsed:
        parsed["market_comment"] = parsed.pop("market_summary")

    # Normalise market_comment: AI may return dict with "comment" key
    mc = parsed.get("market_comment")
    if isinstance(mc, dict):
        parsed["market_comment"] = mc.get("comment", str(mc))

    # Normalise sell_list if present
    if "sell_list" not in parsed and "sell_watchlist" in parsed:
        parsed["sell_list"] = parsed.pop("sell_watchlist")

    logger.info(
        f"Watchlist entries: {len(parsed.get('watchlist', []))}, "
        f"sell: {len(parsed.get('sell_list', []))}, "
        f"excluded: {len(parsed.get('excluded_caution_stocks', []))}"
    )

    return parsed


def _save_prompt_snapshot(system_prompt: str, user_message: str, date_str: str = None, model: str = None) -> None:
    """Saves the full AI prompt (system + user message) to output/prompts/ for inspection."""
    try:
        ts = datetime.now().strftime("%H%M%S")
        label = date_str or datetime.now().strftime("%Y-%m-%d")
        prompt_dir = config.OUTPUT_DIR / "prompts"
        prompt_dir.mkdir(parents=True, exist_ok=True)
        path = prompt_dir / f"ai_prompt_{label}_{ts}.json"
        snapshot = {
            "analysis_date": label,
            "saved_at": datetime.now().isoformat(),
            "model": model or config.OPENROUTER_MODEL,
            "temperature": 0.2,
            "max_tokens": config.OPENROUTER_MAX_TOKENS,
            "system_prompt_chars": len(system_prompt),
            "user_message_chars": len(user_message),
            "total_chars": len(system_prompt) + len(user_message),
            "est_tokens": (len(system_prompt) + len(user_message)) // 3,
            "system_prompt": system_prompt,
            "user_message": user_message,
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(snapshot, f, indent=2, ensure_ascii=False)
        logger.info(f"[ai_client] Prompt snapshot saved → prompts/{path.name}")
    except Exception:
        pass


def _save_raw_response_on_error(error_text: str) -> None:
    """Saves error details to output directory for debugging."""
    try:
        ts = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        path = config.OUTPUT_DIR / f"ai_error_{ts}.txt"
        with open(path, "w", encoding="utf-8") as f:
            f.write(error_text)
        logger.debug(f"Error details saved to {path}")
    except Exception:
        pass