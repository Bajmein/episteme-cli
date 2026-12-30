"""Claude Code: ``.mcp.json``, ``.claude/settings.local.json`` and the ``episteme-<c>`` plugin.

The settings come from two owners: the CLI's ``base`` block and the template each module ships in
its plugin (``skills/<c>/settings.json`` inside the installed plugin, found through Claude Code's
own ``plugins/installed_plugins.json``). The plugin is installed first (it also writes the
settings file), then the settings are merged in.
"""

from __future__ import annotations

import json
import os
import subprocess  # nosec B404
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from episteme.clients.applied import Applied
from episteme.clients.jsonfile import JsonFile, Whole

if TYPE_CHECKING:
    from collections.abc import Mapping

MCP_FILE = ".mcp.json"
SETTINGS_FILE = ".claude/settings.local.json"
PROJECT_SETTINGS_FILE = ".claude/settings.json"
MARKETPLACE = "episteme"
MARKETPLACE_SOURCE = "Bajmein/episteme-marketplace"
BASE = {
    "permissions": {
        "deny": [
            "Read(~/.episteme/**)",
            "Edit(~/.episteme/**)",
            "Bash(obsidian *)",
        ],
        "ask": ["Bash(episteme config *)", "Bash(episteme index *)"],
    }
}


SAID_LIMIT = 300  # characters of what ``claude`` said that are shown


def _joins(char: str) -> bool:
    """Whether ``char`` belongs to the character before it: a combining mark, a variation
    selector, an emoji skin tone or a Hangul vowel or final jamo. (A ZWJ never gets here: ``said``
    drops it with the other format characters.) Not the whole ``Sk`` category: it holds ``^``."""
    code = ord(char)
    extender = 0x1160 <= code <= 0x11FF or 0xD7B0 <= code <= 0xD7FF or 0x1F3FB <= code <= 0x1F3FF
    return extender or unicodedata.category(char) in ("Mn", "Mc", "Me")


def _splits_flag(words: str, end: int) -> bool:
    """Whether cutting at ``end`` leaves half of a pair of regional indicators (a flag)."""
    def indicator(char: str) -> bool:
        return 0x1F1E6 <= ord(char) <= 0x1F1FF

    if not indicator(words[end]):
        return False
    before = end
    while before > 0 and indicator(words[before - 1]):
        before -= 1
    return (end - before) % 2 == 1


def said(text: str) -> str:
    """``text`` on one line, without control characters (an ESC would drive the terminal) and cut
    at ``SAID_LIMIT`` without splitting a character from its marks or a flag."""
    clean = "".join(c for c in text if c.isspace() or c.isprintable())
    words = " ".join(clean.split())
    if len(words) <= SAID_LIMIT:
        return words
    end = SAID_LIMIT - 1
    while end > 0 and (_joins(words[end]) or _splits_flag(words, end)):
        end -= 1
    return words[:end] + "\u2026"


class ClaudeError(Exception):
    """``claude`` failed, or its plugin is not where it should be."""


def plugin_id(component: str) -> str:
    return f"episteme-{component}@{MARKETPLACE}"


def run(
    args: list[str], root: Path, env: Mapping[str, str] | None = None, *, both: bool = False
) -> str:
    """``claude <args>`` in the project folder (a local-scope plugin belongs to it); its stdout,
    and its stderr after it with ``both``. ``env`` is the whole environment of the child
    (another account's); None inherits ours.
    Read as UTF-8, what ``claude`` writes, not in the locale's code page (cp1252 on Windows)."""
    try:
        # claude from PATH, without a shell and with arguments this module builds
        done = subprocess.run(  # nosec B603 B607
            ["claude", *args],
            cwd=root,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            env=env,
        )
    except OSError as exc:
        raise ClaudeError(f"cannot run claude: {exc}") from exc
    if done.returncode != 0:
        why = said(done.stderr) or said(done.stdout)
        raise ClaudeError(f"`claude {' '.join(args)}` failed: {why}")
    return "\n".join(filter(None, (done.stdout, done.stderr))) if both else done.stdout


