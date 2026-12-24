"""Adversarial cases for ``add`` and ``remove`` (M4.2): the round trip on odd files, the base
block's lifetime, the clone's config, tags and the hidden command."""

# ruff: noqa: F811
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from cli_env import PERMISSIONS, Env
from test_cli_add_remove import (  # noqa: F401
    TEMPLATES,
    FakeClaude,
    Machine,
    add,
    config_text,
    dump,
    env,
    fake,
    machine,
    module_repo,
    read,
    snapshot,
)
from test_install import make_repo

from episteme.cli import _activate
from episteme.clients import claude
from episteme.core import project_config
from episteme.install import tags

FILES = (".mcp.json", ".agents/mcp_config.json", ".github/mcp.json", ".agents/hooks.json")
LOCAL = ".claude/settings.local.json"


def put(env: Env, rel: str, text: str) -> None:
    path = env.project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def roundtrip(env: Env, *names: str) -> None:
    before = snapshot(env)
    for name in names:
        assert env.run("add", name)[0] == 0
    for name in reversed(names):
        assert env.run("remove", name)[0] == 0
    assert snapshot(env) == before


@pytest.mark.parametrize("rel", FILES)
@pytest.mark.parametrize(
    "text",
    [
        "{}",
        "{}\n",
        "",
        '{\n\t"mine": {\n\t\t"a": 1\n\t}\n}\n',
        '{\r\n  "mine": 1\r\n}\r\n',
        '{\n    "mine": "ñandú"\n}',
        '{"mine":1}',
    ],
    ids=["empty-obj", "empty-obj-nl", "empty-file", "tabs", "crlf", "no-final-newline", "compact"],
)
def test_the_round_trip_on_odd_files(env: Env, fake: FakeClaude, rel: str, text: str) -> None:
    put(env, rel, text)
    roundtrip(env, "memory", "docs")


def test_the_persons_own_entry_with_our_name_comes_back(env: Env, fake: FakeClaude) -> None:
    mine = {"mcpServers": {"episteme-memory": {"command": "mine"}}}
    put(env, ".mcp.json", dump(mine))
    put(env, ".agents/mcp_config.json", dump(mine))
    roundtrip(env, "memory")


def test_a_permission_the_person_already_had_is_not_removed(env: Env, fake: FakeClaude) -> None:
    mine = {"permissions": {"deny": ["Bash(obsidian *)", "Read(~/.episteme/**)"]}}
    put(env, LOCAL, dump(mine))
    env.run("add", "memory")
    env.run("remove", "memory")
    assert read(env, LOCAL) == mine


def test_add_twice_then_remove_once_leaves_nothing(env: Env, fake: FakeClaude) -> None:
    before = snapshot(env)
    for _ in range(2):
        assert env.run("add", "memory")[0] == 0
    assert env.run("remove", "memory")[0] == 0
    assert snapshot(env) == before


def test_remove_twice_is_harmless(env: Env, fake: FakeClaude) -> None:
    before = snapshot(env)
    env.run("add", "docs")
    env.run("remove", "docs")
    assert env.run("remove", "docs")[0] == 0
    assert snapshot(env) == before


@pytest.mark.parametrize("group", project_config.PLUGIN_ONLY)
def test_the_base_block_goes_only_with_the_last_component(
    env: Env, fake: FakeClaude, group: str
) -> None:
    deny = "Read(~/.episteme/**)"
    assert not (env.project / LOCAL).exists()
    env.run("add", "memory")
    assert deny in read(env, LOCAL)["permissions"]["deny"]
    env.run("add", group)
    env.run("remove", "memory")
    assert deny in read(env, LOCAL)["permissions"]["deny"]
    env.run("remove", group)
    assert not (env.project / LOCAL).exists()


def test_the_base_block_goes_with_the_last_activated_component_even_if_more_are_listed(
    env: Env, fake: FakeClaude
) -> None:
    project_config.write_project_setting(
        env.vault, env.project, project_config.Change(("components",), "docs", True)
    )
    env.run("add", "memory")
    env.run("remove", "memory")  # docs is only listed, never activated here
    assert not (env.project / LOCAL).exists()
    assert not (env.project / ".agents").exists()


def test_losing_applied_json_never_deletes_anything(env: Env, fake: FakeClaude) -> None:
    put(env, ".mcp.json", dump({"mcpServers": {"mine": {"command": "x"}}}))
    env.run("add", "memory")
    (env.vault / ".index" / "applied.json").unlink()
    after_add = snapshot(env)
    code, out = env.run("remove", "memory")
    assert code == 0, out
    after = snapshot(env)
    assert after[".mcp.json"] == after_add[".mcp.json"]  # what it cannot prove it wrote stays
    assert "mine" in read(env, ".mcp.json")["mcpServers"]


