"""``core.reading`` with the ``docs`` profile: no memory filters and no memory wording."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest
from mcp.server.mcpserver import MCPServer

from episteme.core import reading
from episteme.core.engine import Engine
from episteme.core.server import result_text

pytestmark = pytest.mark.anyio

NO_MEMORIES = "Nothing matches in the docs."


def _texts(value: object) -> list[str]:
    """Every ``description`` and ``title`` string in a tool definition."""
    if isinstance(value, dict):
        children = list(value.values())
        return _own_texts(value) + [t for child in children for t in _texts(child)]
    if isinstance(value, list):
        return [t for child in value for t in _texts(child)]
    return []


def _own_texts(node: dict) -> list[str]:
    keys = ("description", "title")
    return [node[k] for k in keys if isinstance(node.get(k), str)]


async def _tools(vault: Path, profile: str) -> dict:
    server = MCPServer("test")
    reading.register(server, Engine(vault), profile=profile)  # type: ignore[invalid-argument-type]
    return {t.name: t for t in await server.list_tools()}


async def test_docs_profile_hides_memory_filters_and_wording(vault: Path) -> None:
    tools = await _tools(vault, "docs")

    assert set(tools) == {"search", "read"}
    props = tools["search"].input_schema["properties"]
    assert not {"priority_min", "valid", "project"} & set(props)
    for tool in tools.values():
        schema = tool.input_schema
        texts = [tool.description or "", *_texts(schema)]
        for text in texts:
            assert "memor" not in text.lower() and "remember" not in text.lower(), text
        assert tool.annotations.read_only_hint is True


async def test_docs_search_does_not_name_the_project_filter(vault: Path) -> None:
    schema = (await _tools(vault, "docs"))["search"].input_schema

    assert not [text for text in _texts(schema) if "project" in text.lower()]


async def test_memory_profile_keeps_every_filter(vault: Path) -> None:
    props = (await _tools(vault, "memory"))["search"].input_schema["properties"]

    assert {"priority_min", "valid", "project"} <= set(props)


async def test_docs_search_runs_and_honours_the_engine_hint(vault: Path) -> None:
    server = MCPServer("test")
    engine = Engine(vault, no_match_hint=NO_MEMORIES)
    reading.register(server, engine, profile="docs")
    result = await server.call_tool("search", {"query": "zzzxyzzy"})
    data = json.loads(result_text(result))

    assert data["hints"] == [NO_MEMORIES]


def test_core_reading_imports_only_core() -> None:
    tree = ast.parse(Path(reading.__file__).read_text(encoding="utf-8"))
    modules = [
        n.module or ""
        for n in ast.walk(tree)
        if isinstance(n, ast.ImportFrom) and n.module and n.module.startswith("episteme")
    ]

    assert modules and all(m.startswith("episteme.core") for m in modules)