def ensure_marketplace(root: Path) -> None:
    """Add the ``episteme`` marketplace unless Claude Code already has one with that name (a
    test or a local copy is put there beforehand)."""
    listed = json.loads(run(["plugin", "marketplace", "list", "--json"], root) or "[]")
    if not any(item.get("name") == MARKETPLACE for item in listed):
        run(["plugin", "marketplace", "add", MARKETPLACE_SOURCE], root)


def _catalog_refs(path: Path) -> dict[str, str]:
    """``{plugin name: source.ref}`` of a ``marketplace.json``."""
    try:
        plugins = json.loads(path.read_text(encoding="utf-8"))["plugins"]
        return {
            p["name"]: p["source"]["ref"]
            for p in plugins
            if isinstance(p.get("source"), dict) and "ref" in p["source"]
        }
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ClaudeError(f"cannot read the catalog {path}: {exc}") from exc


def marketplace_place(root: Path, env: Mapping[str, str] | None = None) -> Path | None:
    """Where Claude Code keeps the ``episteme`` marketplace (a local one may not be under the
    config folder); None when this account has not added it."""
    listed = json.loads(run(["plugin", "marketplace", "list", "--json"], root, env) or "[]")
    place = next((i.get("installLocation") for i in listed if i.get("name") == MARKETPLACE), None)
    return Path(place) if place else None


def catalog_versions(root: Path, env: Mapping[str, str] | None = None) -> dict[str, str]:
    """``{plugin id: version}`` the ``episteme`` catalog pins (the ``v`` off its ``source.ref``)."""
    place = marketplace_place(root, env)
    if place is None:
        raise ClaudeError(f"the {MARKETPLACE} marketplace is not added.")
    refs = _catalog_refs(place / ".claude-plugin" / "marketplace.json")
    return {f"{name}@{MARKETPLACE}": ref.removeprefix("v") for name, ref in refs.items()}


@dataclass(frozen=True)
class Outdated:
    """An installed plugin whose version is not the catalog's."""

    id: str
    scope: str
    root: Path  # the project it was installed for: ``plugin update`` runs from there
    have: str
    want: str


def _is_install(entry: dict[str, Any], pid: str, scope: str, project: Path) -> bool:
    """``entry`` of ``plugin list`` is ``pid`` at ``scope`` (for ``project``, but a user-scope one
    belongs to none)."""
    if entry.get("id") != pid or entry.get("scope") != scope:
        return False
    return scope == "user" or Path(entry.get("projectPath", "")) == project


def outdated(
    uses: list[tuple[Path, str, str]], root: Path, env: Mapping[str, str] | None = None
) -> list[Outdated]:
    """Of ``(project, component, scope)``, the plugins not at the catalog's version. A user-scope
    plugin is one install for every project, so it is listed once."""
    want = catalog_versions(root, env)
    installed = json.loads(run(["plugin", "list", "--json"], root, env) or "[]")
    found: dict[tuple[str, str, str], Outdated] = {}
    for project, component, scope in uses:
        pid = plugin_id(component)
        entry = next((e for e in installed if _is_install(e, pid, scope, project)), None)
        # not installed, at the catalog's version, or not in the catalog: nothing to do
        if entry is None or entry.get("version") == want.get(pid, entry.get("version")):
            continue
        # ``plugin update`` runs from the folder as Claude Code wrote it: the registry's may
        # differ in case (lower on Windows), and Claude Code then misses its local install
        where = project if scope == "user" else Path(entry.get("projectPath", ""))
        key = (pid, scope, "" if scope == "user" else str(where))
        found.setdefault(key, Outdated(pid, scope, where, str(entry.get("version")), want[pid]))
    return list(found.values())


def versions(
    items: list[Outdated], root: Path, env: Mapping[str, str] | None = None
) -> dict[Outdated, str]:
    """The version each of ``items`` has now (one ``plugin list``)."""
    installed = json.loads(run(["plugin", "list", "--json"], root, env) or "[]")
    found = {}
    for item in items:
        entry = next((e for e in installed if _is_install(e, item.id, item.scope, item.root)), {})
        found[item] = str(entry.get("version"))
    return found


