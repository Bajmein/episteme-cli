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


def main(argv: list[str]) -> int:
    """Print the hook's JSON answer; the exit code is 0 unless a component asks for another."""
    raw = _read_stdin()
    try:
        options = _parse(argv)
        if options is None:
            print("{}")
            return 0
        return _answer(*options, _parse_input(raw))
    except Exception as exc:  # a broken hook must not stop the client
        print(f"episteme-hook: {type(exc).__name__}: {exc}", file=sys.stderr)
        print("{}")
        return 0


def _answer(client: str, event: str, args: list[str], data: dict[str, Any]) -> int:
    from episteme.hooks.render import printable, render

    out, notice, code = _run(client, event, args, data)
    if code:  # Claude reads stderr on a non-zero exit (2 wakes the model): the notice goes there
        if notice:
            print(printable(notice), file=sys.stderr)
        notice = ""
    print(render(client, out, notice))
    return code


def _read_stdin() -> str:
    try:
        return sys.stdin.read()
    except (OSError, ValueError, UnicodeDecodeError):
        return ""


def _parse(argv: list[str]) -> tuple[str, str, list[str]] | None:
    """``(client, event, args)`` of ``--client C [event] [flags]``; None without a client.

    Only the first positional is the event; every other word or flag goes to ``args`` (the
    dispatcher does not consume them, e.g. ``["--wait"]``, ``["--timeout", "10"]``).
    """
    client, event, extra = "", None, []
    args = iter(argv)
    for arg in args:
        flag, equals, value = arg.partition("=")
        if flag == "--client":
            client = value if equals else next(args, "")
        elif event is None and not arg.startswith("-"):
            event = arg
        else:
            extra.append(arg)
    return (client, event or "", extra) if client in CLIENTS else None


def _parse_input(raw: str) -> dict[str, Any]:
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def start_dir(client: str, data: dict[str, Any]) -> Path:
    """Where the client says the session is: Claude's ``cwd``, agy's first workspace, Copilot's
    project dir or cwd. Not yet the project root."""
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


def _run(
    client: str, event: str, args: list[str], data: dict[str, Any]
) -> tuple[dict[str, Any], str, int]:
    """The answer for the client, the line for the person and the exit code."""
    from episteme.core.project_config import find_project_root, trusted_config
    from episteme.hooks.clients import is_startup, session_id
    from episteme.hooks.render import output

    vault = vault_dir()
    start = start_dir(client, data)
    root = find_project_root(start, exclude_vault=vault)
    config = trusted_config(vault, root) if root else None
    active = config.components if config else ()
    tables = config.tables if config else {}
    event = str(data.get("hook_event_name") or data.get("hookEventName") or event)
    payload = {
        "client": client,
        "event": event,
        "input": data,
        "project_dir": str(root or start),
        "args": args,
        "session_id": session_id(client, data),
    }
    results = [_call(name, payload) for name in _hooked(_with_hooks(active, tables))]
    contexts, notices = _texts(results)
    if is_startup(client, event, data):
        notices.extend(_startup_notices(active))
    out = _merge(output(client, event, "\n\n".join(contexts)), _responses(results))
    return out, "\n".join(notices), max([0, *_codes(results)])


def _with_hooks(active: tuple[str, ...], tables: dict[str, dict]) -> tuple[str, ...]:
    """``active`` without the components whose table says ``hooks = false``."""
    return tuple(name for name in active if tables.get(name, {}).get("hooks") is not False)


def _hooked(active: tuple[str, ...]) -> list[str]:
    """The active components that registered a hook, in name order. The names come from the
    entry points, not from the trust file's bytes."""
    from episteme.core.components import HOOKS, names

    return [name for name in names(HOOKS) if name in active]


def _texts(results: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """The ``context`` and ``notice`` strings of the results."""
    contexts: list[str] = []
    notices: list[str] = []
    for result in results:
        for key, into in (("context", contexts), ("notice", notices)):
            value = result.get(key)
            if isinstance(value, str) and value.strip():
                into.append(value)
    return contexts, notices


def _responses(results: list[dict[str, Any]]) -> dict[str, Any]:
    """The ``response`` dicts merged shallowly; the first component wins a repeated key."""
    merged: dict[str, Any] = {}
    for result in results:
        response = result.get("response")
        for key, value in (response.items() if isinstance(response, dict) else ()):
            if key in merged:
                print(f"episteme-hook: response key {key!r} given twice", file=sys.stderr)
            else:
                merged[key] = value
    return merged


def _merge(out: dict[str, Any], response: dict[str, Any]) -> dict[str, Any]:
    """``response`` over the generated ``out``: dicts merge one level (``response`` wins inside),
    lists concatenate, any other clash is won by ``response`` with a line on stderr."""
    merged = dict(out)
    for key, value in response.items():
        merged[key] = _combine(key, merged[key], value) if key in merged else value
    return merged


def _combine(key: str, ours: Any, theirs: Any) -> Any:
    if isinstance(ours, dict) and isinstance(theirs, dict):
        return {**ours, **theirs}
    if isinstance(ours, list) and isinstance(theirs, list):
        return [*ours, *theirs]
    print(f"episteme-hook: response key {key!r} replaces the generated one", file=sys.stderr)
    return theirs


def _codes(results: list[dict[str, Any]]) -> list[int]:
    return [
        code
        for result in results
        if isinstance(code := result.get("exit_code"), int) and not isinstance(code, bool)
    ]


def _call(name: str, payload: dict[str, Any]) -> dict[str, Any]:
    """``handle(payload)`` of component ``name``; ``{}`` when it has none, fails or says nothing.

    There is no timeout: a component that waits (the messages waiter) blocks inside ``handle``.
    """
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
    from episteme.core.project_config import COMPONENTS, PLUGIN_ONLY
    from episteme.hooks.update import install_hint, latest_tag, update_notice

    notices = []
    if shutil.which("episteme") is None:
        try:
            tag = latest_tag()  # cached: the notice below asks the same
        except OSError:
            tag = None
        notices.append(f"episteme no está en el PATH: instálalo con {install_hint(tag)}")
    notices.extend(
        f"falta el componente {name}: episteme add {name}"
        for name in COMPONENTS  # known names, not the trust file's bytes
        # a plugin-only component has no package to miss
        if name not in PLUGIN_ONLY and name in active and not installed(name)
    )
    try:
        notice = update_notice(version("episteme-cli"))
    except PackageNotFoundError:
        notice = ""
    return [*notices, notice] if notice else notices
