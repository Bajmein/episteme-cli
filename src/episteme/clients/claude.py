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
from pathlib import Path
from typing import Any

from episteme.clients.applied import Applied
from episteme.clients.jsonfile import JsonFile, Whole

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
            "Write(~/.episteme/**)",
            "Bash(obsidian *)",
        ],
        "ask": ["Bash(episteme config *)", "Bash(episteme index *)"],
    }
}


class ClaudeError(Exception):
    """``claude`` failed, or its plugin is not where it should be."""


def plugin_id(component: str) -> str:
    return f"episteme-{component}@{MARKETPLACE}"


def run(args: list[str], root: Path) -> str:
    """``claude <args>`` in the project folder (a local-scope plugin belongs to it); its stdout."""
    try:
        # claude from PATH, without a shell and with arguments this module builds
        done = subprocess.run(  # nosec B603 B607
            ["claude", *args], cwd=root, capture_output=True, text=True, check=False
        )
    except OSError as exc:
        raise ClaudeError(f"cannot run claude: {exc}") from exc
    if done.returncode != 0:
        why = done.stderr.strip() or done.stdout.strip()
        raise ClaudeError(f"`claude {' '.join(args)}` failed: {why}")
    return done.stdout


def ensure_marketplace(root: Path) -> None:
    """Add the ``episteme`` marketplace unless Claude Code already has one with that name (a
    test or a local copy is put there beforehand)."""
    listed = json.loads(run(["plugin", "marketplace", "list", "--json"], root) or "[]")
    if not any(item.get("name") == MARKETPLACE for item in listed):
        run(["plugin", "marketplace", "add", MARKETPLACE_SOURCE], root)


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


def plugin_path(component: str, root: Path) -> Path:
    """The folder Claude Code installed ``episteme-<c>`` into (this project's, if local)."""
    try:
        data = json.loads((config_dir() / "plugins" / "installed_plugins.json").read_text("utf-8"))
        entries = data["plugins"][plugin_id(component)]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ClaudeError(f"{plugin_id(component)} is not an installed plugin.") from exc
    mine = [e for e in entries if e.get("projectPath") in (None, str(root))]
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
    for ``agentic``, which has no package)."""
    has_package = component != "agentic"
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
