"""What differs per client: the session id, what a session start is and whether agy is
interactive. Standard library only."""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

AGY_HEADLESS = {"-p", "--print", "--prompt", "acp"}  # agy flags without a terminal
AGY_HEADLESS_PREFIXES = ("--print=", "--prompt=")
ANCESTORS = 8  # processes walked up looking for agy
START_EVENTS = {"SessionStart", "sessionStart"}  # agy and Copilot: no ``source`` to look at


def session_id(client: str, data: dict[str, Any]) -> str | None:
    """Claude: ``session_id`` or ``CLAUDE_CODE_SESSION_ID``; agy: ``conversationId``; Copilot:
    ``sessionId``. Outside Claude there is no fallback to the environment (an agy or Copilot
    launched from Claude Code inherits Claude's variable)."""
    if client == "agy":
        found = data.get("conversationId")
    elif client == "copilot":
        found = data.get("sessionId")
    else:
        found = data.get("session_id") or os.environ.get("CLAUDE_CODE_SESSION_ID")
    return found if isinstance(found, str) and found else None


def is_startup(client: str, event: str, data: dict[str, Any]) -> bool:
    """Whether this is the start of a session: Claude's ``SessionStart`` with ``source`` ``startup``
    (its other sources are ``clear``, ``compact`` and ``resume``); for agy and Copilot, which send
    no such source, their start event."""
    if client == "claude":
        return event == "SessionStart" and data.get("source") == "startup"
    return event in START_EVENTS


def agy_interactive() -> bool:
    """Whether an ``agy`` above this process runs in a terminal: no ``-p``, ``--print`` or ``acp``.

    agy sends the same hook input either way, so the only sign is its command line, read
    from ``/proc``. Without ``/proc`` (not Linux) or without an ``agy`` above, it is False.
    """
    for argv in _ancestors():
        if Path(argv[0]).name == "agy":
            return not _headless(argv[1:])
    return False


def _headless(flags: list[str]) -> bool:
    return any(flag in AGY_HEADLESS or flag.startswith(AGY_HEADLESS_PREFIXES) for flag in flags)


def _ancestors() -> Iterator[list[str]]:
    """The command lines of up to ``ANCESTORS`` processes above this one, from ``/proc``."""
    pid = os.getppid()
    for _ in range(ANCESTORS):
        try:
            argv, pid = _process(pid)
        except OSError:
            return
        yield argv
        if pid <= 1:
            return


def _process(pid: int) -> tuple[list[str], int]:
    """The command line and the parent's pid of a process, from ``/proc``."""
    proc = Path("/proc") / str(pid)
    argv = (proc / "cmdline").read_bytes().decode(errors="replace").split("\0")
    parent = re.search(r"^PPid:\s*(\d+)", (proc / "status").read_text(encoding="utf-8"), re.M)
    return argv, int(parent.group(1)) if parent else 0
