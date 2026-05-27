"""
prompt_builder.py - Re-exports SYSTEM_PROMPT for backward compatibility.

The build_payload() function was removed when the pipeline switched to
sending compiled.json directly to the AI instead of building a custom payload.
"""

from system_prompt import SYSTEM_PROMPT

__all__ = ["SYSTEM_PROMPT"]
