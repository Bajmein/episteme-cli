"""``episteme hook --client <claude|agy|copilot> <event>``: read stdin, call each active component.

See the package docstring (``episteme.hooks``) for the contract of ``handle``.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

CLIENTS = ("claude", "agy", "copilot")


def main(argv: list[str]) -> None:
    """Print the hook's JSON answer. Never raises and always exits 0 (the caller returns)."""
    raw = _read_stdin()
    try:
        options = _parse(argv)
        out, notice = _run(*options, _parse_input(raw)) if options else ({}, "")
        from episteme.hooks.render import render

        print(render(options[0] if options else "claude", out, notice))
    except Exception as exc:  # a broken hook must not stop the client
        print(f"episteme-hook: {type(exc).__name__}: {exc}", file=sys.stderr)
        print("{}")


def _read_stdin() -> str:
    try:
        return sys.stdin.read()
    except (OSError, ValueError, UnicodeDecodeError):
        return ""


def _parse(argv: list[str]) -> tuple[str, str] | None:
    """``(client, event)`` of ``--client C [event]`` (or ``--client=C``); None without a client."""
    client, event = "", ""
    args = iter(argv)
    for arg in args:
        flag, equals, value = arg.partition("=")
        if flag == "--client":
            client = value if equals else next(args, "")
        elif not arg.startswith("-"):
            event = arg
    return (client, event) if client in CLIENTS else None


def _parse_input(raw: str) -> dict[str, Any]:
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def project_dir(client: str, data: dict[str, Any]) -> Path:
    """The project folder: Claude's ``cwd``, agy's first workspace, Copilot's project dir or cwd."""
    root: object
    if client == "agy":
        paths = data.get("workspacePaths")
        root = paths[0] if isinstance(paths, list) and paths else None
    elif client == "copilot":
        root = os.environ.get("COPILOT_PROJECT_DIR") or data.get("cwd")
    else:
        root = data.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR")
    return Path(root) if isinstance(root, str) and root else Path.cwd()


def vault_dir() -> Path:
    """The vault the way ``startup`` resolves it, without creating it."""
    return Path(os.environ.get("EPISTEME_VAULT") or Path.home() / ".episteme")


def _run(client: str, event: str, data: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """The answer for the client and the line for the person."""
    from episteme.core.project_config import trusted_components
    from episteme.hooks.render import output

    root = project_dir(client, data)
    event = str(data.get("hook_event_name") or data.get("hookEventName") or event)
    active = trusted_components(vault_dir(), root)
    payload = {"client": client, "event": event, "input": data, "project_dir": str(root)}
    contexts, notices = _collect(active, payload)
    if event == "SessionStart" and data.get("source") == "startup":
        notices.extend(_startup_notices(active))
    return output(client, event, "\n\n".join(contexts)), "\n".join(notices)


def _collect(active: tuple[str, ...], payload: dict[str, Any]) -> tuple[list[str], list[str]]:
    """The ``context`` and ``notice`` strings of each active component that has a hook."""
    contexts: list[str] = []
    notices: list[str] = []
    for name in active:
        result = _call(name, payload)
        for key, into in (("context", contexts), ("notice", notices)):
            value = result.get(key)
            if isinstance(value, str) and value.strip():
                into.append(value)
    return contexts, notices


def _call(name: str, payload: dict[str, Any]) -> dict[str, Any]:
    """``handle(payload)`` of component ``name``; ``{}`` when it has none, fails or says nothing."""
    from episteme.core.components import HOOKS, find

    entry = find(HOOKS, name)
    if entry is None:
        return {}
    try:
        result = entry.load()(payload)
    except Exception as exc:  # a component must not take the others down
        print(f"episteme-hook: {name}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return {}
    return result if isinstance(result, dict) else {}


def _startup_notices(active: tuple[str, ...]) -> list[str]:
    """At ``SessionStart(startup)``: a missing ``episteme`` or component, and a newer release."""
    import shutil
    from importlib.metadata import PackageNotFoundError, version

    from episteme.core.components import installed
    from episteme.hooks.update import INSTALL_HINT, update_notice

    notices = []
    if shutil.which("episteme") is None:
        notices.append(f"episteme no está en el PATH: instálalo con {INSTALL_HINT}")
    notices.extend(
        f"falta el componente {name}: episteme add {name}"
        for name in active
        if not installed(name)
    )
    try:
        notice = update_notice(version("episteme-cli"))
    except PackageNotFoundError:
        notice = ""
    return [*notices, notice] if notice else notices
