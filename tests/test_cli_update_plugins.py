"""``episteme update`` and the Claude Code plugins (M5.8): ``claude`` is a fake that records
its calls; the catalog is a real ``marketplace.json`` in a temp folder."""

from __future__ import annotations

import importlib
import json
import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from cli_env import PERMISSIONS, Env
from test_cli_update import Box, build, withs

from episteme.clients import claude
from episteme.clients.applied import Applied
from episteme.core import project_config

add_cli = importlib.import_module("episteme.cli.add")
update_cli = importlib.import_module("episteme.cli.update")

CATALOG = {
    "episteme-memory": "v0.43.1",
    "episteme-docs": "v0.43.0",
    "episteme-agentic": "v0.43.2",
    "episteme-python": "v0.43.2",
    "episteme-rust": "v0.43.2",
    "episteme-git": "v0.43.2",
    "episteme-channel": "v0.43.2",
}


@dataclass
class FakeClaude:
    place: Path
    project: Path
    events: list[str] = field(default_factory=list)
    installed: list[dict] = field(default_factory=list)
    failing: set[str] = field(default_factory=set)
    lands: dict[str, str] = field(default_factory=dict)  # a version `plugin update` leaves
    added: bool = True
    cwds: list[Path] = field(default_factory=list)  # where each `plugin update` ran

    def have(self, component: str, version: str, scope: str, project: Path | None = None) -> None:
        entry = {"id": claude.plugin_id(component), "version": version, "scope": scope}
        if scope != "user":
            entry["projectPath"] = str(project or self.project)
        self.installed.append(entry)

    def _update(self, pid: str, scope: str, root: Path) -> None:
        self.cwds.append(root)
        for entry in self.installed:
            if entry["id"] == pid and entry["scope"] == scope:
                if scope == "user" or Path(entry["projectPath"]) == root:
                    entry["version"] = self.lands.get(pid, CATALOG[pid.split("@")[0]][1:])

    def run(self, args: list[str], root: Path, env: dict[str, str] | None = None) -> str:
        self.events.append("claude " + " ".join(args))
        if args[:3] == ["plugin", "marketplace", "list"]:
            found = [{"name": "episteme", "installLocation": str(self.place)}]
            return json.dumps(found if self.added else [])
        if args[:2] == ["plugin", "list"]:
            return json.dumps(self.installed)
        target = "marketplace" if args[:3] == ["plugin", "marketplace", "update"] else args[2]
        if args[1] != "list" and target in self.failing:
            raise claude.ClaudeError(f"`claude {' '.join(args)}` failed: boom")
        if args[1] == "update":
            self._update(args[2], args[4], root)
        return ""

    def updates(self) -> list[str]:
        return [e for e in self.events if e.startswith("claude plugin update ")]


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Env, Box, FakeClaude]:
    env, box = build(tmp_path, monkeypatch, ("0.42.0", "0.42.1"), ("0.42.0", "0.42.2"))
    place = tmp_path / "marketplace"
    (place / ".claude-plugin").mkdir(parents=True)
    plugins = [{"name": n, "source": {"ref": r}} for n, r in CATALOG.items()]
    (place / ".claude-plugin" / "marketplace.json").write_text(
        json.dumps({"name": "episteme", "plugins": plugins}), encoding="utf-8"
    )
    fake = FakeClaude(place, env.project.resolve())
    monkeypatch.setattr(claude, "run", fake.run)
    monkeypatch.setattr(shutil, "which", lambda name: "/bin/claude")
    monkeypatch.setattr(add_cli, "_spawn", lambda args: fake.events.append("resync") or 0)
    return env, box, fake


def shown(project: Path) -> str:
    """``project`` as the trust registry keeps it (lower case on Windows, unlike Claude Code)."""
    return os.path.normcase(str(project))


def scopes(env: Env, project: Path | None = None, **by_component: str) -> None:
    applied = Applied(env.vault, (project or env.project).resolve())
    applied.scopes.update(by_component)
    applied.save()


