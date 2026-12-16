"""``episteme serve memory``: its own tools, its own index (``memory.db``) and no docs."""

from __future__ import annotations

import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest
from conftest import mcp_client

from episteme.core.engine import Engine
from episteme.core.index import ALL_ZONES, NO_DOCS, ONLY_DOCS, Index
from episteme.core.vault import Vault

pytestmark = pytest.mark.anyio

MEMORY_TOOLS = {"search", "read", "review", "context", "remember", "revise", "session", "plan"}


@pytest.fixture
def docs_vault(vault: Path) -> Path:
    """The fixture vault with its ``docs/claude-code`` zone in ``docs`` mode."""
    toml = vault / "episteme.toml"
    toml.write_text(
        toml.read_text(encoding="utf-8").replace('mode = "read-only"', 'mode = "docs"'),
        encoding="utf-8",
    )
    return vault


def _tables(db: Path) -> set[str]:
    with closing(sqlite3.connect(db)) as conn:
        return {r[0] for r in conn.execute("select name from sqlite_master")}


async def test_serve_memory_lists_only_the_memory_tools(docs_vault: Path) -> None:
    async with mcp_client(docs_vault, server="memory") as c:
        names = {t.name for t in (await c.session.list_tools()).tools}
        text = c.session.initialize_result.instructions

    assert names == MEMORY_TOOLS
    assert not names & {"docs", "messages", "recall"}
    assert "episteme-memory:extractor" in text and "/episteme-memory:sesion" in text
    assert "docs" not in text.replace("Docs", "") and "recall" not in text
    assert len(text) <= 2000


async def test_serve_memory_works_without_project(vault: Path) -> None:
    async with mcp_client(vault, project=None, server="memory") as c:
        found = await c.ok("search", priority_min=1)

    assert found["total"] >= 1


async def test_recall_is_removed_and_points_to_the_cli(vault: Path) -> None:
    async with mcp_client(vault, server="memory") as c:
        message = await c.error("recall", action="list")

    assert "episteme memory recall list|add|remove" in message
    assert message.startswith('not_found: tool "recall" was removed')


async def test_docs_zones_are_not_served(docs_vault: Path) -> None:
    async with mcp_client(docs_vault, server="memory") as c:
        every = await c.ok("search", query="hooks")
        hint = await c.error("search", query="hooks", zone="docs/claude-code")
        read = await c.error("read", note="docs/claude-code/hooks-guide.md")
        task = await c.ok("context", mode="task", task="hooks")

    assert not [h for h in every["results"] if h["path"].startswith("docs/")]
    assert hint.startswith("invalid_argument: unknown zone")
    assert "docs/claude-code" not in hint.split("Use one of")[1]
    assert read.startswith("not_found:") and "does not serve" in read
    assert "docs/" not in task["text"]


async def test_memory_db_holds_welcomed_and_index_db_stays_untouched(docs_vault: Path) -> None:
    async with mcp_client(docs_vault, server="memory") as c:
        await c.call("context", mode="welcome", session="s1", project="fabrik")
    index = docs_vault / ".index"

    assert "welcomed" in _tables(index / "memory.db")
    with closing(sqlite3.connect(index / "memory.db")) as conn:
        assert conn.execute("select session_id from welcomed").fetchall() == [("s1",)]
        docs = conn.execute("select count(*) from notes where path like 'docs/%'").fetchone()
        assert docs[0] == 0
    assert not (index / "index.db").exists()


async def test_an_existing_index_db_is_left_alone(vault: Path) -> None:
    async with mcp_client(vault) as c:  # legacy: builds index.db
        await c.ok("search", priority_min=1)
    legacy = vault / ".index" / "index.db"
    before = (legacy.stat().st_mtime_ns, legacy.stat().st_size)

    async with mcp_client(vault, server="memory") as c:
        await c.ok("search", priority_min=1)

    assert (legacy.stat().st_mtime_ns, legacy.stat().st_size) == before
    assert (vault / ".index" / "memory.db").exists()


async def test_memory_and_legacy_server_share_a_vault(docs_vault: Path) -> None:
    async with (
        mcp_client(docs_vault, server="memory") as a,
        mcp_client(docs_vault) as b,
    ):
        mem = await a.ok("search", query="hooks")
        every = await b.ok("search", query="hooks")
        made = await a.ok(
            "remember", title="Shared note", body="Written by memory.", type="lesson",
            project="fabrik", description="d",
        )
        seen = await b.ok("read", note=made["path"])

    assert every["total"] > mem["total"]
    assert seen["path"] == made["path"]


