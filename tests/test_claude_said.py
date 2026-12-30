"""``claude.said``: what ``claude`` wrote, safe for a terminal, on one line and cut."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from episteme.clients import claude


def test_a_failed_claude_error_has_no_control_characters_and_is_cut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_run(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 1, "", "\x1b[2Jbad\x07 " + "x" * 1000)

    monkeypatch.setattr(claude.subprocess, "run", fake_run)
    with pytest.raises(claude.ClaudeError) as err:
        claude.run(["plugin", "update"], tmp_path)
    text = str(err.value)
    assert "\x1b" not in text and "\x07" not in text
    assert text.endswith("\u2026") and len(text.partition("failed: ")[2]) == claude.SAID_LIMIT


@pytest.mark.parametrize(
    "cluster",
    [
        "a\u0301\u0323",  # a letter and two combining marks
        "e\u0301",  # a letter and its combining accent
        "\u2764\ufe0f",  # a heart and its variation selector
        "\U0001f44d\U0001f3fd",  # an emoji and its skin tone
        "\U0001f1e7\U0001f1f7",  # a flag: two regional indicators
        "\u1112\u1161\u11ab",  # a Hangul syllable as three jamo
    ],
)
@pytest.mark.parametrize("pad", range(8))
def test_the_cut_never_splits_a_grapheme(cluster: str, pad: int) -> None:
    start = claude.SAID_LIMIT - 1 - pad
    text = "a" * start + cluster + "b" * 50
    kept = claude.SAID_LIMIT - 1 if len(cluster) <= pad else start
    assert claude.said(text) == text[:kept] + "\u2026"


@pytest.mark.parametrize("char", ["^", "`"])
def test_a_run_of_modifier_symbols_is_cut_at_the_limit(char: str) -> None:
    assert claude.said(char * 350) == char * (claude.SAID_LIMIT - 1) + "\u2026"
    text = "syntax error: " + char * 300
    assert claude.said(text) == text[: claude.SAID_LIMIT - 1] + "\u2026"


@pytest.mark.parametrize(("out", "err"), [("real message\n", "\n"), ("real message", "  ")])
def test_a_blank_stderr_does_not_hide_stdout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, out: str, err: str
) -> None:
    monkeypatch.setattr(
        claude.subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(argv, 1, out, err)
    )
    with pytest.raises(claude.ClaudeError, match=r"failed: real message$"):
        claude.run(["plugin", "x"], tmp_path)
