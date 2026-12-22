"""``episteme update`` and the Claude Code plugins (M5.8): ``claude`` is a fake that records
its calls; the catalog is a real ``marketplace.json`` in a temp folder."""

from __future__ import annotations

import importlib
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from cli_env import Env
from test_cli_update import Box, build

from episteme.clients import claude
from episteme.clients.applied import Applied

add_cli = importlib.import_module("episteme.cli.add")

CATALOG = {"episteme-memory": "v0.43.1", "episteme-docs": "v0.43.0", "episteme-agentic": "v0.43.2"}


@dataclass
class FakeClaude:
    place: Path
    project: Path
    events: list[str] = field(default_factory=list)
    installed: list[dict] = field(default_factory=list)
    failing: set[str] = field(default_factory=set)

    def have(self, component: str, version: str, scope: str) -> None:
        entry = {"id": claude.plugin_id(component), "version": version, "scope": scope}
        if scope != "user":
            entry["projectPath"] = str(self.project)
        self.installed.append(entry)

    def run(self, args: list[str], root: Path) -> str:
        self.events.append("claude " + " ".join(args))
        assert root == self.project
        if args[:3] == ["plugin", "marketplace", "list"]:
            return json.dumps([{"name": "episteme", "installLocation": str(self.place)}])
        if args[:2] == ["plugin", "list"]:
            return json.dumps(self.installed)
        target = "marketplace" if args[:3] == ["plugin", "marketplace", "update"] else args[2]
        if args[1] != "list" and target in self.failing:
            raise claude.ClaudeError(f"`claude {' '.join(args)}` failed: boom")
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


def scopes(env: Env, **by_component: str) -> None:
    applied = Applied(env.vault, env.project.resolve())
    applied.scopes.update(by_component)
    applied.save()


def test_plugins_are_updated_before_the_projects_are_resynced(world) -> None:
    env, _, fake = world
    scopes(env, memory="local")
    fake.have("memory", "0.43.0", "local")
    code, out = env.run("update")
    assert code == 0, out
    assert "episteme-memory@episteme: 0.43.0 -> 0.43.1 (--scope local)" in out
    assert "restart Claude Code" in out
    assert fake.events.index("resync") > fake.events.index(
        "claude plugin update episteme-memory@episteme --scope local"
    )
    assert fake.events.index("claude plugin marketplace update episteme") == 0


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


def test_a_failed_plugin_does_not_stop_the_others_or_the_resync(world) -> None:
    env, _, fake = world
    scopes(env, memory="local", docs="local")
    fake.have("memory", "0.43.0", "local")
    fake.have("docs", "0.42.0", "local")
    fake.failing = {"episteme-memory@episteme"}
    code, out = env.run("update")
    assert code == 1
    assert "could not update episteme-memory@episteme" in out
    assert "episteme-docs@episteme: 0.42.0 -> 0.43.0" in out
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
