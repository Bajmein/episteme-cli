"""Activity log: unit tests of Activity and stdio integration."""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest
from conftest import mcp_client

from episteme.core.activity import Activity, extract_paths

pytestmark = pytest.mark.anyio


def rows(db: Path) -> list[sqlite3.Row]:
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute("select * from calls order by id").fetchall()
    finally:
        conn.close()


def test_creates_file_on_first_record(tmp_path: Path) -> None:
    act = Activity(tmp_path)
    try:
        assert not act.db_path.exists()
        act.record("search", {"query": "x", "session": "s1", "hook_event": "Stop"}, "abc", 3, True)
    finally:
        act.close()
    (row,) = rows(act.db_path)
    assert row["tool"] == "search"
    assert row["session"] == "s1"
    assert row["hook_event"] == "Stop"
    assert (row["chars"], row["ms"], row["ok"]) == (3, 3, 1)


def test_args_whitelist(tmp_path: Path) -> None:
    act = Activity(tmp_path)
    try:
        act.record(
            "remember",
            {
                "title": "t" * 500,
                "body": "secret",
                "text": "s",
                "old": "o",
                "new": "n",
                "prompt": "p",
                "fields": {"a": 1},
                "plan": "# texto largo",
                "slug": "plan-azul",
                "limit": 5,
            },
            "",
            1,
            True,
        )
    finally:
        act.close()
    args = json.loads(rows(act.db_path)[0]["args"])
    assert args == {"title": "t" * 200, "slug": "plan-azul", "limit": 5}


def test_extract_paths_json_and_text() -> None:
    data = {"hits": [{"path": "a.md"}, {"x": {"path": "b.md"}}], "paths": ["c.md", "a.md"]}
    assert set(extract_paths(json.dumps(data))) == {"a.md", "b.md", "c.md"}
    assert len(extract_paths(json.dumps(data))) == 3
    assert extract_paths("- Title (memory/x.md) and (docs/y.md) (not a path)") == [
        "memory/x.md",
        "docs/y.md",
    ]
    assert len(extract_paths(" ".join(f"(n{i}.md)" for i in range(50)))) == 30


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        ({"path": "a.md", "content": "[x](b.md)", "links": {"outgoing": [{"path": "c.md"}]}},
         ["a.md"]),
        ({"notes": [{"path": "a.md"}, {"note": "z", "error": "not_found"}, {"path": "d.md"}]},
         ["a.md", "d.md"]),
        ([{"path": "a.md"}], []),
    ],
)
def test_call_paths_for_read_keeps_only_the_notes_read(result: object, expected: list[str]) -> None:
    from episteme.core.activity import call_paths

    assert call_paths("read", json.dumps(result)) == expected
    assert call_paths("read", "not json") == []


