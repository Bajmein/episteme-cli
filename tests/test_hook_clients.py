"""``episteme hook``: what differs per client and the notices of a session start."""

from __future__ import annotations

import shutil

import pytest

from episteme.hooks import clients, dispatch, update


def test_claude_session_id_falls_back_to_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    assert clients.session_id("claude", {"session_id": "a"}) == "a"
    assert clients.session_id("claude", {}) is None
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "env")
    assert clients.session_id("claude", {}) == "env"


def test_agy_and_copilot_use_their_own_field_and_never_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "env")
    assert clients.session_id("agy", {"conversationId": "c", "session_id": "x"}) == "c"
    assert clients.session_id("agy", {"sessionId": "x"}) is None
    assert clients.session_id("copilot", {"sessionId": "s", "conversationId": "x"}) == "s"
    assert clients.session_id("copilot", {}) is None


@pytest.mark.parametrize(
    ("client", "event", "data", "expected"),
    [
        ("claude", "SessionStart", {"source": "startup"}, True),
        ("claude", "SessionStart", {"source": "clear"}, False),
        ("claude", "SessionStart", {}, False),
        ("agy", "SessionStart", {}, True),
        ("copilot", "sessionStart", {"source": "new"}, True),
        ("copilot", "sessionStart", {}, True),
        ("copilot", "userPromptSubmitted", {}, False),
        ("agy", "PreInvocation", {}, False),
    ],
)
def test_what_a_session_start_is_depends_on_the_client(
    client: str, event: str, data: dict, expected: bool
) -> None:
    assert clients.is_startup(client, event, data) is expected


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["/usr/bin/agy", "-p", "x"], False),
        (["/usr/bin/agy", "--print=x"], False),
        (["/usr/bin/agy", "acp"], False),
        (["/usr/bin/agy"], True),
    ],
)
def test_agy_is_interactive_without_a_headless_flag(
    monkeypatch: pytest.MonkeyPatch, argv: list[str], expected: bool
) -> None:
    monkeypatch.setattr(clients, "_ancestors", lambda: iter([["sh"], argv]))
    assert clients.agy_interactive() is expected


def test_agy_is_not_interactive_without_an_agy_above(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clients, "_ancestors", lambda: iter([["sh"]]))
    assert clients.agy_interactive() is False


def _tag(monkeypatch: pytest.MonkeyPatch, tag: str | None) -> None:
    """The newest tag GitHub would answer, and where episteme is on the PATH."""
    monkeypatch.setattr(update, "latest_tag", lambda: tag)
    monkeypatch.setenv("EPISTEME_UPDATE_HINT", "do it")
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/episteme")


def test_startup_says_when_episteme_is_not_on_the_path(monkeypatch: pytest.MonkeyPatch) -> None:
    _tag(monkeypatch, None)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert any("no está en el PATH" in n for n in dispatch._startup_notices(()))


def test_the_missing_path_notice_pins_the_newest_tag(monkeypatch: pytest.MonkeyPatch) -> None:
    _tag(monkeypatch, "v999.0.0")
    monkeypatch.setattr(shutil, "which", lambda name: None)
    notices = dispatch._startup_notices(())
    assert f"{update.INSTALL_HINT}@v999.0.0" in notices[0]


def test_startup_is_quiet_when_everything_is_there(monkeypatch: pytest.MonkeyPatch) -> None:
    _tag(monkeypatch, None)
    assert dispatch._startup_notices(()) == []


def test_startup_names_an_active_component_that_is_not_installed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _tag(monkeypatch, None)
    assert dispatch._startup_notices(("docs",)) == ["falta el componente docs: episteme add docs"]
    groups = ("agentic", "python", "rust", "git", "channel")  # plugins only: no package to miss
    assert dispatch._startup_notices(groups) == []


def test_startup_announces_a_newer_release(monkeypatch: pytest.MonkeyPatch) -> None:
    _tag(monkeypatch, "v999.0.0")
    (notice,) = dispatch._startup_notices(())
    assert notice.startswith("episteme v999.0.0 disponible (tienes v")
    assert notice.endswith(": do it")
