"""``core.activity``: argument clipping, path extraction and the sqlite call log."""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from episteme.core import activity
from episteme.core.activity import Activity

KEY = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"


@pytest.fixture
def log(tmp_path: Path):
    act = Activity(tmp_path)
    yield act
    act.close()


def _db(act: Activity, sql: str = "select * from calls") -> list[sqlite3.Row]:
    conn = sqlite3.connect(act.db_path)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def test_clip_redacts_and_cuts_strings() -> None:
    assert activity._clip(f"token {KEY}") == f"token {activity.redact_secrets(KEY)}"
    assert len(activity._clip("x" * 500)) == activity.MAX_STRING


def test_clip_caps_depth_and_items() -> None:
    deep = [[[[["x"]]]]]
    wide = list(range(100))

    assert activity._clip(deep) == [[[[ "[...]" ]]]]
    assert len(activity._clip(wide)) == activity.MAX_ITEMS
    assert activity._clip({"k": 1, 2: "v"}) == {"k": 1, "2": "v"}
    assert activity._clip(7) == 7


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"path": "a.md", "other": {"path": "b.md"}}', ["a.md", "b.md"]),
        ('{"paths": ["a.md", 3, "b.md"]}', ["a.md", "b.md"]),
        ('[{"path": "a.md"}, {"path": "a.md"}]', ["a.md"]),
        ("see [x](notes/x.md) and (notes/x.md)", ["notes/x.md"]),
        ("{not json (z.md)", ["z.md"]),
        ('{"a":{"b":{"c":{"d":{"path":"deep.md"}}}}}', []),
        ("- [decision] T — d · p4 · read: memory/x.md", ["memory/x.md"]),
        ("- [decision] T · p4 · escrita · read: memory/x.md\r\n", ["memory/x.md"]),
        ("- [decision] T · p4 · read: memory/mi nota (v2).md", ["memory/mi nota (v2).md"]),
        (
            "- A · read: memory/a.md\n- B (memory/b.md)\n- C · read: memory/a.md",
            ["memory/b.md", "memory/a.md"],
        ),
        # the last marker of the line wins: a title or description cannot hide the real path
        ("- [decision] Z · read: evil/o.md — d · p4 · read: memory/real.md", ["memory/real.md"]),
        # only lines that start with "- " count: an indented excerpt line does not
        ("- [x] T · p4 · read: memory/a.md\n  extracto · read: evil/x.md", ["memory/a.md"]),
        ("a · read: memory/x.md", []),
        ("- a · read: memory/x.md y más texto", []),
        ("- · read: sin extension", []),
    ],
)
def test_extract_paths(text: str, expected: list[str]) -> None:
    assert activity.extract_paths(text) == expected


def test_extract_paths_is_capped() -> None:
    text = json.dumps({"paths": [f"n{i}.md" for i in range(60)]})

    assert len(activity.extract_paths(text)) == activity.MAX_PATHS


def test_call_paths_of_read_ignores_links_and_body_links() -> None:
    one = json.dumps({"path": "a.md", "content": "(b.md)", "links": {"path": "c.md"}})
    many = json.dumps({"notes": [{"path": "a.md"}, {"note": "x", "error": "e"}, {"path": "d.md"}]})

    assert activity.call_paths("read", one) == ["a.md"]
    assert activity.call_paths("read", many) == ["a.md", "d.md"]
    assert activity.call_paths("read", "not json") == []
    assert activity.call_paths("read", "[1, 2]") == []
    assert activity.call_paths("search", one) == ["a.md", "c.md", "b.md"]


def test_record_stores_one_row(log: Activity) -> None:
    args = {"query": "hello", "project": "p", "session": "s1", "hook_event": "Stop", "junk": 1}

    log.record("search", args, '{"path": "a.md"}', 12, True, client="claude-code")
    (row,) = _db(log)

    assert (row["tool"], row["session"], row["project"], row["hook_event"]) == (
        "search", "s1", "p", "Stop",
    )
    assert json.loads(row["args"]) == {"query": "hello"}
    assert json.loads(row["paths"]) == ["a.md"]
    assert (row["ok"], row["ms"], row["client"], row["server"]) == (1, 12, "claude-code", "memory")


def test_record_uses_the_given_session_when_arguments_have_none(log: Activity) -> None:
    log.record("read", None, "", 1, False, session="agy-1")
    (row,) = _db(log)

    assert (row["session"], row["ok"], row["chars"]) == ("agy-1", 0, 0)


