"""Long-running command durations prompt field and OSC terminal notifications."""

from __future__ import annotations

import itertools
import re
from typing import Any, Callable, Sequence

from xonsh.built_ins import XSH

from . import utils

Notifier = Callable[[str, str], None]

_kitty_notif_counter = itertools.count(1)
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")


def _get_long_duration() -> float:
    env = XSH.env or {}
    val = env.get("XONTRIB_CD_LONG_DURATION", 5)
    try:
        return float(val)
    except (TypeError, ValueError):
        return 5.0


def _should_trigger_notification() -> bool:
    env = XSH.env or {}
    val = env.get("XONTRIB_CD_TRIGGER_NOTIFICATION", True)
    if isinstance(val, str):
        return val.strip().lower() not in {"", "0", "false", "no", "off"}
    return bool(val)


def secs_to_readable(secs: float) -> str:
    """Format a duration in seconds into a compact human-readable string."""
    total = round(secs)
    if total <= 0:
        return "0s"

    readable = ""
    hours, remainder = divmod(total, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        readable += f"{hours}h"
    if hours or minutes:
        readable += f"{minutes}m"
    if hours or minutes or seconds:
        readable += f"{seconds}s"
    return readable


def _sanitize_osc_text(
    text: str, *, strip_semicolon: bool = False, max_len: int = 100
) -> str:
    cleaned = _CONTROL_CHARS_RE.sub(" ", text)
    if strip_semicolon:
        cleaned = cleaned.replace(";", " ")
    cleaned = " ".join(cleaned.split())
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def notify_osc9(title: str, message: str) -> None:
    """Send a generic OSC 9 notification (iTerm2 and fallback terminals)."""
    safe_title = _sanitize_osc_text(title)
    safe_msg = _sanitize_osc_text(message)
    body = f"{safe_title} -> {safe_msg}" if safe_title else safe_msg
    utils.write_osc9_notify(body)


def notify_osc777(title: str, message: str) -> None:
    """Send an OSC 777 notification (Ghostty and WezTerm)."""
    safe_title = _sanitize_osc_text(title, strip_semicolon=True)
    safe_msg = _sanitize_osc_text(message, strip_semicolon=False)
    utils.write_osc777_notify(safe_title, safe_msg)


def notify_osc99(title: str, message: str) -> None:
    """Send an OSC 99 notification (Kitty) when the terminal is unfocused."""
    notif_id = f"cd-{next(_kitty_notif_counter)}"
    safe_title = _sanitize_osc_text(title)
    safe_msg = _sanitize_osc_text(message)
    utils.write_osc99_notify(safe_title, safe_msg, notif_id)


_notifier: Notifier = notify_osc9


def set_notifier(notifier: Notifier) -> None:
    """Configure the active notification emitter for the current terminal."""
    global _notifier
    _notifier = notifier


def notify(title: str, message: str) -> None:
    """Emit a notification using the configured terminal notifier."""
    _notifier(title, message)


def long_cmd_duration() -> str | None:
    """Return formatted duration of the last command if it exceeded the threshold."""
    history = XSH.history
    if not history or not history.tss:
        return None

    start_t, end_t = history.tss[-1]
    interval = end_t - start_t
    if interval > _get_long_duration():
        return secs_to_readable(interval)
    return None


def on_postcommand(
    cmd: str = "",
    rtn: int = 0,
    out: Any = None,
    ts: Sequence[float] | None = None,
    **_: Any,
) -> None:
    """Notify the terminal when a command runs longer than `$XONTRIB_CD_LONG_DURATION`."""
    if not _should_trigger_notification():
        return
    if not ts or len(ts) < 2:
        return

    interval = ts[1] - ts[0]
    if interval > _get_long_duration():
        title = _sanitize_osc_text(str(cmd))
        if not title:
            return
        readable = secs_to_readable(interval)
        message = f"{'Failed' if rtn else 'Done'} in {readable}"
        notify(title, message)


def register_prompt_field() -> None:
    """Register the `long_cmd_duration` prompt field in `$PROMPT_FIELDS`."""
    if XSH.env and "PROMPT_FIELDS" in XSH.env:
        XSH.env["PROMPT_FIELDS"]["long_cmd_duration"] = long_cmd_duration


def register_notification_hook() -> None:
    """Idempotently register the post-command notification hook."""
    events = XSH.builtins.events
    if on_postcommand not in events.on_postcommand:
        events.on_postcommand(on_postcommand)
