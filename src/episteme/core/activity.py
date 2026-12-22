"""Activity log: one row per tool call in ``<vault>/.index/activity.db``."""

from __future__ import annotations

import json
import os
import re
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from episteme.core.perms import make_private_dir, restrict_db
from episteme.core.secrets import redact_secrets
from episteme.core.vault import INDEX_DIR

SCHEMA_VERSION = 2
RETENTION_DAYS = 180
MAX_PATHS = 30
MAX_STRING = 200
MAX_DEPTH = 4  # nesting kept in a logged argument; deeper containers become "[...]"
MAX_ITEMS = 50  # items kept per logged list or dict
MAX_WALK_DEPTH = 3
CONNECT_TIMEOUT_S = 5.0
BUSY_TIMEOUT_MS = 5000
ARG_KEYS = (
    "mode", "action", "type", "path", "note", "notes", "file", "relative_path", "query",
    "tags", "status", "zone", "heading", "lines", "limit", "match", "title", "task",
    "trigger", "source", "reason", "origin", "slug", "to", "urgent",
)  # fmt: skip
_MD_IN_PARENS = re.compile(r"\(([^()\s]+\.md)\)")
READ_MARK = " · read: "  # ends a memory line of episteme-memory: "- [type] title · read: <path>.md"

_SCHEMA = """
create table calls (
    id integer primary key,
    at text, pid integer, session text, tool text, hook_event text, project text,
    args text, paths text, chars integer, ms integer, ok integer, client text, server text
);
create index calls_at on calls (at);
create index calls_tool on calls (tool);
"""


def _clip(value: Any, depth: int = 0) -> Any:
    """``value`` with credentials redacted, strings cut and containers capped."""
    if isinstance(value, str):
        return redact_secrets(value)[:MAX_STRING]
    if isinstance(value, (list, tuple, dict)):
        return _clip_container(value, depth)
    return value


def _clip_container(value: list[Any] | tuple[Any, ...] | dict[Any, Any], depth: int) -> Any:
    if depth >= MAX_DEPTH:
        return "[...]"
    if isinstance(value, dict):
        items = list(value.items())[:MAX_ITEMS]
        return {_clip(str(k), depth + 1): _clip(v, depth + 1) for k, v in items}
    return [_clip(v, depth + 1) for v in value[:MAX_ITEMS]]


def _walk(node: Any, depth: int, found: list[str]) -> None:
    if depth > MAX_WALK_DEPTH:
        return
    if isinstance(node, dict):
        _walk_dict(node, depth, found)
    elif isinstance(node, list):
        _walk_list(node, depth, found)


def _collect_key(key: str, value: Any, found: list[str]) -> bool:
    """Collect the strings under a ``path``/``paths`` key; False for any other key or shape."""
    if key == "path" and isinstance(value, str):
        found.append(value)
        return True
    if key == "paths" and isinstance(value, list):
        found.extend(v for v in value if isinstance(v, str))
        return True
    return False


def _walk_dict(node: dict[str, Any], depth: int, found: list[str]) -> None:
    for key, value in node.items():
        if not _collect_key(key, value, found):
            _walk(value, depth + 1, found)


def _walk_list(node: list[Any], depth: int, found: list[str]) -> None:
    for item in node:
        _walk(item, depth + 1, found)


def _strings(node: Any, depth: int = 0) -> Iterator[str]:
    """The strings of a decoded JSON value, down to ``MAX_WALK_DEPTH`` + 1 levels."""
    if isinstance(node, str):
        yield node
    elif depth <= MAX_WALK_DEPTH + 1 and isinstance(node, (dict, list)):
        for child in node.values() if isinstance(node, dict) else node:
            yield from _strings(child, depth + 1)


def _read_tails(text: str) -> list[str]:
    """Paths after the last ``READ_MARK`` of each line that starts with ``- ``, if ``.md``."""
    found = []
    for line in text.splitlines():
        if line.startswith("- "):
            _, mark, tail = line.rpartition(READ_MARK)
            if mark and tail.rstrip().endswith(".md"):
                found.append(tail.strip())
    return found


def extract_paths(text: str) -> list[str]:
    """Vault paths in a tool result: JSON ``path``, ``(x.md)`` or a ``· read: x.md`` line end."""
    found: list[str] = []
    texts = [text]
    if text.lstrip().startswith(("{", "[")):
        try:
            data = json.loads(text)
        except ValueError:
            # Not valid JSON after all: the text scan below still applies.
            pass
        else:
            _walk(data, 0, found)
            texts = list(_strings(data))  # a hook answers in a JSON envelope: lines are escaped
    found.extend(_MD_IN_PARENS.findall(text))
    for part in texts:
        found.extend(_read_tails(part))
    return list(dict.fromkeys(found))[:MAX_PATHS]


def _read_paths(text: str) -> list[str]:
    """The notes a ``read`` result opened: its top ``path`` or each entry of ``notes``.

    The neighbours under ``links`` and the ``(x.md)`` links in the body were not read.
    """
    try:
        data = json.loads(text)
    except ValueError:
        return []
    if not isinstance(data, dict):
        return []
    entries = data["notes"] if isinstance(data.get("notes"), list) else [data]
    found = [e["path"] for e in entries if isinstance(e, dict) and isinstance(e.get("path"), str)]
    return list(dict.fromkeys(found))[:MAX_PATHS]


def call_paths(tool: str, text: str) -> list[str]:
    """Vault paths to log for one call: the notes read for ``read``, every path otherwise."""
    return _read_paths(text) if tool == "read" else extract_paths(text)