def update_marketplace(root: Path, env: Mapping[str, str] | None = None) -> None:
    run(["plugin", "marketplace", "update", MARKETPLACE], root, env)


def update_plugin(item: Outdated, env: Mapping[str, str] | None = None) -> str:
    """What ``claude plugin update`` printed, stderr too: a version that stays put is reported
    with it."""
    return run(["plugin", "update", item.id, "--scope", item.scope], item.root, env, both=True)


def settings_file(scope: str) -> str:
    """The file Claude Code writes ``enabledPlugins`` to for ``--scope``."""
    return PROJECT_SETTINGS_FILE if scope == "project" else SETTINGS_FILE


def mcp_fragment(component: str, project: str) -> dict[str, Any]:
    entry = {
        "type": "stdio",
        "command": "episteme",
        "args": ["serve", component, "--project", project],
    }
    return {"mcpServers": {f"episteme-{component}": Whole(entry)}}


def config_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def _is_here(project_path: object, root: Path) -> bool:
    """A registry entry without a project, or whose project is ``root`` (as paths: on Windows
    the spelling may differ in case). A project that is not text is someone else's."""
    if project_path is None:
        return True
    return isinstance(project_path, str) and Path(project_path) == root


def plugin_path(component: str, root: Path) -> Path:
    """The folder Claude Code installed ``episteme-<c>`` into (this project's, if local)."""
    try:
        data = json.loads((config_dir() / "plugins" / "installed_plugins.json").read_text("utf-8"))
        entries = data["plugins"][plugin_id(component)]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ClaudeError(f"{plugin_id(component)} is not an installed plugin.") from exc
    mine = [e for e in entries if _is_here(e.get("projectPath"), root)]
    if not mine:
        raise ClaudeError(f"{plugin_id(component)} is not installed for {root}.")
    return Path(mine[-1]["installPath"])


def template(component: str, root: Path) -> dict[str, Any]:
    """The module plugin's ``skills/<c>/settings.json``; ``{}`` when it has none."""
    path = plugin_path(component, root) / "skills" / component / "settings.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise ClaudeError(f"cannot read {path}: {exc}") from exc
    return data if isinstance(data, dict) else {}


def _hold_plugin(applied: Applied, component: str, scope: str, before: JsonFile) -> None:
    """Register the file ``claude plugin install`` writes (``enabledPlugins``), as it was
    before, so ``remove`` can leave it that way."""
    applied.apply(settings_file(scope), f"plugin:{component}", {}, before)


def activate(applied: Applied, component: str, project: str, scope: str) -> None:
    """Install the plugin, then write the base block, the module's settings and its MCP (not
    for the plugin-only components, which have no package)."""
    from episteme.core.project_config import PLUGIN_ONLY

    has_package = component not in PLUGIN_ONLY
    root = applied.root
    before = JsonFile(root / settings_file(scope))
    ensure_marketplace(root)
    run(["plugin", "install", plugin_id(component), "--scope", scope], root)
    _hold_plugin(applied, component, scope, before)
    applied.scopes[component] = scope  # from here on `remove` must uninstall it
    fragment = template(component, root)
    if has_package:
        fragment = {**fragment, "enabledMcpjsonServers": [f"episteme-{component}"]}
        applied.apply(MCP_FILE, component, mcp_fragment(component, project))
    applied.apply(SETTINGS_FILE, "base", BASE)
    applied.apply(SETTINGS_FILE, component, fragment)


def deactivate(applied: Applied, component: str) -> None:
    """Uninstall the plugin and take out what ``activate`` wrote (not the base block)."""
    scope = applied.scopes.get(component, "local")
    run(["plugin", "uninstall", plugin_id(component), "--scope", scope], applied.root)
    applied.revert(MCP_FILE, component)
    applied.revert(SETTINGS_FILE, component)
    applied.revert(settings_file(scope), f"plugin:{component}")
    applied.scopes.pop(component, None)  # only now: a failed step above is retried by `remove`


def revert_base(applied: Applied) -> None:
    applied.revert(SETTINGS_FILE, "base")
