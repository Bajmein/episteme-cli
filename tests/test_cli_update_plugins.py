"""``episteme update`` and the Claude Code plugins (M5.8): ``claude`` is a fake that records
its calls; the catalog is a real ``marketplace.json`` in a temp folder."""

from __future__ import annotations

import importlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from typing import cast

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
    says: str = ""  # what `plugin update` prints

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

    def run(
        self, args: list[str], root: Path, env: dict[str, str] | None = None, *, both: bool = False
    ) -> str:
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
            return self.says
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
    where = fake.project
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
    assert f"episteme-docs@episteme in {fake.project}: 0.42.0 -> 0.43.0" in out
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
    assert f"episteme-memory@episteme in {fake.project}: 0.43.0 -> 0.43.1" in out
    assert f"episteme-memory@episteme in {other}: 0.43.0 -> 0.43.1" in out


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


def test_a_plugin_that_stays_put_shows_what_claude_said(world) -> None:
    env, _, fake = world
    scopes(env, memory="local")
    fake.have("memory", "0.1.0", "local")
    fake.lands = {"episteme-memory@episteme": "0.1.0"}
    fake.says = "Plugin not installed at scope local\n"
    code, out = env.run("update")
    assert code == 1
    assert "claude said: Plugin not installed at scope local" in " ".join(out.split())


def test_a_plugin_that_stays_put_without_a_word_from_claude_says_nothing_more(world) -> None:
    env, _, fake = world
    scopes(env, memory="local")
    fake.have("memory", "0.1.0", "local")
    fake.lands = {"episteme-memory@episteme": "0.1.0"}
    code, out = env.run("update")
    assert code == 1 and "claude said" not in out


def test_a_local_plugin_goes_up_from_the_folder_claude_code_wrote(monkeypatch) -> None:
    """On Windows the trust registry keeps the project in lower case; Claude Code matches its
    own spelling, so ``plugin update`` runs from that one (issue #306)."""
    pid = claude.plugin_id("memory")
    entry = {"id": pid, "version": "0.43.0", "scope": "local", "projectPath": r"C:\Users\B\Proj"}
    monkeypatch.setattr(claude, "Path", PureWindowsPath)
    monkeypatch.setattr(claude, "catalog_versions", lambda root, env=None: {pid: "0.43.1"})
    monkeypatch.setattr(claude, "run", lambda args, root, env=None, **_: json.dumps([entry]))
    registered = cast(Path, PureWindowsPath(r"c:\users\b\proj"))
    [item] = claude.outdated([(registered, "memory", "local")], registered)
    assert str(item.root) == r"C:\Users\B\Proj"
    other = cast(Path, PureWindowsPath(r"C:\USERS\B\PROJ"))  # the same folder, spelled apart
    both = [(registered, "memory", "local"), (other, "memory", "local")]
    assert len(claude.outdated(both, other)) == 1


@pytest.mark.skipif(sys.platform == "win32", reason="the fake claude is a POSIX shell script")
def test_the_output_of_claude_is_read_as_utf_8_whatever_the_locale(tmp_path, monkeypatch) -> None:
    """A byte that is not UTF-8 is replaced, not a crash of the reader (issue #306)."""
    fake = tmp_path / "bin" / "claude"
    fake.parent.mkdir()
    fake.write_bytes(b"#!/bin/sh\nprintf '\\342\\234\\224 \\377ok'\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake.parent}{os.pathsep}{os.environ['PATH']}")
    assert claude.run(["plugin"], tmp_path) == "\u2714 \ufffdok"


