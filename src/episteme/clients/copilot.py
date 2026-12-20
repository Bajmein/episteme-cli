"""Copilot CLI: ``.github/mcp.json`` (one server per component) and ``.github/hooks/episteme.json``
(one entry, which ``episteme hook`` fans out to every active component)."""

from __future__ import annotations

from typing import Any

from episteme.clients.applied import Applied
from episteme.clients.jsonfile import Whole

MCP_FILE = ".github/mcp.json"
HOOKS_FILE = ".github/hooks/episteme.json"
_EVENTS = ("sessionStart", "userPromptSubmitted", "postToolUse", "agentStop", "sessionEnd")


def hooks_fragment() -> dict[str, Any]:
    hooks = {
        event: [
            {"type": "command", "bash": f"episteme hook --client copilot {event}", "timeoutSec": 30}
        ]
        for event in _EVENTS
    }
    return {"version": 1, "hooks": Whole(hooks)}


def mcp_fragment(component: str, project: str) -> dict[str, Any]:
    entry = {
        "type": "local",
        "command": "episteme",
        "args": ["serve", component, "--project", project],
        "tools": ["*"],
    }
    return {"mcpServers": {f"episteme-{component}": Whole(entry)}}


def activate(applied: Applied, component: str, project: str) -> None:
    applied.apply(MCP_FILE, component, mcp_fragment(component, project))
    applied.apply(HOOKS_FILE, "base", hooks_fragment())


def deactivate(applied: Applied, component: str) -> None:
    applied.revert(MCP_FILE, component)


def revert_base(applied: Applied) -> None:
    applied.revert(HOOKS_FILE, "base")