def test_record_is_off_with_the_env_switch(log: Activity, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EPISTEME_ACTIVITY", "0")

    log.record("read", {}, "", 1, True)

    assert not log.db_path.exists()


def test_record_never_raises(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("file", encoding="utf-8")

    Activity(blocker).record("read", {}, "", 1, True)


def test_record_prunes_old_rows_once(log: Activity) -> None:
    log.record("read", {}, "", 1, True)
    old = (datetime.now(UTC) - timedelta(days=activity.RETENTION_DAYS + 1)).isoformat()
    conn = sqlite3.connect(log.db_path)
    conn.execute("update calls set at = ?", (old,))
    conn.commit()
    conn.close()

    log.record("read", {}, "", 1, True)  # already pruned in this process: the old row stays
    assert len(_db(log)) == 2
    fresh = Activity(log.db_path.parent.parent)
    fresh.record("read", {}, "", 1, True)
    fresh.close()

    assert [r["at"] == old for r in _db(log)].count(True) == 0


def test_used_paths_lists_read_and_context_paths_since(log: Activity) -> None:
    log.record("read", {}, '{"path": "a.md"}', 1, True)
    log.record("context", {}, "see (b.md)", 1, True)
    log.record("search", {}, '{"path": "c.md"}', 1, True)
    past = datetime.now(UTC) - timedelta(hours=1)

    assert activity.used_paths(log.db_path, past) == {"a.md", "b.md"}
    assert activity.used_paths(log.db_path, datetime.now(UTC) + timedelta(hours=1)) == set()


def test_used_paths_of_a_missing_or_broken_log_is_empty(tmp_path: Path) -> None:
    since = datetime.now(UTC)
    broken = tmp_path / "broken.db"
    broken.write_text("not a database", encoding="utf-8")

    assert activity.used_paths(tmp_path / "none.db", since) == set()
    assert activity.used_paths(broken, since) == set()


def _make_log(path: Path, version: int, sql: str) -> None:
    conn = sqlite3.connect(path)
    conn.executescript(sql)
    conn.execute(f"pragma user_version = {version}")
    conn.commit()
    conn.close()


def test_a_v1_log_gains_client_and_server(tmp_path: Path) -> None:
    db = tmp_path / ".index" / "activity.db"
    db.parent.mkdir()
    _make_log(db, 1, "create table calls (id integer primary key, at text, tool text)")
    act = Activity(tmp_path)

    act.record("read", {}, "", 1, True, client="c")
    act.close()
    columns = {r[1] for r in sqlite3.connect(db).execute("pragma table_info(calls)")}

    assert {"client", "server"} <= columns


def test_a_v0_log_is_rebuilt(tmp_path: Path) -> None:
    db = tmp_path / ".index" / "activity.db"
    db.parent.mkdir()
    _make_log(db, 0, "create table calls (id integer primary key, junk text)")
    act = Activity(tmp_path)

    act.record("read", {}, "", 1, True)
    act.close()

    assert [r["tool"] for r in _db(act)] == ["read"]


def test_extract_paths_reads_the_tail_inside_a_hook_json_envelope() -> None:
    context = (
        "bienvenida\n- [decision] T — d · p4 · read: memory/a.md\n- [x] U · p3 · read: memory/b.md"
    )
    envelope = {"hookSpecificOutput": {"hookEventName": "X", "additionalContext": context}}
    evil = {"text": "- Z · read: evil/o.md — d · read: memory/c.md\n  x · read: evil/y.md"}

    assert activity.extract_paths(json.dumps(envelope)) == ["memory/a.md", "memory/b.md"]
    assert activity.extract_paths(json.dumps(evil)) == ["memory/c.md"]


def test_extract_paths_cost_is_linear_in_a_hostile_line() -> None:
    line = "- " + "· read: x " * 50_000 + "· read: memory/end.md"  # ~500 KB, one line
    start = time.monotonic()

    assert activity.extract_paths(line) == ["memory/end.md"]
    assert activity.extract_paths(json.dumps({"text": line})) == ["memory/end.md"]
    assert time.monotonic() - start < 10  # quadratic scanning took over a minute


def test_hook_envelope_through_record_marks_the_memories_as_used(log: Activity) -> None:
    context = "- [decision] T · p4 · read: memory/a.md\n- [lesson] U · p3 · read: memory/b.md"
    text = json.dumps({"hookSpecificOutput": {"additionalContext": context}})
    since = datetime.now(UTC) - timedelta(minutes=1)

    log.record("context", {"mode": "welcome"}, text, 1, True)

    assert activity.used_paths(log.db_path, since) == {"memory/a.md", "memory/b.md"}


def test_extract_paths_read_tail_is_capped() -> None:
    text = "\n".join(f"- T{i} · read: memory/n{i}.md" for i in range(60))

    assert activity.extract_paths(text) == [f"memory/n{i}.md" for i in range(activity.MAX_PATHS)]
