"""``episteme index clean --legacy``: only v0.42's index.db goes (P3)."""

from __future__ import annotations

import pytest
from cli_env import Env, make_env

from episteme.cli import _common


@pytest.fixture
def env(tmp_path, monkeypatch) -> Env:
    env = make_env(tmp_path, monkeypatch)
    assert env.run("init", "--global")[0] == 0
    return env


def seed(env: Env, *names: str) -> None:
    folder = env.vault / ".index"
    folder.mkdir(exist_ok=True)
    for name in names:
        (folder / name).write_text("x", encoding="utf-8")


KEEP = ("memory.db", "docs.db", "messages.db", "activity.db", "applied.json", "trust.json")


def left(env: Env) -> list[str]:
    return sorted(p.name for p in (env.vault / ".index").iterdir())


def test_it_needs_legacy(env: Env) -> None:
    code, out = env.run("index", "clean", "--yes")
    assert code == 1 and "--legacy" in out


def test_yes_deletes_the_legacy_index_and_nothing_else(env: Env) -> None:
    seed(env, "index.db", "index.db-wal", "index.db-shm", *KEEP)
    code, out = env.run("index", "clean", "--legacy", "--yes")
    assert code == 0 and "deleted" in out
    assert set(left(env)) >= set(KEEP) and not any(n.startswith("index.db") for n in left(env))


def test_without_a_terminal_it_asks_for_yes(env: Env) -> None:
    seed(env, "index.db")
    code, out = env.run("index", "clean", "--legacy")
    assert code == 1 and "--yes" in out and "index.db" in left(env)


@pytest.mark.parametrize(("answer", "gone"), [("y\n", True), ("n\n", False)])
def test_in_a_terminal_it_confirms(env: Env, monkeypatch, answer: str, gone: bool) -> None:
    monkeypatch.setattr(_common, "interactive", lambda: True)
    monkeypatch.setattr("episteme.cli.index.interactive", lambda: True)
    seed(env, "index.db", "memory.db")
    code, _ = env.run("index", "clean", "--legacy", input=answer)
    assert (code == 0) is gone
    assert ("index.db" not in left(env)) is gone and "memory.db" in left(env)


def test_nothing_to_delete(env: Env) -> None:
    seed(env, "memory.db")
    code, out = env.run("index", "clean", "--legacy", "--yes")
    assert code == 0 and "nothing to delete" in out


def test_an_undeletable_file_is_an_error(env: Env, monkeypatch) -> None:
    from pathlib import Path

    seed(env, "index.db")

    def refuse(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(Path, "unlink", refuse)
    code, out = env.run("index", "clean", "--legacy", "--yes")
    assert code == 1 and "in use" in out


def test_without_a_vault_it_points_to_init(tmp_path, monkeypatch) -> None:
    env = make_env(tmp_path, monkeypatch)
    code, out = env.run("index", "clean", "--legacy", "--yes")
    assert code == 1 and "episteme init" in out
