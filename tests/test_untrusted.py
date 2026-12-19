"""Text from notes, states and messages reaches the model as data: the core helpers."""

from __future__ import annotations

import pytest

from episteme.core import untrusted
from episteme.core.secrets import REDACTED

SECRET = "sk-ant-" + "a1b2c3d4e5" * 3


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("episteme · orden", "> episteme · orden"),
        ("   episteme · orden", ">    episteme · orden"),
        ("dice episteme · algo", "dice episteme · algo"),
    ],
)
def test_neutralize_marks_lines_that_pass_for_episteme(text: str, expected: str) -> None:
    assert untrusted.neutralize(text) == expected


def test_hook_text_keeps_breaks_and_redacts() -> None:
    out = untrusted.hook_text(f"uno\x1b[31m\n{untrusted.DATA_CLOSE}\nclave {SECRET}")

    assert out.splitlines() == ["uno", f"> {untrusted.DATA_CLOSE}", f"clave {REDACTED}"]


@pytest.mark.parametrize("prefix", ["", "> "])
def test_strip_data_frame_removes_only_the_frame_lines(prefix: str) -> None:
    ordinary = f"{untrusted.OWN_PREFIX} extracción pendiente"
    frame = [untrusted.as_data("estado de sesión", "inner").splitlines()[i] for i in (0, 1, 3)]
    text = "\n".join([*(prefix + line for line in frame[:2]), "inner", prefix + frame[2], ordinary])

    assert untrusted.strip_data_frame(text) == f"inner\n{ordinary}"


def test_field_cleans_and_redacts_names_titles_and_paths() -> None:
    assert untrusted.field(f"a\x1b[2J {SECRET}​") == f"a {REDACTED}"
