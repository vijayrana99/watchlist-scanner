"""
ai_client.py - OpenAI API integration.

Rules:
  - Always use the model from config.OPENAI_MODEL - never hardcode.
  - Always validate that the response is parseable JSON.
  - Retry up to 3 times on failure.
  - Save raw response to output/ for debugging if parsing fails.
"""

import json
import re
from datetime import datetime
from openai import AsyncOpenAI

import config
import logger


async def call_ai(system_prompt: str, user_message: str) -> dict:
    """
    Sends the prompt to OpenAI and returns the parsed watchlist JSON.

    Parameters:
        system_prompt: System role instructions (from prompt_builder.py)
        user_message:  compact data payload string (from prompt_builder.py)

    Returns:
        Parsed dict matching the watchlist schema.

    Raises:
        Exception if API call fails after all retries.
    """
    client = AsyncOpenAI(api_key=config.OPENAI_API_KEY)
    max_retries = 3

    for attempt in range(1, max_retries + 1):
        try:
            logger.debug(
                f"Calling OpenAI API (attempt {attempt}/{max_retries}) "
                f"- model: {config.OPENAI_MODEL}"
            )

            response = await client.chat.completions.create(
                model=config.OPENAI_MODEL,
                max_tokens=config.OPENAI_MAX_TOKENS,
                temperature=0.2,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
            )

            raw_content = response.choices[0].message.content
            logger.debug(f"Raw AI response length: {len(raw_content)} chars")

            parsed = _parse_json_response(raw_content)
            logger.success("AI response parsed successfully.")
            return parsed

        except Exception as e:
            logger.error(f"OpenAI API attempt {attempt} failed: {e}")
            if attempt == max_retries:
                _save_raw_response_on_error(str(e))
                raise Exception(
                    f"OpenAI API failed after {max_retries} attempts. "
                    f"Check output/ai_error_*.txt for details."
                )
            import asyncio
            await asyncio.sleep(10)

    raise Exception("AI call failed unexpectedly.")


def _parse_json_response(raw: str) -> dict:
    """
    Extracts and parses JSON from the AI response.
    Handles cases where the model wraps JSON in markdown fences despite instructions.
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

    required_keys = ["analysis_date", "buy_watchlist", "sell_watchlist", "caution_stocks"]
    missing = [k for k in required_keys if k not in parsed]
    if missing:
        logger.warning(f"AI response missing expected keys: {missing}")

    return parsed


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
