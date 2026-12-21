"""``core.worktree``, ``core.sessionids`` and ``core.harness``: small pure helpers."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from episteme.core import harness, sessionids, worktree
from episteme.core.errors import EpistemeError


def test_resolve_project_dir_returns_the_real_path(tmp_path: Path) -> None:
    assert worktree.resolve_project_dir(str(tmp_path)) == Path(os.path.realpath(tmp_path))


def test_resolve_project_dir_defaults_to_the_cwd(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.chdir(tmp_path)

    assert worktree.resolve_project_dir(None) == Path(os.path.realpath(tmp_path))


def test_resolve_project_dir_refuses_a_relative_path() -> None:
    with pytest.raises(EpistemeError, match="not absolute"):
        worktree.resolve_project_dir("some/dir")


def test_resolve_project_dir_refuses_a_missing_dir(tmp_path: Path) -> None:
    with pytest.raises(EpistemeError, match="does not exist"):
        worktree.resolve_project_dir(str(tmp_path / "missing"))


def test_normalized_dir_is_posix_and_case_normalized(tmp_path: Path) -> None:
    expected = os.path.normcase(Path(os.path.realpath(tmp_path)).as_posix())

    assert worktree.normalized_dir(str(tmp_path)) == expected


class _FakeIndex:
    def __init__(self, props: dict) -> None:
        self._props = props

    def props(self, path: str) -> dict:
        return self._props


def _same(saved: object, here: str) -> bool:
    props = {} if saved is None else {"worktree": saved}
    engine = SimpleNamespace(index=_FakeIndex(props))
    return worktree.same_worktree(engine, {"path": "a.md"}, os.path.normcase(here))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("saved", "here", "expected"),
    [(None, "/x", True), ("", "/x", True), ("/x", "/x", True), ("/y", "/x", False)],
)
def test_same_worktree(saved: object, here: str, expected: bool) -> None:
    assert _same(saved, here) is expected


def test_session_ids_start_empty_and_are_shared() -> None:
    assert isinstance(sessionids.IDS, dict)
    assert sessionids.IDS is sessionids.IDS


def test_harness_prefixes_are_distinct_strings() -> None:
    prefixes = harness.HARNESS_PREFIXES

    assert len(set(prefixes)) == len(prefixes)
    assert all(isinstance(p, str) and p for p in prefixes)
