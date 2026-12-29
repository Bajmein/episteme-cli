"""``episteme update`` over several Claude Code accounts (M5.9): ``claude`` is a fake with one
install list per account, told apart by the environment it is run with."""

from __future__ import annotations

import importlib
import json
import shutil
import sys
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from cli_env import PERMISSIONS, Env
from test_cli_update import Box, build
from test_cli_update_plugins import CATALOG, scopes

from episteme.cli import accounts
from episteme.clients import claude
from episteme.core import vault as vault_module
from episteme.core.errors import StartupError

add_cli = importlib.import_module("episteme.cli.add")


@dataclass
class Accounts:
    home: Path
    current: Path
    events: list[str] = field(default_factory=list)
    calls: list[tuple[Path, dict | None, list[str]]] = field(default_factory=list)
    installed: dict[Path, list[dict]] = field(default_factory=dict)
    failing: set[Path] = field(default_factory=set)  # accounts whose `plugin update` fails

    def whose(self, env: dict | None) -> Path:
        if env is None:
            return self.current
        if "CLAUDE_CONFIG_DIR" in env:
            return Path(env["CLAUDE_CONFIG_DIR"])
        return self.home / ".claude"

    def install(self, folder: Path, entries: list[tuple[str, str, str, Path | None]]) -> None:
        """Make ``folder`` an account with these ``(component, version, scope, project)``."""
        folder.mkdir(parents=True, exist_ok=True)
        plugins: dict[str, list[dict]] = {}
        for component, version, scope, project in entries:
            entry = {"scope": scope, "version": version, "installPath": "x"}
            if project is not None:
                entry["projectPath"] = str(project)
            plugins.setdefault(claude.plugin_id(component), []).append(entry)
        (folder / "plugins").mkdir(exist_ok=True)
        (folder / "plugins" / "installed_plugins.json").write_text(
            json.dumps({"version": 2, "plugins": plugins}), encoding="utf-8"
        )
        self.installed[folder] = [
            {"id": pid, **{k: v for k, v in e.items() if k != "installPath"}}
            for pid, entries_ in plugins.items()
            for e in entries_
        ]

    def update_plugin(self, who: Path, plugin: str, scope: str) -> None:
        if who in self.failing:
            raise claude.ClaudeError("`claude plugin update` failed: boom")
        for entry in self.installed[who]:
            if entry["id"] == plugin and entry["scope"] == scope:
                entry["version"] = CATALOG[plugin.split("@")[0]][1:]

    def run(self, args: list[str], root: Path, env: dict | None = None, **_: bool) -> str:
        who = self.whose(env)
        self.calls.append((who, env, args))
        self.events.append(f"{who.name}: " + " ".join(args))
        if args[:3] == ["plugin", "marketplace", "list"]:
            return json.dumps([{"name": "episteme", "installLocation": str(self.place)}])
        if args[:2] == ["plugin", "list"]:
            return json.dumps(self.installed.get(who, []))
        if args[1] == "update" and args[2] != "episteme":
            self.update_plugin(who, args[2], args[4])
        return ""

    place: Path = Path()


@dataclass
class World:
    env: Env
    box: Box
    acc: Accounts

    @property
    def other(self) -> Path:
        return self.env.home / ".claude-b"

    def updates(self, who: Path) -> list[str]:
        return [" ".join(a[2]) for a in self.acc.calls if a[0] == who and a[2][1] == "update"
                and a[2][2] != "episteme"]

    def configure(self, *dirs: Path | str) -> None:
        for d in dirs:
            assert self.env.run("config", "add", "claude.config_dirs", str(d))[0] == 0


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    env, box = build(tmp_path, monkeypatch, ("0.42.0", "0.42.1"), ("0.42.0", "0.42.2"))
    place = tmp_path / "marketplace"
    (place / ".claude-plugin").mkdir(parents=True)
    plugins = [{"name": n, "source": {"ref": r}} for n, r in CATALOG.items()]
    (place / ".claude-plugin" / "marketplace.json").write_text(
        json.dumps({"name": "episteme", "plugins": plugins}), encoding="utf-8"
    )
    current = env.home / ".claude-a"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(current))
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key")
    acc = Accounts(env.home, current)
    acc.place = place
    monkeypatch.setattr(claude, "run", acc.run)
    monkeypatch.setattr(shutil, "which", lambda name: "/bin/claude")
    monkeypatch.setattr(add_cli, "_spawn", lambda args: acc.events.append("resync") or 0)
    scopes(env, memory="local")
    return World(env, box, acc)


