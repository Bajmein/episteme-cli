"""``episteme serve memory``: its own tools, its own index (``memory.db``) and no docs."""

from __future__ import annotations

import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest
from conftest import mcp_client

from episteme.core.engine import Engine
from episteme.core.errors import EpistemeError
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


async def test_a_dotdot_wikilink_is_still_reported_as_broken(docs_vault: Path) -> None:
    target = "docs/claude-code/../../outside"
    note = next((docs_vault / "memory").rglob("*.md"))
    note.write_text(note.read_text(encoding="utf-8") + f"\nSee [[{target}]].\n", encoding="utf-8")
    async with mcp_client(docs_vault, server="memory") as c:
        review = await c.ok("review", zone="memory")

    assert target in {b["target"] for b in review["broken_links"]}


def test_zones_of_a_refused_path_is_empty_and_touches_no_disk(
    docs_vault: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_: object) -> bool:
        raise AssertionError("the disk was touched")

    vault = Vault(docs_vault)
    monkeypatch.setattr(os.path, "realpath", boom)

    assert vault.zones_of("/etc/passwd") == []
    assert vault.zones_of("docs/../../x.md") == []


MEMORY_NOTE = "memory/fabrik/ym-note.md"


class _JunctionEntry:
    """A ``DirEntry`` that reports itself as an NTFS junction (a directory link on Windows)."""

    def __init__(self, entry: os.DirEntry[str]) -> None:
        self._entry = entry

    def __getattr__(self, name: str) -> object:
        return getattr(self._entry, name)

    def is_junction(self) -> bool:
        return True


class _Listing(list[object]):
    """What ``os.scandir`` returns: iterable and a context manager."""

    def __enter__(self) -> _Listing:
        return self

    def __exit__(self, *_: object) -> None:
        return None