@pytest.mark.skipif(sys.platform == "win32", reason="the fake claude is a POSIX shell script")
def test_update_plugin_keeps_what_claude_wrote_to_stderr(tmp_path, monkeypatch) -> None:
    """``claude`` may explain on stderr why nothing changed, and still exit with 0."""
    fake = tmp_path / "bin" / "claude"
    fake.parent.mkdir()
    fake.write_bytes(b"#!/bin/sh\nprintf out\necho 'not installed at scope local' >&2\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake.parent}{os.pathsep}{os.environ['PATH']}")
    item = claude.Outdated(claude.plugin_id("memory"), "local", tmp_path, "0.1.0", "0.43.1")
    assert claude.update_plugin(item) == "out\nnot installed at scope local\n"
    assert claude.run(["plugin"], tmp_path) == "out"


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


def test_a_local_plugin_is_found_whatever_the_spelling_of_the_project_on_windows(
    tmp_path, monkeypatch
) -> None:
    """The registry may spell the project folder apart (case, on Windows): ``plugin_path``
    compares paths, not strings."""
    pid = claude.plugin_id("memory")
    entry = {"projectPath": r"C:\Users\B\Proj", "installPath": r"C:\cache\memory"}
    (tmp_path / "plugins").mkdir()
    (tmp_path / "plugins" / "installed_plugins.json").write_text(
        json.dumps({"plugins": {pid: [entry]}}), encoding="utf-8"
    )
    monkeypatch.setattr(claude, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(claude, "Path", PureWindowsPath)
    root = cast(Path, PureWindowsPath(r"c:\users\b\proj"))
    assert str(claude.plugin_path("memory", root)) == r"C:\cache\memory"


@pytest.mark.parametrize("odd", [5, [], {}, True])
def test_a_project_that_is_not_text_is_not_this_one(tmp_path, monkeypatch, odd: object) -> None:
    pid = claude.plugin_id("memory")
    entry = {"projectPath": odd, "installPath": "/cache/memory"}
    (tmp_path / "plugins").mkdir()
    (tmp_path / "plugins" / "installed_plugins.json").write_text(
        json.dumps({"plugins": {pid: [entry]}}), encoding="utf-8"
    )
    monkeypatch.setattr(claude, "config_dir", lambda: tmp_path)
    with pytest.raises(claude.ClaudeError, match="not installed for"):
        claude.plugin_path("memory", tmp_path / "proj")


@pytest.mark.skipif(sys.platform == "win32", reason="the fake claude is a POSIX shell script")
def test_the_output_of_claude_is_utf_8_even_when_python_is_not_in_utf_8_mode(tmp_path) -> None:
    """Without ``encoding="utf-8"`` the reader would use the locale's (ASCII here): a ``✔``
    from ``claude`` must survive. Run in a Python started without UTF-8 mode (issue #306)."""
    fake = tmp_path / "bin" / "claude"
    fake.parent.mkdir()
    fake.write_bytes(b"#!/bin/sh\nprintf '\\342\\234\\224'\n")
    fake.chmod(0o755)
    code = (
        "from pathlib import Path; from episteme.clients import claude; "
        "import sys; sys.stdout.buffer.write("
        f"claude.run(['plugin'], Path({str(tmp_path)!r})).encode())"
    )
    env = {
        **os.environ, "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0", "LC_ALL": "C",
        "PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}",
    }
    done = subprocess.run(  # nosec B603
        [sys.executable, "-X", "utf8=0", "-c", code],
        env=env, capture_output=True, check=False, timeout=60,
    )
    assert done.stdout.decode("utf-8").strip() == "\u2714", done.stderr


def test_what_claude_said_is_shown_without_control_characters_and_cut(world) -> None:
    env, _, fake = world
    scopes(env, memory="local")
    fake.have("memory", "0.1.0", "local")
    fake.lands = {"episteme-memory@episteme": "0.1.0"}
    fake.says = "\x1b[2Jbad\x07 " + "x" * 1000 + "\n"
    code, out = env.run("update")
    assert code == 1
    assert "\x1b" not in out and "\x07" not in out
    said = out.partition("claude said: ")[2].splitlines()[0]
    assert said.startswith("[2Jbad x") and said.endswith("\u2026")
    assert len(said) == update_cli.SAID_LIMIT