def project(w: World) -> Path:
    return w.env.project.resolve()


def test_two_accounts_both_reach_the_catalog_version(world: World) -> None:
    w = world
    w.acc.install(w.acc.current, [("memory", "0.43.0", "local", project(w))])
    w.acc.install(w.other, [("memory", "0.43.0", "local", project(w))])
    w.configure(w.other)
    code, out = w.env.run("update")
    assert code == 0, out
    for folder in (w.acc.current, w.other):
        assert [e["version"] for e in w.acc.installed[folder]] == ["0.43.1"]
        assert out.count(f"[{folder}] ") >= 1
    assert out.count("restart Claude Code") == 1
    assert [e.split(":")[0] for e in w.acc.events if "plugin update" in e] == [
        ".claude-a", ".claude-b"
    ]


def test_a_failing_account_is_named_the_other_goes_up_and_resync_runs(world: World) -> None:
    w = world
    w.acc.install(w.acc.current, [("memory", "0.43.0", "local", project(w))])
    w.acc.install(w.other, [("memory", "0.43.0", "local", project(w))])
    w.acc.failing.add(w.acc.current)
    w.configure(w.other)
    code, out = w.env.run("update")
    assert code == 1
    assert f"[{w.acc.current}] " in out and "could not update" in out
    assert w.acc.installed[w.other][0]["version"] == "0.43.1"
    assert "resync" in w.acc.events


def test_without_a_list_nothing_changes(world: World) -> None:
    w = world
    w.acc.install(w.acc.current, [("memory", "0.43.0", "local", project(w))])
    w.acc.install(w.other, [("memory", "0.43.0", "local", project(w))])
    code, out = w.env.run("update")
    assert code == 0, out
    assert w.acc.installed[w.other][0]["version"] == "0.43.0"
    assert all(env is None for _, env, _ in w.acc.calls)
    assert f"[{w.acc.current}]" not in out


def test_the_environment_of_each_account(world: World) -> None:
    w = world
    default = w.env.home / ".claude"
    for folder in (w.acc.current, w.other, default):
        w.acc.install(folder, [("memory", "0.43.0", "local", project(w))])
    w.configure(w.other, default)
    assert w.env.run("update")[0] == 0
    envs = {who: env for who, env, _ in w.acc.calls}
    assert envs[w.acc.current] is None  # inherited as it is
    other, plain = envs[w.other], envs[default]
    assert other is not None and plain is not None
    assert other["CLAUDE_CONFIG_DIR"] == str(w.other)
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in other and "ANTHROPIC_API_KEY" not in other
    assert "CLAUDE_CONFIG_DIR" not in plain
    assert "ANTHROPIC_API_KEY" not in plain


def test_the_current_account_runs_once_and_first_even_if_unlisted_or_repeated(
    world: World,
) -> None:
    w = world
    w.acc.install(w.acc.current, [("memory", "0.43.0", "local", project(w))])
    w.acc.install(w.other, [("memory", "0.43.0", "local", project(w))])
    w.configure(w.other, w.acc.current)  # the current one listed after the other
    assert w.env.run("update")[0] == 0
    assert [e.split(":")[0] for e in w.acc.events if "plugin update" in e] == [
        ".claude-a", ".claude-b"
    ]


def test_installs_of_a_deleted_project_are_skipped_and_user_scope_is_one(world: World) -> None:
    w = world
    gone = w.env.home / "gone"
    w.acc.install(
        w.acc.current,
        [("memory", "0.43.0", "local", gone), ("agentic", "0.43.0", "user", None),
         ("docs", "0.42.0", "project", project(w))],
    )
    w.configure(w.acc.current)
    assert w.env.run("update")[0] == 0
    assert sorted(w.updates(w.acc.current)) == [
        "plugin update episteme-agentic@episteme --scope user",
        "plugin update episteme-docs@episteme --scope project",
    ]


