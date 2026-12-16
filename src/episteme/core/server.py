"""Server base shared by the episteme servers: caller identity, error formatting and the
activity log."""

from __future__ import annotations

import os
import time
from typing import Any, NamedTuple

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent
from pydantic import ValidationError

from episteme.core.activity import Activity
from episteme.core.args import CALLER, CLIENT
from episteme.core.errors import INVALID_ARGUMENT, EpistemeError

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
    return (
        name == "context"
        and isinstance(arguments, dict)
        and arguments.get("mode") == "messages"
        and not text
    )


def _validation_message(exc: ValidationError) -> str:
    parts = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err["loc"]) or "arguments"
        parts.append(f"{loc}: {err['msg']}")
    return (
        f"{INVALID_ARGUMENT}: {'; '.join(parts)}. "
        "Check the parameter names and types in the tool schema."
    )


def _error_text(exc: ToolError) -> str | None:
    """The message for a tool error caused by episteme or validation, else None."""
    cause = exc.__cause__
    if isinstance(cause, EpistemeError):
        return str(cause)
    if isinstance(cause, ValidationError):
        return _validation_message(cause)
    return None


def result_text(result: Any) -> str:
    """The concatenated text blocks of a tool result."""
    return "".join(getattr(b, "text", "") for b in getattr(result, "content", None) or [])


class Outcome(NamedTuple):
    """How a tool call went: when it started, whether it succeeded and who called it."""

    start: float
    ok: bool
    caller: tuple[str | None, str | None] = (None, None)


class EpistemeServer(MCPServer):
    """MCPServer that answers episteme and validation errors as ``is_error`` results and logs
    each tool call to ``activity`` with the caller's client and session."""

    activity: Activity | None = None

    async def call_tool(
        self, name: str, arguments: dict[str, Any], context: Context | None = None
    ) -> Any:
        start = time.perf_counter()
        caller = caller_identity(context)
        try:
            client_token = CLIENT.set(caller[0])
            caller_token = CALLER.set(caller)
            try:
                result = await super().call_tool(name, arguments, context)
            finally:
                CLIENT.reset(client_token)
                CALLER.reset(caller_token)
        except ToolError as exc:
            text = _error_text(exc)
            if text is None:
                raise
            self._log(name, arguments, text, Outcome(start, False, caller))
            return CallToolResult(content=[TextContent(type="text", text=text)], is_error=True)
        text = result_text(result)
        self._after_call(name, arguments, text)
        self._log(name, arguments, text, Outcome(start, True, caller))
        return result

    def _after_call(self, name: str, arguments: dict[str, Any], text: str) -> None:
        """Runs after each successful call, before it is logged; servers override it."""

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
