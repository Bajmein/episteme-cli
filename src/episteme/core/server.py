"""Server base shared by the episteme servers: caller identity and the activity log."""

from __future__ import annotations

import os
import time
from typing import Any, NamedTuple

from mcp.server.mcpserver import Context, MCPServer

from episteme.core.activity import Activity

_CLIENT_INFO_KEY = "io.modelcontextprotocol/clientInfo"
_AGY_SESSION_KEY = "antigravity.google/root_conversation_id"
_COPILOT_CLIENT = "copilot-cli"  # Copilot CLI's client name; the server only runs on stdio
_COPILOT_SESSION_ENV = "COPILOT_AGENT_SESSION_ID"


def _meta_text(meta: Any, key: str) -> str | None:
    value = meta.get(key) if isinstance(meta, dict) else None
    return value if isinstance(value, str) and value else None


def _client_name(request: Any, meta: Any) -> str | None:
    """The client name from ``initialize``, else from the request's ``_meta`` clientInfo."""
    params = getattr(getattr(request, "session", None), "client_params", None)
    name = getattr(getattr(params, "client_info", None), "name", None)
    if isinstance(name, str) and name:
        return name
    info = meta.get(_CLIENT_INFO_KEY) if isinstance(meta, dict) else None
    return _meta_text(info, "name")


def _caller_session(name: str | None, meta: Any) -> str | None:
    """agy's ``_meta`` conversation id, or Copilot CLI's session id from this process's env.

    Copilot CLI passes no id in ``_meta``; it starts each stdio server with
    ``COPILOT_AGENT_SESSION_ID``, the ``sessionId`` its hooks get (renewed with ``/new``).
    """
    if name == _COPILOT_CLIENT:
        return os.environ.get(_COPILOT_SESSION_ENV) or None
    return _meta_text(meta, _AGY_SESSION_KEY)


def caller_identity(context: Context | None) -> tuple[str | None, str | None]:
    """``(client, session)`` from the request context; ``(None, None)`` when there is none."""
    try:
        request = context.request_context if context is not None else None
        meta = getattr(request, "meta", None)
        name = _client_name(request, meta)
        return name, _caller_session(name, meta)
    # Best-effort: logging never breaks a tool call.
    except Exception:  # nosec B110
        return None, None


def _silent_delivery(name: str, arguments: Any, text: str) -> bool:
    """A ``context(mode="messages")`` call that returned nothing: hooks fire it on every step."""
    return name == "context" and arguments.get("mode") == "messages" and not text


class Outcome(NamedTuple):
    """How a tool call went: when it started, whether it succeeded and who called it."""

    start: float
    ok: bool
    caller: tuple[str | None, str | None] = (None, None)


class EpistemeServer(MCPServer):
    """MCPServer that logs each tool call to ``activity`` with the caller's client and session."""

    activity: Activity | None = None

    def _fallback_session(self) -> str | None:
        """The session id to log when the call carries none; servers override it."""
        return None

    def _log(self, name: str, arguments: Any, text: str, outcome: Outcome) -> None:
        if self.activity is not None and not _silent_delivery(name, arguments, text):
            ms = round((time.perf_counter() - outcome.start) * 1000)
            client, session = outcome.caller
            # Agent calls may carry no session id; the server decides what stands in for it.
            session = session or self._fallback_session()
            self.activity.record(
                name, arguments, text, ms, outcome.ok, client=client, session=session
            )