@pytest.fixture
def junction_named_j(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every directory called ``j`` is a junction during the scan."""
    real = os.scandir

    def scandir(path: str | os.PathLike[str]) -> _Listing:
        with real(path) as it:
            return _Listing([_JunctionEntry(e) if e.name == "j" else e for e in it])

    monkeypatch.setattr(os, "scandir", scandir)


def _plant_note(root: Path, base: str) -> str:
    (root / base).mkdir(parents=True)
    (root / base / "j-note.md").write_text("---\ntitle: J\n---\njunctionword\n", encoding="utf-8")
    return f"{base}/j-note.md"


@pytest.mark.usefixtures("junction_named_j")
@pytest.mark.parametrize(("zones", "base"), [
    (NO_DOCS, "memory/fabrik/j"),  # memory/x/j -> docs/...
    (ONLY_DOCS, "docs/claude-code/j"),  # docs/x/j -> memory/...
])
def test_a_junction_is_not_entered_by_the_zone_filtered_scan(
    docs_vault: Path, zones: str, base: str
) -> None:
    leaked = _plant_note(docs_vault, base)

    assert leaked not in _held(docs_vault, zones)


def test_holds_is_false_when_zones_of_is_empty(
    linked_vault: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    idx = Index(Vault(linked_vault), "x.db", ONLY_DOCS)
    monkeypatch.setattr(Vault, "zones_of", lambda *_: [])

    # a docs symlink: its lexical zone is served, so only the zones_of guard decides
    assert not idx.holds("docs/claude-code/sym-to-mem.md")
    idx.close()


@pytest.mark.skipif(sys.platform == "win32", reason="directory symlinks need privileges on Windows")
def test_reindex_through_a_linked_directory_does_not_hold_the_note(docs_vault: Path) -> None:
    (docs_vault / "memory" / "fabrik" / "j").symlink_to(
        docs_vault / "docs" / "claude-code", target_is_directory=True
    )
    idx = Index(Vault(docs_vault), "x.db", NO_DOCS)
    idx.refresh()

    idx.reindex("memory/fabrik/j/hooks-guide.md")

    paths = {r["path"] for r in idx.conn.execute("select path from notes")}
    idx.close()
    assert "memory/fabrik/j/hooks-guide.md" not in paths


def test_reject_oversize_ignores_a_path_with_no_zones(
    linked_vault: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    big = linked_vault / "docs" / "claude-code" / "big.md"
    big.write_text("# Big\n\n" + "x " * (1024 * 1024 + 10), encoding="utf-8")
    engine = Engine(linked_vault, "fabrik", db_name="docs.db", zones=ONLY_DOCS)
    with engine.session():
        with pytest.raises(EpistemeError, match="2 MB"):
            engine._reject_oversize("docs/claude-code/big")
        monkeypatch.setattr(Vault, "zones_of", lambda *_: [])

        engine._reject_oversize("docs/claude-code/big")  # plain not_found, no stat


@pytest.fixture
def linked_vault(docs_vault: Path) -> Path:
    """``docs_vault`` with symlinks across zones, a note outside every zone and a 2 MB+ one."""
    if sys.platform == "win32":
        pytest.skip("symlinks need privileges on Windows")
    secret = docs_vault / MEMORY_NOTE
    secret.write_text("---\ntitle: Secret\n---\nsecretword\n", encoding="utf-8")
    (docs_vault / "README.md").write_text("# Root\n\nrootword\n", encoding="utf-8")
    docs = docs_vault / "docs" / "claude-code"
    (docs / "sym-to-mem.md").symlink_to(secret)
    (docs / "sym-to-root.md").symlink_to(docs_vault / "README.md")
    (secret.parent / "sym-to-docs.md").symlink_to(docs / "hooks-guide.md")
    (docs_vault / "root-sym-to-docs.md").symlink_to(docs / "hooks-guide.md")
    (docs_vault / "BIG.md").write_text("# Big\n\n" + "x " * (1024 * 1024 + 10), encoding="utf-8")
    return docs_vault


def _held(root: Path, zones: str) -> set[str]:
    idx = Index(Vault(root), f"{zones}.db", zones)
    idx.refresh()
    held = {r["path"] for r in idx.conn.execute("select path from notes")}
    idx.close()
    return held


def test_only_docs_holds_docs_notes_whose_real_file_is_docs_too(linked_vault: Path) -> None:
    held = _held(linked_vault, ONLY_DOCS)

    assert "docs/claude-code/hooks-guide.md" in held
    for leaked in (
        "docs/claude-code/sym-to-mem.md",  # a: docs symlink to a memory
        MEMORY_NOTE,
        "memory/fabrik/sym-to-docs.md",  # b: memory symlink to docs
        "docs/claude-code/sym-to-root.md",  # c: docs symlink to a note with no zone
        "README.md",
        "root-sym-to-docs.md",
        "BIG.md",
    ):
        assert leaked not in held
    assert all(p.startswith("docs/") for p in held)


def test_no_docs_is_unchanged_by_the_filter_fix(linked_vault: Path) -> None:
    every, held = _held(linked_vault, ALL_ZONES), _held(linked_vault, NO_DOCS)
    not_served = {
        p for p in every
        if p.startswith("docs/") or p in ("memory/fabrik/sym-to-docs.md", "root-sym-to-docs.md")
    }

    assert held == every - not_served
    assert {MEMORY_NOTE, "README.md"} <= held


def test_only_docs_engine_answers_not_found_for_what_it_does_not_hold(linked_vault: Path) -> None:
    engine = Engine(linked_vault, "fabrik", db_name="docs.db", zones=ONLY_DOCS)
    with engine.session():
        for note in (
            "BIG.md", "README.md", "root-sym-to-docs.md",
            "docs/claude-code/sym-to-root.md", "docs/claude-code/sym-to-mem.md",
        ):
            with pytest.raises(EpistemeError) as err:
                engine.resolve_note(note)
            assert err.value.code == "not_found", note
            assert "2 MB" not in str(err.value), note
        assert engine.resolve_note("hooks-guide") == "docs/claude-code/hooks-guide.md"
        hits = engine.search("secretword")
        assert hits["total"] == 0


async def test_memory_server_names_its_own_plugin(vault: Path) -> None:
    """Removed-tool and no-match texts name episteme-memory, not the monolith."""
    async with mcp_client(vault, server="memory") as c:
        message = await c.error("recall", action="list")
        nothing = await c.ok("search", query="zzzxyzzy")

    assert "/episteme-memory:setup" in message and "/episteme:setup" not in message
    assert any("save it with remember" in h for h in nothing["hints"])
