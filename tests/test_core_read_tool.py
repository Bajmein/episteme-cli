"""The ``read`` tool of ``core.reading``: argument checks, many notes and links."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from episteme.core import reading
from episteme.core.engine import Engine
from episteme.core.server import result_text

pytestmark = pytest.mark.anyio

NOTE = "docs/claude-code/commands.md"
OTHER = "docs/claude-code/costs.md"


async def _read(vault: Path, **args: object) -> dict:
    server = MCPServer("test")
    reading.register(server, Engine(vault), profile="docs")
    return json.loads(result_text(await server.call_tool("read", args)))


async def _refused(vault: Path, **args: object) -> str:
    server = MCPServer("test")
    reading.register(server, Engine(vault), profile="docs")
    with pytest.raises(ToolError) as caught:
        await server.call_tool("read", args)
    return str(caught.value)


async def test_one_note_returns_its_path_and_body(vault: Path) -> None:
    data = await _read(vault, note=NOTE)

    assert data["path"] == NOTE
    assert data["content"]


async def test_several_notes_come_in_one_call(vault: Path) -> None:
    data = await _read(vault, notes=[NOTE, OTHER], content=False)

    assert [n["path"] for n in data["notes"]] == [NOTE, OTHER]


async def test_links_are_added_to_a_single_note(vault: Path) -> None:
    data = await _read(vault, note=NOTE, links="both")

    assert data["links"]["path"] == NOTE


@pytest.mark.parametrize(
    ("args", "words"),
    [
        ({}, "pass note"),
        ({"note": NOTE, "notes": [OTHER]}, "not both"),
        ({"note": NOTE, "depth": 2}, "depth needs links"),
        ({"notes": [NOTE], "links": "out"}, "links works with one note"),
    ],
)
async def test_bad_argument_combinations_are_refused(vault: Path, args: dict, words: str) -> None:
    assert words in await _refused(vault, **args)
