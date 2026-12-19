"""``Engine`` read and search paths that every component shares, called directly (no server)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from episteme.core.engine import Engine
from episteme.core.errors import EpistemeError
from episteme.core.filters import SearchFilters

A = "memory/fabrik/decisions/2026-10-02-serena-ty.md"
B = "docs/claude-code/context-window.md"
NOTE = "docs/outline-note.md"
BODY = "\n".join(
    ["---", "title: Outline note", "---", "# Top", "intro", "## A", "a text", "### A1",
     "a1 text", "## B", "b text", ""]
)


@pytest.fixture
def engine(vault: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Engine]:
    monkeypatch.setenv("EPISTEME_TODAY", "2026-10-22")
    (vault / NOTE).write_text(BODY, encoding="utf-8", newline="")
    eng = Engine(vault, "fabrik")
    try:
        with eng.session():
            yield eng
    finally:
        eng.index.close()


def _code(call, *args, **kwargs) -> str:
    with pytest.raises(EpistemeError) as err:
        call(*args, **kwargs)
    return err.value.code


# -- read_many -----------------------------------------------------------------------------


def test_read_many_reads_each_note_and_reports_the_one_that_fails(engine: Engine) -> None:
    res = engine.read_many([A, "no-such-note-zzz", B, "2026-10-02-serena-ty"])
    assert [n.get("path") for n in res["notes"]] == [A, None, B]
    assert set(res["notes"][1]) == {"note", "error"}
    assert res["notes"][1]["error"].startswith("not_found:")
    assert "pending" not in res


def test_read_many_outline_and_content_false(engine: Engine) -> None:
    assert all(n["outline"] for n in engine.read_many([A, B], outline=True)["notes"])
    bare = engine.read_many([A, B], content=False)["notes"]
    assert all(n["content"] == "" and n["outline"] for n in bare)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"notes": []},
        {"notes": ["a"] * 21},
        {"notes": [A], "heading": "Decisión"},
        {"notes": [A], "lines": "1-3"},
        {"notes": [A], "content": False, "outline": False},
    ],
)
def test_read_many_refuses_bad_arguments(engine: Engine, kwargs: dict) -> None:
    assert _code(engine.read_many, **kwargs) == "invalid_argument"


def test_read_many_leaves_the_rest_pending_at_the_output_cap(
    engine: Engine, vault: Path
) -> None:
    big = []
    for n in range(3):
        line = f"palabra{n} " * 9 + "\n"
        rel = f"docs/big-{n}.md"
        (vault / rel).write_text(f"# Big {n}\n\n" + line * (19_000 // len(line)), encoding="utf-8")
        big.append(rel)
    engine.index.refresh()

    res = engine.read_many([*big, A])

    assert [n["path"] for n in res["notes"]] == big[:2]
    assert res["pending"] == [big[2], A]
    assert res["note"].startswith("Output limit reached")
    assert len(json.dumps(res, ensure_ascii=False)) < 60_000
    assert "pending" not in engine.read_many(res["pending"])


# -- read: outline and ranges --------------------------------------------------------------


def test_read_whole_note_outline_has_the_end_of_each_section(engine: Engine) -> None:
    res = engine.read(NOTE)
    ends = {o["text"]: (o["line"], o["end"]) for o in res["outline"]}
    assert ends == {"Top": (4, 11), "A": (6, 9), "A1": (8, 9), "B": (10, 11)}
    assert "range" not in res


def test_read_lines_and_heading_give_a_range_and_no_outline(engine: Engine) -> None:
    by_lines = engine.read(NOTE, lines="5-6")
    assert "outline" not in by_lines and by_lines["range"] == "5-6"
    by_heading = engine.read(NOTE, heading="A")
    assert by_heading["range"] == "6-9" and by_heading["content"].startswith("## A")
    assert len(engine.read(NOTE, lines="5-6", outline=True)["outline"]) == 4
    plain = engine.read(NOTE, outline=False)
    assert "outline" not in plain and "intro" in plain["content"]


def test_read_a_single_line_range(engine: Engine) -> None:
    assert engine.read(NOTE, lines="5")["range"] == "5-5"


def test_read_content_false_returns_only_the_outline(engine: Engine) -> None:
    res = engine.read(NOTE, content=False)
    assert res["content"] == "" and res["truncated"] is False
    assert res["frontmatter"]["title"] == "Outline note" and len(res["outline"]) == 4


@pytest.mark.parametrize("args", [{"heading": "A"}, {"lines": "1-2"}, {"outline": False}])
def test_read_content_false_conflicts(engine: Engine, args: dict) -> None:
    with pytest.raises(EpistemeError, match="content=false returns only the outline"):
        engine.read(NOTE, content=False, **args)


@pytest.mark.parametrize(
    ("lines", "text"),
    [
        ("ten", 'lines must look like "10-40"'),
        ("0-3", "is not a valid 1-based range"),
        ("6-3", "is not a valid 1-based range"),
        ("99-120", "starts after the end of the note"),
    ],
)
def test_read_refuses_a_bad_range(engine: Engine, lines: str, text: str) -> None:
    with pytest.raises(EpistemeError, match=text) as err:
        engine.read(NOTE, lines=lines)
    assert err.value.code == "invalid_argument"


def test_read_an_unknown_heading_lists_the_headings(engine: Engine) -> None:
    with pytest.raises(EpistemeError, match=r'no heading "Nope".*"Top", "A", "A1", "B"') as err:
        engine.read(NOTE, heading="Nope")
    assert err.value.code == "not_found"


def test_read_refuses_heading_with_lines(engine: Engine) -> None:
    assert _code(engine.read, NOTE, heading="A", lines="1-2") == "invalid_argument"


# -- credentials in notes ------------------------------------------------------------------


def test_read_many_and_search_warn_without_redacting_when_a_note_holds_a_key(
    engine: Engine, vault: Path
) -> None:
    token = "gl" + "pat-" + "aB3dE5fG7hJ9kL1mN3pQ"
    note = vault / "docs" / "zorbclave.md"
    note.write_text(f"# Zorbclave\n\nDeploy con {token} aquí.\n", encoding="utf-8", newline="")
    engine.index.refresh()

    read = engine.read("docs/zorbclave.md")
    many = engine.read_many(["docs/zorbclave.md"])
    found = engine.search("zorbclave")

    assert read["warnings"] == ["GitLab token in docs/zorbclave.md"]
    assert token in read["content"]
    assert many["notes"][0]["warnings"] == read["warnings"]
    assert found["warnings"] == read["warnings"]


def test_read_and_search_have_no_warnings_when_notes_are_clean(engine: Engine) -> None:
    found = engine.search("watchdog")
    read = engine.read(found["results"][0]["path"])

    assert "warnings" not in found
    assert "warnings" not in read


# -- links ---------------------------------------------------------------------------------


def test_links_refuses_a_bad_direction_or_depth(engine: Engine) -> None:
    assert _code(engine.links, "hooks-reference", "sideways") == "invalid_argument"
    assert _code(engine.links, "hooks-reference", "both", 9) == "invalid_argument"
    assert _code(engine.links, "hooks-reference", "both", 0) == "invalid_argument"


def test_links_of_a_note_have_backlinks(engine: Engine) -> None:
    res = engine.links("hooks-reference", "in")
    assert res["backlinks"] and res["outgoing"] == []


# -- search: arguments ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"query": "x", "limit": 500},
        {"query": "x", "limit": 0},
        {"query": "x", "match": "some"},
        {"query": "   "},
        {"query": "***"},
        {},
    ],
)
def test_search_refuses_bad_arguments(engine: Engine, kwargs: dict) -> None:
    assert _code(engine.search, **kwargs) == "invalid_argument"


def test_search_refuses_an_unknown_zone(engine: Engine) -> None:
    with pytest.raises(EpistemeError, match=r'unknown zone "nope". Use one of:'):
        engine.search("serena", SearchFilters(zone="nope"))


# -- search: hints for values nothing has --------------------------------------------------


def test_search_hints_name_the_values_the_vault_has(engine: Engine) -> None:
    res = engine.search(None, SearchFilters(type="decison"))
    assert res["total"] == 0
    assert 'no note has type "decison". Types in the vault:' in res["hints"][0]
    assert "decision" in res["hints"][0]

    res = engine.search("serena", SearchFilters(project="fabrk"))
    assert 'no note has project "fabrk". Projects in the vault: ' in res["hints"][0]
    assert "fabrik" in res["hints"][0]

    res = engine.search("serena", SearchFilters(status="activo"))
    assert 'no note has status "activo"' in res["hints"][0]
    assert '"any" includes superseded and archived.' in res["hints"][0]


def test_search_hints_similar_and_unknown_tags(engine: Engine) -> None:
    res = engine.search("serena", SearchFilters(tags=["pieza/serenaa"]))
    assert 'no note has tag "pieza/serenaa". Similar tags: pieza/serena,' in res["hints"][0]
    res = engine.search("serena", SearchFilters(tags=["qqqqqqqq"]))
    assert res["hints"] == ['no note has tag "qqqqqqqq".']


def test_search_hints_an_empty_path(engine: Engine) -> None:
    res = engine.search("serena", SearchFilters(path="memoria"))
    assert res["hints"] == [
        'no note under "memoria". Zones: docs/claude-code, memory, planes, plans, sesiones.'
    ]


def test_search_without_matches_says_search_is_literal(engine: Engine) -> None:
    assert engine.search("zzzxxyy")["hints"][0].startswith("Nothing matches. search is literal")
    assert "hints" not in engine.search("serena")


def test_search_hints_the_filter_that_matches_nothing_alone(engine: Engine) -> None:
    res = engine.search(
        None, SearchFilters(priority_min=5, linked_to="hooks-reference", valid="expired")
    )
    assert res["total"] == 0 and res["hints"]


# -- search: priority, validity and links --------------------------------------------------


def test_search_priority_min_keeps_the_important_notes(engine: Engine) -> None:
    res = engine.search(None, SearchFilters(priority_min=5))
    assert res["results"] and all(r["priority"] >= 5 for r in res["results"])


def test_search_valid_splits_current_from_expired(engine: Engine) -> None:
    def total(**kw: object) -> int:
        return engine.search(None, SearchFilters(zone="memory", **kw), limit=100)["total"]

    assert total(valid="current") + total(valid="expired") == total()


def test_search_linked_to_lists_notes_that_link_to_or_from_it(engine: Engine) -> None:
    res = engine.search(None, SearchFilters(linked_to="hooks-reference"))
    paths = {r["path"] for r in res["results"]}
    assert "docs/claude-code/README.index.md" in paths
    assert "docs/claude-code/hooks-reference.md" not in paths


def test_search_linked_to_an_unknown_note_is_not_found(engine: Engine) -> None:
    assert _code(engine.search, None, SearchFilters(linked_to="nope-nothing")) == "not_found"


@pytest.mark.parametrize("bad", [{"priority_min": 9}, {"priority_min": 0}, {"valid": "old"}])
def test_search_refuses_filter_values_out_of_range(engine: Engine, bad: dict) -> None:
    assert _code(engine.search, None, SearchFilters(**bad)) == "invalid_argument"


def test_search_project_also_sees_the_shared_memories(engine: Engine) -> None:
    res = engine.search(None, SearchFilters(project="fabrik"), limit=100)
    shared = engine.search(None, SearchFilters(project="_shared"), limit=100)
    assert {r["path"] for r in shared["results"]} <= {r["path"] for r in res["results"]}


def test_search_refuses_too_many_tags(engine: Engine) -> None:
    tags = [f"t{n}" for n in range(51)]
    assert _code(engine.search, None, SearchFilters(tags=tags)) == "invalid_argument"