def test_plugins_are_updated_before_the_projects_are_resynced(world) -> None:
    env, _, fake = world
    scopes(env, memory="local")
    fake.have("memory", "0.43.0", "local")
    code, out = env.run("update")
    assert code == 0, out
    where = shown(fake.project)
    assert f"episteme-memory@episteme in {where}: 0.43.0 -> 0.43.1 (--scope local)" in out
    assert "restart Claude Code" in out
    assert fake.events.index("resync") > fake.events.index(
        "claude plugin update episteme-memory@episteme --scope local"
    )
    assert fake.events.index("claude plugin marketplace update episteme") < fake.events.index(
        "claude plugin update episteme-memory@episteme --scope local"
    )


@PERMISSIONS
def test_a_project_folder_without_access_is_left_out_of_the_plugins(
    world, locked: Callable[[Path, int], None], tmp_path: Path
) -> None:
    """``claude`` runs from a project's folder: one that cannot be entered would fail them all."""
    env, _, _ = world
    closed = tmp_path / "closed"
    closed.mkdir()
    scopes(env, memory="local")
    scopes(env, closed, memory="local")
    locked(closed, 0o000)
    uses = update_cli.plugin_uses(env.vault, [closed, env.project])
    assert uses == [(env.project, "memory", "local")]


def test_only_the_outdated_ones_go_up_each_in_its_scope(world) -> None:
    env, _, fake = world
    scopes(env, memory="local", docs="project", agentic="user")
    fake.have("memory", "0.43.1", "local")  # at the catalog's version
    fake.have("docs", "0.42.0", "project")
    fake.have("agentic", "0.43.0", "user")
    code, out = env.run("update")
    assert code == 0, out
    assert sorted(fake.updates()) == [
        "claude plugin update episteme-agentic@episteme --scope user",
        "claude plugin update episteme-docs@episteme --scope project",
    ]
    assert fake.events.count("claude plugin marketplace update episteme") == 1


@pytest.mark.parametrize("group", ("python", "rust", "git", "channel"))
def test_a_skill_group_plugin_goes_up_and_is_not_a_python_module(world, group: str) -> None:
    env, box, fake = world
    scopes(env, **{group: "user"})
    fake.have(group, "0.43.0", "user")
    code, out = env.run("update")
    assert code == 0, out
    assert fake.updates() == [f"claude plugin update episteme-{group}@episteme --scope user"]
    assert f"episteme-{group}@episteme: 0.43.0 -> 0.43.2 (--scope user)" in out
    (command,) = box.ran  # the reinstall ran and carried only memory, never a module for the group
    assert withs(command) == [f"git+{box.memory}@v0.42.2"]


def test_a_failed_plugin_does_not_stop_the_others_or_the_resync(world) -> None:
    env, _, fake = world
    scopes(env, memory="local", docs="local")
    fake.have("memory", "0.43.0", "local")
    fake.have("docs", "0.42.0", "local")
    fake.failing = {"episteme-memory@episteme"}
    code, out = env.run("update")
    assert code == 1
    assert "could not update episteme-memory@episteme" in out
    assert f"episteme-docs@episteme in {shown(fake.project)}: 0.42.0 -> 0.43.0" in out
    assert "restart Claude Code" in out  # one did go up
    assert "resync" in fake.events


def test_a_failed_marketplace_update_skips_the_plugins_and_fails(world) -> None:
    env, _, fake = world
    scopes(env, memory="local")
    fake.have("memory", "0.43.0", "local")
    fake.failing = {"marketplace"}
    code, out = env.run("update")
    assert code == 1 and "plugins not updated" in out
    assert fake.updates() == [] and "resync" in fake.events


def test_a_failing_plugin_alone_asks_for_no_restart(world) -> None:
    env, _, fake = world
    scopes(env, memory="local")
    fake.have("memory", "0.43.0", "local")
    fake.failing = {"episteme-memory@episteme"}
    code, out = env.run("update")
    assert code == 1 and "restart" not in out


def test_without_claude_nothing_is_tried_and_it_succeeds(world, monkeypatch) -> None:
    env, _, fake = world
    scopes(env, memory="local")
    fake.have("memory", "0.43.0", "local")
    monkeypatch.setattr(shutil, "which", lambda name: None)
    code, out = env.run("update")
    assert code == 0, out
    assert fake.events == ["resync"]


def test_a_project_without_plugins_does_not_call_claude(world) -> None:
    env, _, fake = world
    code, out = env.run("update")
    assert code == 0, out
    assert fake.events == ["resync"]