@pytest.mark.parametrize(
    "damaged",
    [
        b"",
        b'{"version": 1, "proj',
        b"\xff",
        b"[]",
        b"{}",
        b'{"projects": []}',
        b'{"projects": {"/p": []}}',
        b'{"projects": {"/p": {"files": []}}}',
        b'{"projects": {"/p": {"scopes": null}}}',
    ],
)
def test_a_damaged_applied_json_stops_before_any_change(
    env: Env, fake: FakeClaude, damaged: bytes
) -> None:
    env.run("add", "memory")
    path = env.vault / ".index" / "applied.json"
    path.write_bytes(damaged)
    before, calls = snapshot(env), len(fake.calls)
    for command in (("remove", "memory"), ("add", "docs")):
        code, out = env.run(*command)
        assert code == 1 and f"{path} is damaged" in out
    assert path.read_bytes() == damaged
    assert snapshot(env) == before and len(fake.calls) == calls


ENTRY = {"file_created": True, "created": [], "owners": {}}


@pytest.mark.parametrize(
    "state",
    [
        {"scopes": {"memory": 1}},
        {"files": {".mcp.json": {}}},
        {"files": {".mcp.json": {**ENTRY, "file_created": None}}},
        {"files": {".mcp.json": {**ENTRY, "created": None}}},
        {"files": {".mcp.json": {**ENTRY, "created": [[]]}}},
        {"files": {".mcp.json": {**ENTRY, "owners": []}}},
        {"files": {".mcp.json": {**ENTRY, "owners": {"memory": {}}}}},
        {"files": {".mcp.json": {**ENTRY, "owners": {"memory": {"added": [1], "set": []}}}}},
        {"files": {".mcp.json": {
            **ENTRY, "owners": {"memory": {"added": [], "set": [{"path": ["a"]}]}}}}},
    ],
)
def test_an_applied_json_damaged_inside_stops_before_any_change(
    env: Env, fake: FakeClaude, state: dict
) -> None:
    env.run("add", "memory")
    path = env.vault / ".index" / "applied.json"
    (key,) = json.loads(path.read_text(encoding="utf-8"))["projects"]
    path.write_text(json.dumps({"projects": {key: state}}), encoding="utf-8")
    before, calls = snapshot(env), len(fake.calls)
    code, out = env.run("remove", "memory")
    assert code == 1 and f"{path} is damaged" in out
    assert snapshot(env) == before and len(fake.calls) == calls


def test_a_damaged_applied_json_stops_add_before_linking_the_project(
    env: Env, fake: FakeClaude
) -> None:
    config = env.project / ".episteme" / "config.toml"
    config.unlink()
    trust = env.vault / ".index" / "trust.json"
    before = trust.read_bytes()
    (env.vault / ".index" / "applied.json").write_text("{nope", encoding="utf-8")
    code, out = env.run("add", "memory")
    assert code == 1 and "applied.json is damaged" in out
    assert not config.exists() and trust.read_bytes() == before


@PERMISSIONS
def test_an_applied_json_that_cannot_be_read_is_not_overwritten(
    env: Env, fake: FakeClaude, locked: Callable[[Path, int], None]
) -> None:
    env.run("add", "memory")
    path = env.vault / ".index" / "applied.json"
    before = path.read_bytes()
    locked(path, 0o000)
    code, out = env.run("remove", "memory")
    assert code == 1 and f"cannot read {path}: Permission denied." in out
    path.chmod(0o600)
    assert path.read_bytes() == before


def test_a_damaged_applied_json_stops_add_before_installing_the_module(
    env: Env, machine: Machine
) -> None:
    (env.vault / ".index" / "applied.json").write_text("{nope", encoding="utf-8")
    code, out = env.run("add", "memory")
    assert code == 1 and "applied.json is damaged" in out
    assert machine.ran == []


def test_a_hostile_applied_json_does_not_crash_or_escape(env: Env, fake: FakeClaude) -> None:
    env.run("add", "memory")
    key = next(iter(json.loads((env.vault / ".index/applied.json").read_text("utf-8"))["projects"]))
    evil = {"projects": {key: {"files": {"../../outside.json": {
        "file_created": True, "created": [], "owners": {"memory": {
            "added": [], "set": [], "created": []}}}}, "scopes": {"memory": "local"}}}}
    (env.vault / ".index" / "applied.json").write_text(json.dumps(evil), encoding="utf-8")
    outside = env.project.parent / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    env.run("remove", "memory")
    assert outside.exists()


# the clone's config ----------------------------------------------------------------------


