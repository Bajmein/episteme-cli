"""Back-compat (M4.4): ``episteme-memory==0.42.0`` serves a vault the new servers already used.

The three new servers (memory, docs, messages) write to a scratch vault: notes, a ``docs/`` zone,
the module tables of ``episteme.toml``, ``trust.json`` and the per-component indexes. Then 0.42.0,
installed apart from PyPI, starts on it, welcomes, searches, reads, and its ``review`` does not
flag the new notes. The module repos are private until M5.1: set ``EPISTEME_MODULE_REPOS`` to a
folder with clones of ``episteme-memory``, ``episteme-docs`` and ``episteme-messages``; without
it, without ``uv`` or without PyPI the test is skipped.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import CallToolResult, TextContent

ROOT = Path(__file__).resolve().parents[1]
REPOS = os.environ.get("EPISTEME_MODULE_REPOS")
pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(shutil.which("uv") is None, reason="uv is not installed"),
    pytest.mark.skipif(REPOS is None, reason="EPISTEME_MODULE_REPOS is not set"),
]
EXE = "episteme.exe" if sys.platform == "win32" else "episteme"
TITLE = "Compat note written by the new servers"
TABLES = """
[zones."docs/claude-code"]
mode = "docs"

[session]
extract = true

[plans]
archive_days = 7

[recall]
groups = [["demo", "other"]]

[messages]
enabled = true
projects = ["demo"]
"""


def uv_tool(base: Path, name: str, env: dict[str, str], *args: str) -> Path:
    """``uv tool install`` into ``base/name`` and return its ``episteme`` binary."""
    tool_env = {**env, "UV_TOOL_DIR": str(base / name / "tools"),
                "UV_TOOL_BIN_DIR": str(base / name / "bin")}  # fmt: skip
    done = subprocess.run(
        ["uv", "tool", "install", *args], env=tool_env, cwd=base, capture_output=True,
        text=True, check=False, timeout=600,
    )  # fmt: skip
    if done.returncode != 0:
        pytest.skip(f"cannot install {name}: {done.stderr[-300:]}")
    return base / name / "bin" / EXE


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> dict:
    base = tmp_path_factory.mktemp("compat")
    home = base / "home"
    (base / "project" / ".git").mkdir(parents=True)
    home.mkdir()
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home)}
    env.pop("EPISTEME_VAULT", None)
    repos = Path(str(REPOS))
    modules = [f"--with={repos / f'episteme-{c}'}" for c in ("memory", "docs", "messages")]
    new = uv_tool(base, "new", env, "--no-sources", "--from", str(ROOT), "episteme-cli", *modules)
    old = uv_tool(base, "old", env, "episteme-memory==0.42.0")
    subprocess.run([str(new), "init"], cwd=base / "project", env=env, check=True,
                   capture_output=True)  # fmt: skip
    vault = home / ".episteme"
    with (vault / "episteme.toml").open("a", encoding="utf-8", newline="") as fh:
        fh.write(TABLES)
    shutil.copytree(ROOT / "tests" / "fixtures" / "vault" / "docs", vault / "docs")
    return {"env": env, "new": new, "old": old, "vault": vault}


async def session_calls(
    cmd: Path, args: list[str], env: dict[str, str], calls: list[tuple[str, dict]]
) -> list[CallToolResult]:
    """Start a server over stdio, make ``calls`` and return each result."""
    params = StdioServerParameters(command=str(cmd), args=args, env=env)
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        return [await session.call_tool(name, arguments) for name, arguments in calls]


def text(result: CallToolResult) -> str:
    return "".join(block.text for block in result.content if isinstance(block, TextContent))


async def serve(world: dict, component: str, calls: list[tuple[str, dict]]) -> list:
    args = ["serve", component, "--vault", str(world["vault"]), "--project", "demo"]
    return await session_calls(world["new"], args, world["env"], calls)


async def use_the_vault_with_the_new_servers(world: dict) -> None:
    note = {"type": "lesson", "title": TITLE, "body": "Written by the new memory server.",
            "project": "demo", "description": "A note for the compat test."}  # fmt: skip
    (remembered, welcome) = await serve(world, "memory", [("remember", note),
                                        ("context", {"mode": "welcome"})])  # fmt: skip
    assert not remembered.is_error, text(remembered)
    assert not welcome.is_error, text(welcome)
    (found,) = await serve(world, "docs", [("search", {"query": "commands"})])
    assert "docs/claude-code/commands.md" in text(found)
    (message,) = await serve(world, "messages", [("hook", {"hook_event": "SessionStart"})])
    assert not message.is_error, text(message)


def assert_the_state_files_exist(vault: Path) -> None:
    index = vault / ".index"
    assert json.loads((index / "trust.json").read_text("utf-8"))
    assert (index / "memory.db").is_file()
    assert (index / "docs.db").is_file()


async def test_0_42_welcomes_searches_reads_and_does_not_flag_the_new_note(world: dict) -> None:
    await use_the_vault_with_the_new_servers(world)
    assert_the_state_files_exist(world["vault"])

    args = ["--vault", str(world["vault"]), "--project", "demo"]
    welcome, found = await session_calls(
        world["old"], args, world["env"],
        [("context", {"mode": "welcome"}), ("search", {"query": "Compat"})],
    )  # fmt: skip
    assert not welcome.is_error, text(welcome)
    path = next(h["path"] for h in json.loads(text(found))["results"] if "compat" in h["path"])
    read, review = await session_calls(
        world["old"], args, world["env"],
        [("read", {"note": path}), ("review", {})],
    )  # fmt: skip
    assert "Written by the new memory server." in text(read)
    assert json.loads(text(read))["fm_valid"] is True
    assert json.loads(text(review))["invalid_frontmatter"] == []