def test_index_zone_filters_and_db_name(docs_vault: Path) -> None:
    vault = Vault(docs_vault)
    names = {}
    for zones, db in ((ALL_ZONES, "a.db"), (NO_DOCS, "b.db"), (ONLY_DOCS, "c.db")):
        idx = Index(vault, db, zones)
        idx.refresh()
        names[zones] = {r["path"] for r in idx.conn.execute("select path from notes")}
        idx.close()
        assert (docs_vault / ".index" / db).exists()

    docs = {p for p in names[ALL_ZONES] if p.startswith("docs/")}
    assert docs and names[ONLY_DOCS] == docs
    assert names[NO_DOCS] == names[ALL_ZONES] - docs


def test_reindex_of_a_note_outside_the_filter_indexes_nothing(docs_vault: Path) -> None:
    idx = Index(Vault(docs_vault), "x.db", NO_DOCS)
    idx.refresh()
    idx.reindex("docs/claude-code/hooks-guide.md")

    assert idx.note("docs/claude-code/hooks-guide.md") is None
    with pytest.raises(ValueError, match="zones must be"):
        Index(Vault(docs_vault), "y.db", "weird")


def test_engine_defaults_keep_the_legacy_index(vault: Path) -> None:
    engine = Engine(vault)

    assert engine.index.db_path.name == "index.db" and engine.index.zones == ALL_ZONES


DOCS_NOTE = "docs/claude-code/hooks-guide.md"
ODD_SPELLINGS = [
    "docs\\claude-code\\hooks-guide.md",
    "./docs/claude-code/hooks-guide.md",
    "docs//claude-code/hooks-guide.md",
]


@pytest.mark.parametrize("spelling", ODD_SPELLINGS)
async def test_odd_spellings_of_a_docs_path_are_not_served(docs_vault: Path, spelling: str) -> None:
    async with mcp_client(docs_vault, server="memory") as c:
        read = await c.error("read", note=spelling)
        revise = await c.error("revise", note=spelling, action="archive")
        linked = await c.error("search", linked_to=spelling)

    for message in (read, revise, linked):
        assert message.startswith("not_found:") and "does not serve" in message


async def test_a_big_docs_file_with_an_odd_path_gets_the_zone_error(docs_vault: Path) -> None:
    big = docs_vault / "docs" / "claude-code" / "big.md"
    big.write_text("# Big\n\n" + "x " * (1024 * 1024 + 10), encoding="utf-8")
    async with mcp_client(docs_vault, server="memory") as c:
        read = await c.error("read", note=".\\docs//claude-code/big.md")

    assert "does not serve" in read and "2 MB" not in read


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
async def test_a_symlink_from_memory_to_docs_is_not_served(docs_vault: Path) -> None:
    folder = docs_vault / "memory" / "fabrik"
    link = folder / "linked-hooks.md"
    link.symlink_to(docs_vault / DOCS_NOTE)
    async with mcp_client(docs_vault, server="memory") as c:
        found = await c.ok("search", query="hooks", status="any")
        read = await c.error("read", note="memory/fabrik/linked-hooks.md")

    assert not [h for h in found["results"] if h["path"].endswith("linked-hooks.md")]
    assert read.startswith("not_found:")
    with closing(sqlite3.connect(docs_vault / ".index" / "memory.db")) as conn:
        assert conn.execute(
            "select count(*) from notes where path like '%linked-hooks.md'"
        ).fetchone()[0] == 0


@pytest.mark.parametrize(
    "target",
    ["docs/claude-code/hooks-guide", "docs\\claude-code\\hooks-guide",
     "./docs/claude-code/hooks-guide"],
)
async def test_broken_link_to_a_docs_zone_is_not_reported(docs_vault: Path, target: str) -> None:
    note = next((docs_vault / "memory").rglob("*.md"))
    note.write_text(
        note.read_text(encoding="utf-8") + f"\nSee [[{target}]] and [[nowhere-at-all]].\n",
        encoding="utf-8",
    )
    async with mcp_client(docs_vault, server="memory") as c:
        review = await c.ok("review", zone="memory")

    targets = {b["target"] for b in review["broken_links"]}
    assert target not in targets
    assert "nowhere-at-all" in targets
