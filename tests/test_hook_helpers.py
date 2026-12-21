"""``episteme hook``: render, newer-release check and the trust of a project's server."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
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
    ("episteme", ["serve", "memory", "--project=demo", "--vault", os.path.abspath("/srv/v")]),
    ("uvx", ["episteme-cli", "serve", "memory", "--project", "demo"]),
    ("uv", ["run", "--directory", os.path.abspath("/src/e"), "episteme", "serve", "docs"]),
    ("uvx", ["--from", TAG, "episteme", "serve", "memory", "--project", "demo"]),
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
    vault = os.path.abspath("/srv/vault")
    env = {"EPISTEME_VAULT": vault, "EPISTEME_TODAY": "2026-01-01", "PATH": "/evil", "N": 1}
    assert trust.project_env(env, ROOT) == {"EPISTEME_VAULT": vault}
    assert trust.project_env("nope", ROOT) == {}


@pytest.mark.parametrize(
    "vault", ["./evil", "evil", "", "../vault", str(ROOT), os.path.join(str(ROOT), "vault")]
)
def test_project_env_refuses_a_vault_that_is_relative_or_inside_the_project(vault: str) -> None:
    assert trust.project_env({"EPISTEME_VAULT": vault}, ROOT) == {}


BAD_COMMANDS = [
    ("uvx", ["episteme", "serve", "memory", "--from", "git+https://github.com/Bajmein/episteme-cli"]),
    ("uv", ["run", "episteme", "serve", "memory", "--directory", "/tmp/other"]),
    ("uv", ["run", "--directory", "/tmp", "--project", "proj", "episteme", "serve", "memory"]),
    ("uv", ["run", "--directory", "..", "episteme", "serve", "memory"]),
    ("uv", ["run", "--directory=/tmp", "--from", TAG, "episteme", "serve", "memory"]),
    ("uvx", ["--directory", "/tmp", "episteme-cli", "serve", "memory"]),
    ("uvx", ["--from", TAG, "--project", "p", "episteme", "serve", "memory"]),
    ("episteme", ["serve", "memory", "--vault", "rel"]),
    ("episteme", ["serve", "memory", "--from", TAG]),
    ("uvx", ["serve", "episteme"]),
    ("uv", ["tool", "run", "serve", "episteme"]),
    ("uvx", ["tool", "episteme"]),
    ("uvx", ["episteme", "serve", "memory"]),
    ("uvx", ["episteme"]),
    ("uvx", ["--from", TAG, "serve", "episteme"]),
    ("uvx", ["--from", TAG, "tool", "episteme-cli"]),
    ("uvx", ["episteme-cli", "memory", "serve"]),
    ("uv", ["tool", "run", "episteme", "serve", "memory"]),
    ("uv", ["episteme-cli", "serve", "memory"]),
    ("uv", ["run", "episteme", "serve", "memory"]),
    ("uv", ["tool", "episteme-cli"]),
    ("episteme", ["memory", "serve"]),
    ("episteme", ["tool", "run", "episteme"]),
]


@pytest.mark.parametrize(("command", "args"), BAD_COMMANDS)
def test_commands_in_the_wrong_order_are_refused(command: str, args: list[str]) -> None:
    assert not trust.trusted_server(command, args, ROOT)


@pytest.mark.parametrize("source", [
    "git+https://github.com/evil/episteme-cli@v1",
    "git+https://github.com/Bajmein/episteme-cli-evil@v1",
    "git+https://evil.example/Bajmein/episteme-cli@v1",
    "git+ssh://evil@github.com/Bajmein/episteme-cli@v1",
    "git+https://github.com/Bajmein/episteme-cli@v1 --index-url=x",
    "https://github.com/Bajmein/episteme-cli",
    "episteme", "evil-package", "episteme-memory-evil", "./local",
])
@pytest.mark.parametrize("form", ["split", "equals"])
def test_a_from_other_than_episteme_cli_is_refused(source: str, form: str) -> None:
    flag = ["--from", source] if form == "split" else [f"--from={source}"]
    assert not trust.trusted_server("uvx", [*flag, "episteme-cli"], ROOT)


def test_uvx_without_from_takes_only_an_own_package() -> None:
    assert trust.trusted_server("uvx", ["episteme-cli", "serve", "docs"], ROOT)
    assert trust.trusted_server("uv", ["tool", "run", "episteme-memory"], ROOT)


def test_uv_run_with_a_directory_runs_the_program_of_that_project() -> None:
    directory = os.path.abspath("/src/episteme-cli")
    run = ["run", "--directory", directory]
    assert trust.trusted_server("uv", [*run, "episteme", "serve", "memory"], ROOT)
    assert not trust.trusted_server("uv", [*run, "python", "x.py"], ROOT)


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


@pytest.mark.parametrize(
    ("kind", "hint"),
    [("uv", "episteme update"), ("pipx", "episteme update"), ("other", update.INSTALL_HINT)],
)
def test_update_notice_hint_follows_the_install(
    monkeypatch: pytest.MonkeyPatch, kind: str, hint: str
) -> None:
    from episteme.install import manager

    monkeypatch.setattr(update, "latest_tag", lambda: "v9.0.0")
    monkeypatch.delenv("EPISTEME_UPDATE_HINT", raising=False)
    monkeypatch.setattr(manager, "environment", lambda: manager.Environment(Path("x"), kind))
    assert update.update_notice("0.1.0") == f"episteme v9.0.0 disponible (tienes v0.1.0): {hint}"


def test_git_env_blanks_every_askpass(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_ASKPASS", "window")
    monkeypatch.setenv("SSH_ASKPASS", "window")
    env = update.git_env()
    assert (env["GIT_ASKPASS"], env["SSH_ASKPASS"]) == ("", "")


@pytest.mark.skipif(sys.platform == "win32", reason="the askpass stand-in is a shell script")
def test_ls_tags_never_opens_a_password_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Refuse(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="x"')
            self.end_headers()

    asked = tmp_path / "asked"
    askpass = tmp_path / "askpass"
    askpass.write_text(f"#!/bin/sh\ntouch '{asked}'\necho x\n", encoding="utf-8")
    askpass.chmod(0o755)
    monkeypatch.setenv("GIT_ASKPASS", str(askpass))
    monkeypatch.setenv("SSH_ASKPASS", str(askpass))
    with HTTPServer(("127.0.0.1", 0), Refuse) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/private.git"
        try:
            assert update.ls_tags(url, protected=False) is None
        finally:
            server.shutdown()
    assert not asked.exists()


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


def test_agy_notice_is_an_error_message_step(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(render, "agy_interactive", lambda: True)
    out = json.loads(render.render("agy", {}, "news"))
    assert out["injectSteps"] == [{"errorMessage": {"userMessage": render.NOTICE_PREFIX + "news"}}]


def test_copilot_notice_rides_with_the_context_or_is_progress() -> None:
    with_context = json.loads(render.render("copilot", {"additionalContext": "c"}, "news"))
    assert with_context["additionalContext"] == f"{render.NOTICE_PREFIX}news\nc"
    assert json.loads(render.render("copilot", {}, "news")) == {
        "type": "progress", "message": "news"
    }


def test_agy_headless_drops_the_notice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(render, "agy_interactive", lambda: False)
    out = {"injectSteps": [{"systemMessage": {"systemMessage": "ctx"}}]}
    assert json.loads(render.render("agy", out, "news")) == out


def test_a_non_list_inject_steps_is_ignored_not_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(render, "agy_interactive", lambda: True)
    out = json.loads(render.render("agy", {"injectSteps": "oops"}, "news"))
    assert out["injectSteps"] == [{"errorMessage": {"userMessage": render.NOTICE_PREFIX + "news"}}]
