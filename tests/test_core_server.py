"""``core.server``: caller identity, error text, and the activity log of ``EpistemeServer``."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ValidationError

from episteme.core import server as srv
from episteme.core.activity import Activity
from episteme.core.errors import invalid

pytestmark = pytest.mark.anyio


def _context(name: str | None = None, meta: object = None) -> SimpleNamespace:
    params = SimpleNamespace(client_info=SimpleNamespace(name=name)) if name else None
    session = SimpleNamespace(client_params=params)
    return SimpleNamespace(request_context=SimpleNamespace(session=session, meta=meta))


def test_identity_without_context_is_empty() -> None:
    assert srv.caller_identity(None) == (None, None)


def test_identity_swallows_a_broken_context() -> None:
    assert srv.caller_identity(object()) == (None, None)  # type: ignore[arg-type]


def test_identity_reads_the_client_from_initialize() -> None:
    assert srv.caller_identity(_context("claude-code")) == ("claude-code", None)  # type: ignore[arg-type]


def test_identity_falls_back_to_meta_client_info() -> None:
    meta = {srv._CLIENT_INFO_KEY: {"name": "agy"}, srv._AGY_SESSION_KEY: "conv-1"}

    assert srv.caller_identity(_context(None, meta)) == ("agy", "conv-1")  # type: ignore[arg-type]


def test_identity_of_copilot_uses_the_env_session(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COPILOT_AGENT_SESSION_ID", "cop-7")

    assert srv.caller_identity(_context("copilot-cli")) == ("copilot-cli", "cop-7")  # type: ignore[arg-type]


def test_identity_of_copilot_without_env_has_no_session(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COPILOT_AGENT_SESSION_ID", raising=False)

    assert srv.caller_identity(_context("copilot-cli")) == ("copilot-cli", None)  # type: ignore[arg-type]


class _Model(BaseModel):
    count: int


def test_validation_message_names_the_field() -> None:
    with pytest.raises(ValidationError) as err:
        _Model(count="x")  # type: ignore[arg-type]

    text = srv._validation_message(err.value)

    assert text.startswith("invalid_argument: count: ")
    assert "tool schema" in text


def test_result_text_joins_text_blocks() -> None:
    blocks = [SimpleNamespace(text="a"), SimpleNamespace(), SimpleNamespace(text="b")]

    assert srv.result_text(SimpleNamespace(content=blocks)) == "ab"
    assert srv.result_text(object()) == ""


class _Server(srv.EpistemeServer):
    silent = False
    after: list[str]

    def _after_call(self, name: str, arguments: dict, text: str) -> None:
        self.after.append(name)

    def _silent_delivery(self, name: str, arguments: object, text: str) -> bool:
        return self.silent

    def _fallback_session(self) -> str | None:
        return "fallback"


def _server(vault: Path) -> _Server:
    server = _Server("test")
    server.after = []
    server.activity = Activity(vault, "memory")

    @server.tool()
    def echo(text: str) -> str:
        return f"echo {text}"

    @server.tool()
    def refuse() -> str:
        raise invalid("nope. Try again.")

    def crash() -> str:
        raise ToolFailureError("boom")

    server.tool()(crash)

    return server


class ToolFailureError(Exception):
    pass


def _close(server: _Server) -> None:
    activity = server.activity
    assert activity is not None
    activity.close()


def _rows(vault: Path) -> list[tuple]:
    conn = sqlite3.connect(vault / ".index" / "activity.db")
    try:
        return conn.execute("select tool, ok, session, chars, server from calls").fetchall()
    finally:
        conn.close()


async def test_call_tool_logs_a_success_with_the_fallback_session(vault: Path) -> None:
    server = _server(vault)

    await server.call_tool("echo", {"text": "hi"})
    _close(server)

    assert server.after == ["echo"]
    assert _rows(vault) == [("echo", 1, "fallback", len("echo hi"), "memory")]


async def test_call_tool_turns_an_episteme_error_into_an_error_result(vault: Path) -> None:
    server = _server(vault)

    result = await server.call_tool("refuse", {})
    _close(server)

    assert result.is_error
    assert srv.result_text(result) == "invalid_argument: nope. Try again."
    assert _rows(vault)[0][:2] == ("refuse", 0)


async def test_call_tool_turns_a_validation_error_into_an_error_result(vault: Path) -> None:
    server = _server(vault)

    result = await server.call_tool("echo", {"text": ["not", "a", "string"]})

    assert result.is_error
    assert "invalid_argument" in srv.result_text(result)


async def test_call_tool_reraises_other_failures(vault: Path) -> None:
    server = _server(vault)

    with pytest.raises(ToolError, match="crash"):
        await server.call_tool("crash", {})


async def test_a_silent_delivery_leaves_no_row(vault: Path) -> None:
    server = _server(vault)
    server.silent = True

    await server.call_tool("echo", {"text": "hi"})

    assert not (vault / ".index" / "activity.db").exists()


async def test_without_activity_nothing_is_logged(vault: Path) -> None:
    server = _server(vault)
    server.activity = None

    result = await server.call_tool("echo", {"text": "hi"})

    assert srv.result_text(result) == "echo hi"
    assert isinstance(server, MCPServer)
