"""
session_store.py - Session data persistence.
Writes one session JSON file per run.
Reads previous sessions for historical comparison.
"""

import json
from datetime import datetime, timedelta
from pathlib import Path

import config
import logger


def make_session_filename() -> Path:
    """Returns the path for the current session file with timestamp."""
    ts = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    return config.SESSIONS_DIR / f"session_{ts}.json"


def save_session(data: dict) -> Path:
    """
    Saves full session data to a timestamped JSON file.
    Also updates the session_latest.json symlink.

    Parameters:
        data: Complete session dictionary to save.

    Returns:
        Path to the saved session file.
    """
    path = make_session_filename()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    latest = config.SESSIONS_DIR / "session_latest.json"
    if latest.is_symlink():
        latest.unlink()
    latest.symlink_to(path.name)

    logger.success(f"Session saved: {path.name}")
    return path


def load_latest_sessions(count: int = 5) -> list:
    """
    Loads the most recent N session files for historical comparison.
    Excludes the symlink file.

    Parameters:
        count: How many past sessions to load

    Returns:
        List of session dicts, most recent first.
        Returns empty list if no sessions exist.
    """
    session_files = sorted(
        [p for p in config.SESSIONS_DIR.glob("session_*.json") if not p.is_symlink()],
        key=lambda p: p.stat().st_mtime,
        reverse=True
    )

    loaded = []
    for f in session_files[:count]:
        try:
            with open(f, "r", encoding="utf-8") as fh:
                loaded.append(json.load(fh))
        except Exception as e:
            logger.warning(f"Could not load session file {f.name}: {e}")

    logger.debug(f"Loaded {len(loaded)} past session(s) for comparison.")
    return loaded


def cleanup_old_sessions() -> None:
    """
    Deletes session files older than config.SESSION_RETENTION_DAYS.
    """
    cutoff = datetime.now() - timedelta(days=config.SESSION_RETENTION_DAYS)
    deleted = 0
    for f in config.SESSIONS_DIR.glob("session_*.json"):
        if f.is_symlink():
            continue
        try:
            mtime = datetime.fromtimestamp(f.stat().st_mtime)
            if mtime < cutoff:
                f.unlink()
                deleted += 1
        except Exception as e:
            logger.warning(f"Could not check/delete {f.name}: {e}")

    if deleted:
        logger.info(
            f"Cleaned up {deleted} session file(s) older than "
            f"{config.SESSION_RETENTION_DAYS} days."
        )