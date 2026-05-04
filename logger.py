"""
logger.py - Structured logging for NEPSE Intelligence Platform.
All modules import from here. Never use print() for operational messages.
"""

import logging
import sys
from pathlib import Path

BASE_DIR = Path(__file__).parent.resolve()
LOG_FILE = BASE_DIR / "nepse.log"

_logger = logging.getLogger("nepse")
_logger.setLevel(logging.DEBUG)

_formatter = logging.Formatter(
    fmt="%(asctime)s %(levelname)-8s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

_console = logging.StreamHandler(sys.stdout)
_console.setLevel(logging.INFO)
_console.setFormatter(_formatter)

_file = logging.FileHandler(LOG_FILE, encoding="utf-8")
_file.setLevel(logging.DEBUG)
_file.setFormatter(_formatter)

_logger.addHandler(_console)
_logger.addHandler(_file)


def info(msg: str) -> None:
    _logger.info(msg)


def debug(msg: str) -> None:
    _logger.debug(msg)


def warning(msg: str) -> None:
    _logger.warning(msg)


def error(msg: str) -> None:
    _logger.error(msg)


def success(msg: str) -> None:
    """Logs as INFO with a checkmark prefix for visual clarity."""
    _logger.info(f"✓ {msg}")