@PERMISSIONS
def test_installs_of_a_project_folder_that_cannot_be_entered_are_skipped(
    world: World, locked: Callable[[Path, int], None]
) -> None:
    """``claude`` runs from the project's folder: with one at 000 it has nowhere to run."""
    w = world
    closed = w.env.home / "closed"
    closed.mkdir()
    w.acc.install(
        w.acc.current,
        [("memory", "0.43.0", "local", closed), ("docs", "0.42.0", "project", project(w))],
    )
    locked(closed, 0o000)
    uses = accounts.read_uses(w.acc.current)
    assert [(component, scope) for _, component, scope in uses] == [("docs", "project")]


@pytest.mark.parametrize("state", ("missing folder", "no file", "broken file"))
def test_an_account_that_cannot_be_read(world: World, state: str) -> None:
    w = world
    w.acc.install(w.acc.current, [("memory", "0.43.0", "local", project(w))])
    if state != "missing folder":
        w.other.mkdir()
    if state == "broken file":
        (w.other / "plugins").mkdir()
        (w.other / "plugins" / "installed_plugins.json").write_text("{", encoding="utf-8")
    w.configure(w.other)
    code, out = w.env.run("update")
    assert w.acc.installed[w.acc.current][0]["version"] == "0.43.1"
    assert "resync" in w.acc.events
    if state == "no file":
        assert code == 0  # no plugins installed: nothing to bring up
    else:
        assert code == 1
        assert f"[{w.other}] plugins not updated" in out


def test_an_invalid_toml_installs_nothing(world: World) -> None:
    w = world
    (w.env.vault / "episteme.toml").write_text('[claude]\nconfig_dirs = "x"\n', encoding="utf-8")
    code, out = w.env.run("update")
    assert code == 1
    assert "[claude] config_dirs" in out
    assert w.box.ran == [] and w.acc.calls == []


def test_without_claude_in_the_path_nothing_is_tried(world: World, monkeypatch) -> None:
    w = world
    w.configure(w.other)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    code, out = w.env.run("update")
    assert code == 0, out
    assert w.acc.calls == []


def test_the_claude_table_is_validated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    (tmp_path / "episteme.toml").write_text('[claude]\nconfig_dirs = ["~/.claude-b"]\n')
    assert vault_module.load_config(tmp_path).claude.config_dirs == (tmp_path / ".claude-b",)
    for body in ('other = 1', 'config_dirs = ["rel/dir"]', 'config_dirs = [""]',
                 'config_dirs = [1]', 'config_dirs = "x"'):
        (tmp_path / "episteme.toml").write_text(f"[claude]\n{body}\n")
        with pytest.raises(StartupError, match=r"\[claude\]"):
            vault_module.load_config(tmp_path)
    (tmp_path / "episteme.toml").write_text("")
    assert vault_module.load_config(tmp_path).claude.config_dirs == ()


def test_config_add_takes_claude_config_dirs(world: World) -> None:
    w = world
    w.configure("~/.claude-b", w.other)
    code, out = w.env.run("config", "get", "claude.config_dirs")
    assert code == 0 and tomllib.loads(f"v = {out}")["v"] == ["~/.claude-b", str(w.other)]
    assert w.env.run("config", "add", "claude.config_dirs", "relative")[0] == 1


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges")
def test_ordered_compares_resolved_paths(tmp_path: Path, monkeypatch) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(real))
    assert accounts.ordered((link,)) == [real]


@pytest.mark.parametrize("listing", ('{"a": 1}', '["x"]', "[1]"))
def test_an_unexpected_claude_answer_fails_one_account_not_the_rest(
    world: World, monkeypatch: pytest.MonkeyPatch, listing: str
) -> None:
    w = world
    w.acc.install(w.acc.current, [("memory", "0.43.0", "local", project(w))])
    w.acc.install(w.other, [("memory", "0.43.0", "local", project(w))])
    w.configure(w.other)
    run = w.acc.run

    def odd(args: list[str], root: Path, env: dict | None = None, **_: bool) -> str:
        if env is None and args[:3] == ["plugin", "marketplace", "list"]:
            return listing
        return run(args, root, env)

    monkeypatch.setattr(claude, "run", odd)
    code, out = w.env.run("update")
    assert code == 1
    assert f"[{w.acc.current}] plugins not updated" in out
    assert w.acc.installed[w.other][0]["version"] == "0.43.1"
    assert "resync" in w.acc.events
