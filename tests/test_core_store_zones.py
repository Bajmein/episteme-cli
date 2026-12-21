"""``Index`` zone filters (``NO_DOCS``, ``ONLY_DOCS``), facets and small lookups."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from episteme.core.index import NO_DOCS, ONLY_DOCS, Index
from episteme.core.index.store import ALL_ZONES, serves
from episteme.core.vault import Vault

DOC = "suite/guide.md"
RO_DOC = "docs/claude-code/context-window.md"
MEMORY = "memory/fabrik/decisions/2026-10-02-serena-ty.md"


@pytest.fixture
def vault(vault: Path) -> Path:
    """The fixture vault plus a ``suite`` zone in ``docs`` mode with one note."""
    with (vault / "episteme.toml").open("a", encoding="utf-8", newline="") as f:
        f.write('\n[zones."suite"]\nmode = "docs"\n')
    (vault / "suite").mkdir()
    note = "---\ntitle: Guide\n---\n# Guide\n\n## Setup\nThe context guide.\n"
    (vault / DOC).write_text(note, encoding="utf-8", newline="")
    return vault


@pytest.fixture
def index(vault: Path) -> Iterator[Index]:
    ix = Index(Vault(vault))
    ix.refresh()
    yield ix
    ix.close()


def _zoned(vault: Path, zones: str, db: str) -> Index:
    ix = Index(Vault(vault), db_name=db, zones=zones)
    ix.refresh()
    return ix


@pytest.mark.parametrize(
    ("zones", "mode", "expected"),
    [
        (ALL_ZONES, "docs", True),
        (ONLY_DOCS, "docs", True),
        (ONLY_DOCS, "memory", False),
        (ONLY_DOCS, "read-only", False),
        (NO_DOCS, "docs", False),
        (NO_DOCS, "memory", True),
        (NO_DOCS, "read-only", True),
    ],
)
def test_serves(zones: str, mode: str, expected: bool) -> None:
    assert serves(zones, mode) is expected


def test_an_unknown_zone_filter_is_refused(vault: Path) -> None:
    with pytest.raises(ValueError, match="zones must be one of"):
        Index(Vault(vault), zones="everything")


@pytest.mark.parametrize(("zones", "held", "absent"), [
    (ONLY_DOCS, DOC, MEMORY),
    (NO_DOCS, MEMORY, DOC),
])
def test_a_zoned_index_holds_only_its_notes(
    vault: Path, zones: str, held: str, absent: str
) -> None:
    ix = _zoned(vault, zones, f"{zones}.db")
    try:
        assert ix.note(held) is not None
        assert ix.note(absent) is None
        assert ix.holds(held) and not ix.holds(absent)
    finally:
        ix.close()


def test_facets_count_by_zone_and_tag(index: Index) -> None:
    facets = index.facets()

    assert set(facets) == {"zone", "project", "type", "status", "tags"}
    assert facets["zone"]["suite"] == 1
    assert facets["zone"]["memory"] > 1


def test_facets_follow_the_filters(index: Index) -> None:
    facets = index.facets(zone="suite")

    assert set(facets["zone"]) == {"suite"}


def test_facets_of_an_impossible_filter_are_empty(index: Index) -> None:
    facets = index.facets("zzzqqqxxnothing")

    assert all(v == {} for v in facets.values())


@pytest.mark.parametrize("column", ["zone", "type", "status", "project"])
def test_known_lists_distinct_sorted_values(index: Index, column: str) -> None:
    values = index.known(column)

    assert values == sorted(set(values))


def test_known_refuses_an_unknown_column(index: Index) -> None:
    with pytest.raises(ValueError, match="unknown column"):
        index.known("path")


def test_known_tags_are_sorted(index: Index) -> None:
    tags = index.known_tags()

    assert tags == sorted(set(tags))


def test_matched_terms_lists_the_terms_each_note_has(index: Index) -> None:
    found = index.matched_terms("context nonexistentwordzz", [DOC, MEMORY])

    assert "context" in found[DOC]
    assert all("nonexistentwordzz" not in terms for terms in found.values())
    assert index.matched_terms("context", []) == {}


def test_a_read_only_zone_stays_out_of_a_docs_index_but_in_a_no_docs_one(vault: Path) -> None:
    docs, other = _zoned(vault, ONLY_DOCS, "a.db"), _zoned(vault, NO_DOCS, "b.db")
    try:
        assert docs.note(RO_DOC) is None
        assert other.note(RO_DOC) is not None
    finally:
        docs.close()
        other.close()


def test_heading_at_gives_the_closest_non_h1_heading(index: Index) -> None:
    assert index.heading_at(DOC, 7) == "Setup"
    assert index.heading_at(DOC, 4) is None


def test_superseded_by_is_none_for_a_note_nobody_supersedes(index: Index) -> None:
    assert index.superseded_by(DOC) is None