def test_never_raises(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x")
    act = Activity(blocker)  # .index cannot be created under a file
    try:
        act.record("search", {}, "x", 1, True)
        act.record("search", None, None, 1, True)  # type: ignore[arg-type]
    finally:
        act.close()


def test_disabled_by_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EPISTEME_ACTIVITY", "0")
    act = Activity(tmp_path)
    try:
        act.record("search", {}, "x", 1, True)
    finally:
        act.close()
    assert not act.db_path.exists()


async def test_integration_logs_calls(vault: Path) -> None:
    async with mcp_client(vault, today="2026-10-22") as c:
        await c.ok("search", query="settings")
        res = await c.ok("read", note="settings-reference")
        await c.ok("remember", type="lesson", title="Nota de actividad", body="x" * 50)
        assert (await c.call("read", note="no-such-note-zzz"))[0]
    got = rows(vault / ".index" / "activity.db")
    assert [r["tool"] for r in got] == ["search", "read", "remember", "read"]
    assert [r["ok"] for r in got] == [1, 1, 1, 0]
    assert res["path"] in json.loads(got[1]["paths"])
    assert "x" * 50 not in got[2]["args"]


def test_args_redact_only_the_credential_and_cap_nested_values(tmp_path: Path) -> None:
    token = "ghp_" + "a" * 36
    nested: object = "fondo"
    for _ in range(10):
        nested = {"k": nested}
    act = Activity(tmp_path)
    try:
        act.record(
            "search",
            {
                "query": f"busca {token} aquí",
                "tags": {"uno": [token, "ok"], "dos": nested},
                "notes": list(range(500)),
            },
            "",
            1,
            True,
        )
    finally:
        act.close()

    raw = rows(act.db_path)[0]["args"]
    args = json.loads(raw)
    assert token not in raw
    assert args["query"] == "busca [credencial omitida] aquí"
    assert args["tags"]["uno"] == ["[credencial omitida]", "ok"]
    assert "fondo" not in raw and "[...]" in raw
    assert len(args["notes"]) == 50


V042_SCHEMA = """
create table calls (
    id integer primary key,
    at text, pid integer, session text, tool text, hook_event text, project text,
    args text, paths text, chars integer, ms integer, ok integer, client text
);
"""
V042_INSERT = (
    "insert into calls (at, pid, session, tool, hook_event, project, args, paths, chars, ms,"
    " ok, client) values (datetime('now'), 1, 's', 'old', null, null, '{}', '[]', 0, 0, 1, null)"
)


def _columns(db: Path) -> list[str]:
    conn = sqlite3.connect(db)
    try:
        return [r[1] for r in conn.execute("pragma table_info(calls)")]
    finally:
        conn.close()


def _version(db: Path) -> int:
    conn = sqlite3.connect(db)
    try:
        return conn.execute("pragma user_version").fetchone()[0]
    finally:
        conn.close()


def test_v042_log_gains_the_server_column_and_keeps_its_version(tmp_path: Path) -> None:
    db = tmp_path / ".index" / "activity.db"
    db.parent.mkdir()
    conn = sqlite3.connect(db)
    conn.executescript(V042_SCHEMA + "pragma user_version = 2;")
    conn.execute(V042_INSERT)
    conn.commit()
    conn.close()
    act = Activity(tmp_path, server="docs")
    try:
        act.record("search", {}, "x", 1, True)
        act.record("read", {}, "x", 1, True)
    finally:
        act.close()
    assert "server" in _columns(db)
    assert _version(db) == 2
    assert [(r["tool"], r["server"]) for r in rows(db)] == [
        ("old", None),
        ("search", "docs"),
        ("read", "docs"),
    ]


def test_v042_can_log_into_a_log_that_already_has_the_server_column(tmp_path: Path) -> None:
    act = Activity(tmp_path)
    try:
        act.record("search", {}, "x", 1, True)
    finally:
        act.close()
    (row,) = rows(act.db_path)
    assert row["server"] == "memory"
    conn = sqlite3.connect(act.db_path)
    try:
        conn.execute(V042_INSERT)  # v0.42 inserts by column name and ignores the new one
        conn.commit()
        # and its migration sees user_version 2 and leaves the table alone
        assert conn.execute("pragma user_version").fetchone()[0] == 2
    finally:
        conn.close()
    assert [r["tool"] for r in rows(act.db_path)] == ["search", "old"]


def test_v1_log_gains_client_and_server(tmp_path: Path) -> None:
    db = tmp_path / ".index" / "activity.db"
    db.parent.mkdir()
    conn = sqlite3.connect(db)
    conn.executescript(V042_SCHEMA.replace(", client text", "") + "pragma user_version = 1;")
    conn.commit()
    conn.close()
    act = Activity(tmp_path)
    try:
        act.record("search", {}, "x", 1, True, client="c")
    finally:
        act.close()
    assert {"client", "server"} <= set(_columns(db))
    assert _version(db) == 2


def test_server_column_added_by_another_process_first_is_not_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from episteme.core import activity

    first = Activity(tmp_path)
    try:
        first.record("search", {}, "x", 1, True)
    finally:
        first.close()
    answers = iter([False, True])  # the check ran before the other process added the column
    monkeypatch.setattr(activity, "_has_server_column", lambda _conn: next(answers))
    second = Activity(tmp_path, server="docs")
    try:
        second.record("read", {}, "x", 1, True)
    finally:
        second.close()
    assert [(r["tool"], r["server"]) for r in rows(first.db_path)] == [
        ("search", "memory"),
        ("read", "docs"),
    ]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_record_never_raises_on_a_read_only_v042_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from episteme.core import activity

    db = tmp_path / ".index" / "activity.db"
    db.parent.mkdir()
    conn = sqlite3.connect(db)
    conn.execute("pragma journal_mode = wal")  # as v0.42 leaves it: the open gets to the migration
    conn.executescript(V042_SCHEMA + "pragma user_version = 2;")
    conn.commit()
    conn.close()
    db.chmod(0o444)
    tried: list[bool] = []
    add_server_column = activity._add_server_column

    def spy(conn: sqlite3.Connection) -> None:
        tried.append(True)
        add_server_column(conn)

    monkeypatch.setattr(activity, "_add_server_column", spy)
    act = Activity(tmp_path)
    try:
        act.record("search", {}, "x", 1, True)  # best effort: it logs nothing and does not raise
    finally:
        act.close()
        db.chmod(0o600)
    assert tried  # the ALTER TABLE itself failed, not an earlier step
    assert "server" not in _columns(db)


class _StaleVersion:
    """A connection whose first ``user_version`` read is 0: another process created the log
    between that read and ``begin immediate``."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.stale = True

    def execute(self, sql: str, *args: object) -> sqlite3.Cursor:
        if self.stale and sql == "pragma user_version":
            self.stale = False
            return self.conn.execute("select 0")
        return self.conn.execute(sql, *args)


def test_migration_rereads_the_version_under_the_lock(tmp_path: Path) -> None:
    from episteme.core import activity

    first = Activity(tmp_path)
    try:
        first.record("search", {}, "x", 1, True)
    finally:
        first.close()
    conn = sqlite3.connect(first.db_path, isolation_level=None)
    try:
        activity._migrate(_StaleVersion(conn))  # type: ignore[arg-type]
    finally:
        conn.close()
    assert [r["tool"] for r in rows(first.db_path)] == ["search"]