def test_nothing_to_update_still_checks_the_plugins_and_asks_no_restart(world) -> None:
    env, box, fake = world
    box.receipt("v0.42.1", "v0.42.2")
    scopes(env, memory="local")
    fake.have("memory", "0.43.1", "local")
    code, out = env.run("update")
    assert code == 0 and "already at the highest tags" in out and "restart" not in out
    assert fake.updates() == [] and "claude plugin list --json" in fake.events


def other_project(env: Env, tmp_path: Path) -> Path:
    """A second registered project."""
    other = (tmp_path / "other").resolve()
    (other / ".git").mkdir(parents=True)
    (other / ".episteme").mkdir()
    (other / ".episteme" / "config.toml").write_text("components = []\n", encoding="utf-8")
    project_config.record_trust(env.vault, other)
    return other


def test_two_projects_each_outdated_plugin_goes_up_from_its_own_folder(world, tmp_path) -> None:
    env, _, fake = world
    other = other_project(env, tmp_path)
    scopes(env, memory="local")
    scopes(env, other, memory="local")
    fake.have("memory", "0.43.0", "local")
    fake.have("memory", "0.43.0", "local", other)
    code, out = env.run("update")
    assert code == 0, out
    assert sorted(fake.cwds) == sorted([fake.project, other])
    assert f"episteme-memory@episteme in {shown(fake.project)}: 0.43.0 -> 0.43.1" in out
    assert f"episteme-memory@episteme in {shown(other)}: 0.43.0 -> 0.43.1" in out


def test_two_projects_only_the_outdated_one_goes_up(world, tmp_path) -> None:
    env, _, fake = world
    other = other_project(env, tmp_path)
    scopes(env, memory="local")
    scopes(env, other, memory="local")
    fake.have("memory", "0.43.1", "local")
    fake.have("memory", "0.43.0", "local", other)
    code, out = env.run("update")
    assert code == 0, out
    assert fake.cwds == [other]


def test_a_user_scope_plugin_is_updated_once_for_two_projects(world, tmp_path) -> None:
    env, _, fake = world
    other = other_project(env, tmp_path)
    scopes(env, agentic="user")
    scopes(env, other, agentic="user")
    fake.have("agentic", "0.43.0", "user")
    code, out = env.run("update")
    assert code == 0, out
    assert len(fake.updates()) == 1
    assert "episteme-agentic@episteme: 0.43.0 -> 0.43.2 (--scope user)" in out


def test_a_plugin_that_does_not_reach_the_catalog_version_is_a_failure(world) -> None:
    env, _, fake = world
    scopes(env, memory="local")
    fake.have("memory", "0.1.0", "local")
    fake.lands = {"episteme-memory@episteme": "0.1.9"}
    code, out = env.run("update")
    assert code == 1
    assert "is at 0.1.9 after the update, but the catalog asks for 0.43.1" in out
    assert "0.1.0 -> 0.1.9" in out and "restart Claude Code" in out  # it did change
    assert "resync" in fake.events


def test_a_plugin_that_stays_put_asks_for_no_restart(world) -> None:
    env, _, fake = world
    scopes(env, memory="local")
    fake.have("memory", "0.1.0", "local")
    fake.lands = {"episteme-memory@episteme": "0.1.0"}
    code, out = env.run("update")
    assert code == 1 and "is at 0.1.0 after the update" in out
    assert "(--scope local)" not in out and "restart" not in out


def test_an_account_without_the_marketplace_has_nothing_to_update(world) -> None:
    env, _, fake = world
    scopes(env, memory="local")
    fake.added = False
    code, out = env.run("update")
    assert code == 0, out
    assert fake.events == ["claude plugin marketplace list --json", "resync"]


def test_a_catalog_source_that_is_a_path_is_not_a_ref(world) -> None:
    env, _, fake = world
    plugins = [
        {"name": "episteme-memory", "source": "./plugins/memory-ref"},
        {"name": "episteme-docs", "source": {"ref": "v0.43.0"}},
    ]
    (fake.place / ".claude-plugin" / "marketplace.json").write_text(
        json.dumps({"name": "episteme", "plugins": plugins}), encoding="utf-8"
    )
    scopes(env, memory="local", docs="local")
    fake.have("memory", "0.1.0", "local")
    fake.have("docs", "0.42.0", "local")
    code, out = env.run("update")
    assert code == 0, out
    assert "episteme-docs@episteme in" in out and "episteme-memory@episteme in" not in out
