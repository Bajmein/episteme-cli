"""agy: ``.agents/mcp_config.json`` (one server per component) and ``.agents/hooks.json`` (one
``episteme`` entry, which ``episteme hook`` fans out to every active component)."""

from __future__ import annotations

from typing import Any

from episteme.clients.applied import Applied
from episteme.clients.jsonfile import Whole

MCP_FILE = ".agents/mcp_config.json"
HOOKS_FILE = ".agents/hooks.json"
_EVENTS = (("SessionStart", 30), ("PreInvocation", 30), ("Stop", 900))
# agy hides a server's tools behind a search unless they are eager: the ones the agent has to see
# from its first message, by component.
_EAGER = {
    "memory": ("context", "search", "read", "remember", "revise"),
    "messages": ("messages",),
}


def hooks_fragment() -> dict[str, Any]:
    hooks = {
        event: [{"type": "command", "command": f"episteme hook --client agy {event}", "timeout": t}]
        for event, t in _EVENTS
    }
    return {"episteme": Whole(hooks)}


def mcp_fragment(component: str, project: str) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "command": "episteme", "args": ["serve", component, "--project", project]
    }
    if eager := _EAGER.get(component):
        entry["tools"] = {tool: {"eager": True} for tool in eager}
    return {"mcpServers": {f"episteme-{component}": Whole(entry)}}


def activate(applied: Applied, component: str, project: str) -> None:
    applied.apply(MCP_FILE, component, mcp_fragment(component, project))
    applied.apply(HOOKS_FILE, "base", hooks_fragment())


def deactivate(applied: Applied, component: str) -> None:
    applied.revert(MCP_FILE, component)


def revert_base(applied: Applied) -> None:
    applied.revert(HOOKS_FILE, "base")
