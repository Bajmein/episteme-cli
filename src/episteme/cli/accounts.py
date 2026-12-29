"""The Claude Code accounts ``episteme update`` brings up: the current one and ``[claude]
config_dirs`` (M5.9)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from episteme.clients import claude

# the credentials a launcher may export: another account must not inherit them
CREDENTIALS = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")


@dataclass
class Account:
    """One account folder: the environment ``claude`` runs with there (None: ours), the plugins
    it has installed, or why they could not be read."""

    path: Path
    env: dict[str, str] | None
    uses: list[tuple[Path, str, str]] = field(default_factory=list)
    error: str = ""
    tag: str = ""  # starts each line of output: empty when there is no list of accounts


def _key(path: Path) -> str:
    return os.path.normcase(os.path.realpath(path))


def ordered(listed: tuple[Path, ...]) -> list[Path]:
    """The current account first (``resync`` merges the template of its plugin), then the
    listed ones, none twice."""
    seen: dict[str, Path] = {}
    for path in (claude.config_dir(), *listed):
        seen.setdefault(_key(path), path)
    return list(seen.values())


def environment(path: Path, current: Path) -> dict[str, str] | None:
    """What ``claude`` inherits for ``path``: our environment as it is for the current account;
    for another, without credentials and pointing at it (the default account keeps its
    ``.claude.json`` in ``$HOME``, so it is the absence of ``CLAUDE_CONFIG_DIR``)."""
    if _key(path) == _key(current):
        return None
    env = {k: v for k, v in os.environ.items() if k not in CREDENTIALS}
    if _key(path) == _key(Path.home() / ".claude"):
        env.pop("CLAUDE_CONFIG_DIR", None)
    else:
        env["CLAUDE_CONFIG_DIR"] = str(path)
    return env


def _use(path: Path, pid: str, entry: dict) -> tuple[Path, str, str] | None:
    """``(project, component, scope)`` of one install, None when its project is gone or cannot
    be entered (``claude`` runs from it). A user-scope one has no project: ``claude`` runs from
    the account folder."""
    scope = entry["scope"]
    component = pid.partition("@")[0].removeprefix("episteme-")
    if scope == "user":
        return path, component, scope
    raw = entry.get("projectPath")
    usable = raw and Path(raw).is_dir() and os.access(raw, os.X_OK)
    return (Path(raw), component, scope) if usable else None


def _installed(file: Path) -> dict:
    """The ``plugins`` of ``installed_plugins.json``; empty without the file."""
    try:
        return json.loads(file.read_text(encoding="utf-8"))["plugins"]
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"cannot read {file}: {exc}") from exc


def _is_ours(pid: str) -> bool:
    return pid.startswith("episteme-") and pid.endswith(f"@{claude.MARKETPLACE}")


def read_uses(path: Path) -> list[tuple[Path, str, str]]:
    """The ``*@episteme`` plugins in ``<path>/plugins/installed_plugins.json``; ValueError when
    the folder or the file is not usable."""
    if not path.is_dir():
        raise ValueError("the folder does not exist")
    plugins = _installed(path / "plugins" / "installed_plugins.json")
    try:
        found = [
            _use(path, pid, entry)
            for pid, entries in plugins.items()
            if _is_ours(pid)
            for entry in entries
        ]
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"unexpected content in installed_plugins.json: {exc}") from exc
    return [use for use in found if use is not None]


def load(listed: tuple[Path, ...]) -> list[Account]:
    """Every account to bring up, the current one first."""
    paths = ordered(listed)
    accounts = []
    for path in paths:
        account = Account(path, environment(path, paths[0]), tag=f"[{path}] ")
        try:
            account.uses = read_uses(path)
        except ValueError as exc:
            account.error = str(exc)
        accounts.append(account)
    return accounts