def test_a_clone_with_a_foreign_config_is_not_applied_without_confirmation(
    env: Env, fake: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = env.project / ".episteme" / "config.toml"
    cfg.write_text('components = ["memory"]\n', encoding="utf-8")
    before = snapshot(env)
    assert "no terminal to confirm" in env.run("add")[1]
    monkeypatch.setattr(_activate, "detect_clients", lambda: [("claude", "/bin/claude")])
    from episteme.cli import _common

    monkeypatch.setattr(_common, "interactive", lambda: True)
    code, out = env.run("add", input="n\n")
    assert code == 1 and "not applied" in out
    assert snapshot(env) == before and not fake.calls


def test_add_in_a_repo_inside_a_configured_folder_leaves_that_folder_alone(
    env: Env, fake: FakeClaude
) -> None:
    above = env.project.parent / ".episteme" / "config.toml"
    above.parent.mkdir()
    above.write_text("components = []\n", encoding="utf-8")
    project_config.record_trust(env.vault, env.project.parent)
    (env.project / ".episteme" / "config.toml").unlink()
    code, out = env.run("add", "memory")
    assert code == 0, out
    assert "memory" in config_text(env)
    assert above.read_text(encoding="utf-8") == "components = []\n"
    assert not (env.project.parent / ".mcp.json").exists()


# tags -------------------------------------------------------------------------------------


def test_only_final_ascii_tags_count_and_the_real_name_is_returned() -> None:
    minor = (0, 42)
    names = ["v0.42.1", "v0.42.10", "v0.42.9", "v0.42.2-rc1", "v0.42.3+x", "0.42.99", "v0.42"]
    assert tags.highest(names, minor) == "v0.42.10"
    assert tags.highest(["v0.42.007"], minor) == "v0.42.007"  # not a reconstructed v0.42.7
    assert tags.highest(["v0.42.\u0663"], minor) is None  # not an ASCII digit
    assert tags.highest(["v0.42.1\n"], minor) is None
    assert tags.highest(["v0.43.9", "v1.42.9"], minor) is None


# the hidden command ------------------------------------------------------------------------


def test_activate_rejects_a_name_that_is_not_a_component(env: Env, fake: FakeClaude) -> None:
    code, out = env.run("_activate", "../x", "--root", str(env.project))
    assert code == 1 and "not a component" in out
    assert "x" not in config_text(env).replace("components", "")


def test_a_hostile_style_in_applied_json_falls_back_to_the_files_own(
    env: Env, fake: FakeClaude
) -> None:
    put(env, ".mcp.json", '{\n    "mine": 1\n}\n')
    env.run("add", "memory")
    path = env.vault / ".index" / "applied.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for project in data["projects"].values():
        project["files"][".mcp.json"]["style"] = {"indent": "x", "eol": "\r"}
    path.write_text(json.dumps(data), encoding="utf-8")
    assert env.run("remove", "memory")[0] == 0
    assert json.loads((env.project / ".mcp.json").read_text("utf-8")) == {"mine": 1}


def test_the_scope_is_local_or_project(env: Env, fake: FakeClaude) -> None:
    code, out = env.run("add", "memory", "--scope", "user")
    assert code == 2 and "local" in out and not fake.calls
    assert not (env.project / ".mcp.json").exists()


def test_a_source_needs_a_component(env: Env, fake: FakeClaude) -> None:
    code, out = env.run("add", "--source", "file:///x")
    assert code == 1 and "needs the component" in out


def test_messages_are_not_turned_on_when_the_install_fails(
    env: Env, machine: Machine, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = make_repo(tmp_path / "r", "episteme-mod-messages", "episteme_messages", ("0.43.0",))
    monkeypatch.setattr(add, "interactive", lambda: True)
    before = (env.vault / "episteme.toml").read_bytes()
    code, out = env.run("add", "messages", "--source", repo, input="y\n")
    assert code == 1 and "no v0.42" in out
    assert (env.vault / "episteme.toml").read_bytes() == before


# the review's blockers: failed steps, resync and scope -------------------------------------


def test_a_failing_uninstall_can_be_retried(
    env: Env, fake: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = snapshot(env)
    assert env.run("add", "memory")[0] == 0
    down = [True]

    def flaky(args: list[str], root: Path) -> str:
        if down[0] and args[:2] == ["plugin", "uninstall"]:
            raise claude.ClaudeError("claude is down")
        return fake.run(args, root)

    monkeypatch.setattr(claude, "run", flaky)
    assert env.run("remove", "memory")[0] == 1
    down[0] = False
    assert env.run("remove", "memory")[0] == 0
    assert ["plugin", "uninstall", "episteme-memory@episteme", "--scope", "local"] in fake.calls
    assert snapshot(env) == before  # also the base block: no orphan owner is left


def test_a_failure_after_the_plugin_install_is_undone_by_remove(
    env: Env, fake: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = snapshot(env)

    def broken(component: str, root: Path) -> dict:
        raise claude.ClaudeError("template is unreadable")

    real = claude.template
    monkeypatch.setattr(claude, "template", broken)
    assert env.run("add", "memory")[0] == 1
    monkeypatch.setattr(claude, "template", real)
    assert env.run("remove", "memory")[0] == 0
    assert ["plugin", "uninstall", "episteme-memory@episteme", "--scope", "local"] in fake.calls
    assert snapshot(env) == before


SMALLER = {"permissions": {"allow": ["mcp__episteme-memory__search"]}}


def test_a_resync_takes_out_what_the_new_template_dropped(
    env: Env, fake: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = snapshot(env)
    env.run("add", "memory")
    monkeypatch.setitem(TEMPLATES, "memory", SMALLER)
    assert env.run("_activate", "memory")[0] == 0
    settings = read(env, LOCAL)
    assert "Bash(omega *)" not in settings["permissions"]["deny"]
    assert "Bash(episteme memory *)" not in settings["permissions"]["ask"]
    assert "hooks" not in settings and "autoMemoryEnabled" not in settings  # nor empty husks
    assert env.run("remove", "memory")[0] == 0
    assert snapshot(env) == before


def test_a_resync_without_changes_writes_the_same_bytes(env: Env, fake: FakeClaude) -> None:
    env.run("add", "memory")
    env.run("add", "docs")
    first = snapshot(env)
    assert env.run("_activate")[0] == 0
    assert snapshot(env) == first


def test_a_project_scope_is_kept_by_a_resync_and_by_a_repeated_add(
    env: Env, fake: FakeClaude
) -> None:
    before = snapshot(env)
    assert env.run("add", "memory", "--scope", "project")[0] == 0
    assert env.run("_activate", "memory")[0] == 0
    assert env.run("add", "memory")[0] == 0
    assert ["plugin", "install", "episteme-memory@episteme", "--scope", "local"] not in fake.calls
    assert env.run("remove", "memory")[0] == 0
    assert snapshot(env) == before


def test_another_scope_for_an_active_component_asks_for_remove_first(
    env: Env, fake: FakeClaude
) -> None:
    env.run("add", "memory", "--scope", "project")
    before = snapshot(env)
    calls = len(fake.calls)
    code, out = env.run("add", "memory", "--scope", "local")
    assert code == 1 and "episteme remove memory" in out
    assert snapshot(env) == before and len(fake.calls) == calls


@PERMISSIONS
@pytest.mark.parametrize("command", ["add", "remove"])
def test_a_config_that_cannot_be_written_stops_before_the_clients(
    env: Env, fake: FakeClaude, locked: Callable[[Path, int], None], command: str
) -> None:
    assert env.run("add", "memory")[0] == 0
    before, calls = snapshot(env), len(fake.calls)
    folder = env.project / ".episteme"
    locked(folder, 0o555)
    code, out = env.run(command, "docs" if command == "add" else "memory")
    assert code == 1 and f"cannot write {folder / 'config.toml'}: Permission denied." in out
    assert snapshot(env) == before and len(fake.calls) == calls


@PERMISSIONS
def test_add_checks_the_config_before_installing_the_module(
    env: Env, machine: Machine, locked: Callable[[Path, int], None], module_repo: str
) -> None:
    env.run("init")
    folder = env.project / ".episteme"
    locked(folder, 0o555)
    code, out = env.run("add", "docs", "--source", module_repo)
    assert code == 1 and f"cannot write {folder / 'config.toml'}: Permission denied." in out
    assert machine.ran == [] and machine.relaunched == []


@PERMISSIONS
def test_a_resync_without_components_needs_no_write_access(
    env: Env, machine: Machine, locked: Callable[[Path, int], None]
) -> None:
    env.run("init")
    locked(env.project / ".episteme", 0o555)
    code, out = env.run("_activate")
    assert code == 0, out


@pytest.mark.parametrize("command", [("remove", "memory"), ("_activate", "memory")])
def test_a_trusted_config_that_is_not_toml_gives_the_reason(
    env: Env, fake: FakeClaude, command: tuple[str, str]
) -> None:
    assert env.run("add", "memory")[0] == 0
    put(env, ".episteme/config.toml", "x = = 1\n")
    project_config.record_trust(env.vault, env.project)
    before = snapshot(env)
    code, out = env.run(*command)
    assert code == 1 and f"cannot read {env.project / '.episteme' / 'config.toml'}: " in out
    assert snapshot(env) == before