def used_paths(db_path: Path, since: datetime) -> set[str]:
    """Paths delivered by ``read`` or ``context`` since ``since``; empty if the log is unreadable.

    Opens the log read-only, so it never creates the database.
    """
    if not db_path.is_file():
        return set()
    cutoff = since.astimezone(UTC).isoformat(timespec="seconds")
    try:
        conn = sqlite3.connect(
            f"{db_path.resolve().as_uri()}?mode=ro", uri=True, timeout=CONNECT_TIMEOUT_S
        )
        try:
            rows = conn.execute(
                "select paths from calls where tool in ('read', 'context') and at >= ?",
                (cutoff,),
            ).fetchall()
        finally:
            conn.close()
        found: set[str] = set()
        for (raw,) in rows:
            found.update(p for p in json.loads(raw or "[]") if isinstance(p, str))
    except (sqlite3.Error, ValueError, OSError):
        return set()
    return found


def _text(value: Any) -> str | None:
    """A non-empty string argument, redacted when it looks like a credential."""
    if not isinstance(value, str) or not value:
        return None
    return _clip(value)


def _has_server_column(conn: sqlite3.Connection) -> bool:
    return any(row[1] == "server" for row in conn.execute("pragma table_info(calls)"))


def _add_server_column(conn: sqlite3.Connection) -> None:
    """Add ``server`` to ``calls`` of a v2 log. ``user_version`` stays 2 so that v0.42, which
    inserts by column name, keeps working on the same file; the column is found by
    ``table_info``. Another process may add it first."""
    if _has_server_column(conn):
        return
    try:
        conn.execute("alter table calls add column server text")
    except sqlite3.OperationalError:
        if not _has_server_column(conn):
            raise


def _schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("pragma user_version").fetchone()[0]


def _upgrade(conn: sqlite3.Connection, version: int) -> None:
    """Bring ``calls`` from ``version`` to ``SCHEMA_VERSION``: v1 gains ``client`` in place,
    older is rebuilt."""
    if version == 1:
        conn.execute("alter table calls add column client text")
    else:
        conn.execute("drop table if exists calls")
        for statement in filter(str.strip, _SCHEMA.split(";")):
            conn.execute(statement)
    conn.execute(f"pragma user_version = {SCHEMA_VERSION}")


def _migrate(conn: sqlite3.Connection) -> None:
    """Bring ``calls`` to ``SCHEMA_VERSION`` and add ``server``."""
    if _schema_version(conn) < SCHEMA_VERSION:
        # One transaction: a crash never leaves the new column without its user_version. The
        # version is read again under the lock: another process may have just created or
        # migrated the log, and rebuilding it then would drop that process's first rows.
        conn.execute("begin immediate")
        try:
            version = _schema_version(conn)
            if version < SCHEMA_VERSION:
                _upgrade(conn, version)
            conn.execute("commit")
        except Exception:
            conn.execute("rollback")
            raise
    _add_server_column(conn)


class Activity:
    """Best-effort call log; ``record`` never raises."""

    def __init__(self, vault_root: Path, server: str = "memory") -> None:
        self.server = server
        self.db_path = Path(vault_root) / INDEX_DIR / "activity.db"
        self._conn: sqlite3.Connection | None = None
        self._pruned = False

    def _connect(self) -> sqlite3.Connection:
        if self._conn is None:
            make_private_dir(self.db_path.parent)
            conn = sqlite3.connect(
                self.db_path,
                timeout=CONNECT_TIMEOUT_S,
                isolation_level=None,
                check_same_thread=False,
            )
            try:
                conn.execute("pragma journal_mode = wal")
                conn.execute(f"pragma busy_timeout = {BUSY_TIMEOUT_MS}")
                restrict_db(self.db_path)
                _migrate(conn)
            except Exception:
                conn.close()
                raise
            self._conn = conn
        return self._conn

    def record(
        self,
        tool: str,
        arguments: dict[str, Any] | None,
        text: str,
        ms: int,
        ok: bool,
        client: str | None = None,
        session: str | None = None,
    ) -> None:
        """Log one call; ``session`` is used when ``arguments`` carry none (agy's ``_meta``)."""
        try:
            if os.environ.get("EPISTEME_ACTIVITY") == "0":
                return
            arguments = arguments if isinstance(arguments, dict) else {}
            conn = self._connect()
            now = datetime.now(UTC)
            if not self._pruned:
                self._pruned = True
                cutoff = (now - timedelta(days=RETENTION_DAYS)).isoformat(timespec="seconds")
                conn.execute("delete from calls where at < ?", (cutoff,))
            args = {k: _clip(arguments[k]) for k in ARG_KEYS if k in arguments}
            text = text or ""
            conn.execute(
                "insert into calls (at, pid, session, tool, hook_event, project, args,"
                " paths, chars, ms, ok, client, server) values (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    now.isoformat(timespec="seconds"),
                    os.getpid(),
                    _text(arguments.get("session")) or _text(session),
                    tool,
                    _text(arguments.get("hook_event")),
                    _text(arguments.get("project")),
                    json.dumps(args, ensure_ascii=False, default=str),
                    json.dumps(call_paths(tool, text), ensure_ascii=False),
                    len(text),
                    int(ms),
                    1 if ok else 0,
                    _text(client),
                    self.server,
                ),
            )
        except Exception:  # nosec B110
            pass

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:  # nosec B110
                pass
            self._conn = None
