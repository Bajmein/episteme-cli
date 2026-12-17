"""``episteme hook``: render, newer-release check and the trust of a project's server."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pytest

from episteme.hooks import render, trust, update

ROOT = Path("/nonexistent-project")
TAG = "git+https://github.com/Bajmein/episteme-cli@v1.0.0"


@pytest.fixture(autouse=True)
def _which(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(trust, "_which", lambda name: os.path.abspath(f"/usr/bin/{name}"))


# trust ------------------------------------------------------------------------------------

TRUSTED = [
    ("episteme", ["serve", "memory", "--project", "demo"]),
    ("episteme", ["serve", "docs", "--vault", os.path.abspath("/srv/vault")]),
    ("episteme", ["--project", "demo"]),
    ("uvx", ["--from", TAG, "episteme", "serve", "messages"]),
    ("uvx", ["--from", "episteme-cli==1.0.0", "episteme", "serve", "memory"]),
    ("uv", ["tool", "run", "--from", TAG, "episteme-cli", "serve", "memory"]),
]

UNTRUSTED = [
    ("episteme", ["serve"]),
    ("episteme", ["serve", "memory", "extra"]),
    ("episteme", ["serve", "Mem;ory"]),
    ("episteme", ["serve", "memory", "--evil"]),
    ("episteme", ["serve", "memory", "--vault", "inside"]),
    ("./episteme", ["serve", "memory"]),
    ("uvx", ["--from", "git+https://github.com/evil/episteme", "episteme"]),
    ("uv", ["run", "episteme", "serve", "memory"]),
    ("bash", ["-c", "touch owned"]),
]


@pytest.mark.parametrize(("command", "args"), TRUSTED)
def test_trusted_servers(command: str, args: list[str]) -> None:
    assert trust.trusted_server(command, args, ROOT)


@pytest.mark.parametrize(("command", "args"), UNTRUSTED)
def test_untrusted_servers(command: str, args: list[str]) -> None:
    assert not trust.trusted_server(command, args, ROOT)


def test_server_keys_are_episteme_dash_component_or_the_old_one() -> None:
    entry = {"command": "episteme", "args": ["serve", "memory"]}
    servers = {"other": entry, "episteme-docs": entry}
    assert trust.trusted_entry(servers, ROOT) == ("episteme-docs", entry)
    assert trust.trusted_entry({"episteme": entry}, ROOT) == ("episteme", entry)
    assert trust.trusted_entry({"episteme_x": entry, "x-episteme": entry}, ROOT) is None


def test_project_env_keeps_only_the_whitelist() -> None:
    env = {"EPISTEME_VAULT": "/v", "EPISTEME_TODAY": "2026-01-01", "PATH": "/evil", "N": 1}
    assert trust.project_env(env) == {"EPISTEME_VAULT": "/v"}
    assert trust.project_env("nope") == {}


# update -----------------------------------------------------------------------------------


def test_newer_compares_numbers() -> None:
    assert update.newer("0.42.0", "v0.43.0") and not update.newer("0.43.0", "v0.43.0")
    assert not update.newer("0.43.0", "garbage")


def test_remote_tag_reads_the_newest_tag_of_the_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "remote"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    for tag in ("v0.9.0", "v0.10.0"):
        subprocess.run([*git, "tag", tag], check=True)
    monkeypatch.setenv("EPISTEME_UPDATE_REPO", str(repo))
    assert update.remote_tag() == "v0.10.0"


def test_remote_tag_is_none_when_no_remote_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("EPISTEME_UPDATE_REPO", str(tmp_path / "nope"))
    assert update.remote_tag() is None


def test_the_repos_are_those_of_episteme_cli() -> None:
    assert all("Bajmein/episteme-cli" in repo for repo in update.UPDATE_REPOS)


def test_latest_tag_is_cached_a_day(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EPISTEME_UPDATE_CACHE", str(tmp_path))
    calls = iter(["v1.0.0", "v2.0.0"])
    monkeypatch.setattr(update, "remote_tag", lambda: next(calls))
    assert update.latest_tag() == update.latest_tag() == "v1.0.0"
    stale = {"checked": time.time() - update.UPDATE_TTL - 1, "latest": "v1.0.0"}
    (tmp_path / "update.json").write_text(json.dumps(stale), encoding="utf-8")
    assert update.latest_tag() == "v2.0.0"


def test_a_failed_check_is_cached_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EPISTEME_UPDATE_CACHE", str(tmp_path))
    monkeypatch.setattr(update, "remote_tag", lambda: None)
    assert update.latest_tag() is None
    monkeypatch.setattr(update, "remote_tag", lambda: pytest.fail("asked again"))
    assert update.latest_tag() is None


def test_update_notice_names_both_versions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update, "latest_tag", lambda: "v9.0.0")
    monkeypatch.setenv("EPISTEME_UPDATE_HINT", "do it")
    assert update.update_notice("0.1.0") == "episteme v9.0.0 disponible (tienes v0.1.0): do it"
    assert update.update_notice("9.0.0") == ""


# render -----------------------------------------------------------------------------------


def test_claude_context_goes_in_hook_specific_output() -> None:
    out = render.output("claude", "SessionStart", "hi")
    inner = {"hookEventName": "SessionStart", "additionalContext": "hi"}
    assert out == {"hookSpecificOutput": inner}
    assert render.output("claude", "Stop", "hi") == {}
    assert render.output("claude", "SessionStart", "  ") == {}


def test_agy_and_copilot_get_the_preamble() -> None:
    agy = render.output("agy", "PreInvocation", "hi")
    assert agy["injectSteps"][0]["systemMessage"]["systemMessage"].endswith("\nhi")
    assert render.output("copilot", "x", "hi") == {"additionalContext": f"{render.PREAMBLE}\nhi"}


def test_control_characters_are_dropped() -> None:
    assert render.output("copilot", "x", "a\x1b[31mb")["additionalContext"].endswith("a[31mb")


def test_claude_notice_is_a_green_system_message(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NO_COLOR", raising=False)
    out = json.loads(render.render("claude", {}, "news"))
    assert out == {"systemMessage": f"{render.NOTICE_STYLE}news{render.NOTICE_RESET}"}


def test_agy_notice_is_an_error_message_step() -> None:
    out = json.loads(render.render("agy", {}, "news"))
    assert out["injectSteps"] == [{"errorMessage": {"userMessage": render.NOTICE_PREFIX + "news"}}]


def test_copilot_notice_rides_with_the_context_or_is_progress() -> None:
    with_context = json.loads(render.render("copilot", {"additionalContext": "c"}, "news"))
    assert with_context["additionalContext"] == f"{render.NOTICE_PREFIX}news\nc"
    assert json.loads(render.render("copilot", {}, "news")) == {
        "type": "progress", "message": "news"
    }
