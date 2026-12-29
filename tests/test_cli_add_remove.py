"""``episteme add`` and ``remove``: install, activate and undo exactly (M4.2).

Claude Code, ``git`` and the package manager never run for real here: ``FakeClaude`` does what
``claude plugin install`` and ``uninstall`` do to the settings file (seen on Claude Code 2.1), and
the manager's ``execute`` and ``processes`` are replaced.
"""

from __future__ import annotations

import importlib
import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from cli_env import Env, make_env
from test_install import RECEIPT, make_repo

from episteme.cli import _activate, _common
from episteme.clients import agy, claude
from episteme.core import components, project_config
from episteme.install import manager, tags

add = importlib.import_module("episteme.cli.add")

MEMORY_TEMPLATE = {
    "autoMemoryEnabled": False,
    "permissions": {
        "allow": ["mcp__episteme-memory__search"],
        "deny": ["Bash(omega *)"],
        "ask": ["Bash(episteme memory *)"],
    },
    "hooks": {
        "Stop": [
            {"hooks": [{"type": "mcp_tool", "server": "episteme-memory", "tool": "context"}]}
        ]
    },
}
DOCS_TEMPLATE = {
    "permissions": {"allow": ["mcp__episteme-docs__*"], "ask": ["Bash(episteme docs *)"]}
}
TEMPLATES = {"memory": MEMORY_TEMPLATE, "docs": DOCS_TEMPLATE}
ALL_CLIENTS = [("claude", "/bin/claude"), ("agy", "/bin/agy"), ("copilot", "/bin/copilot")]


def dump(data: object, indent: int = 2) -> str:
    return json.dumps(data, indent=indent) + "\n"


@dataclass
class FakeClaude:
    """What ``claude plugin ...`` does to a project, without Claude Code."""

    config: Path
    plugins: Path
    marketplaces: list[str] = field(default_factory=lambda: ["episteme"])
    calls: list[list[str]] = field(default_factory=list)

    def run(self, args: list[str], root: Path) -> str:
        self.calls.append(args)
        if args[:3] == ["plugin", "marketplace", "list"]:
            return json.dumps([{"name": name} for name in self.marketplaces])
        if args[:3] == ["plugin", "marketplace", "add"]:
            self.marketplaces.append("episteme")
        elif args[:2] == ["plugin", "install"]:
            self._edit(root, args, enable=True)
        elif args[:2] == ["plugin", "uninstall"]:
            self._edit(root, args, enable=False)
        return ""

    def _edit(self, root: Path, args: list[str], enable: bool) -> None:
        plugin, scope = args[2], args[4]
        path = root / (".claude/settings.json" if scope == "project" else claude.SETTINGS_FILE)
        doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        enabled = doc.setdefault("enabledPlugins", {})
        if enable:
            enabled[plugin] = True
            self._register(plugin, root)
        else:
            enabled.pop(plugin, None)  # the real one leaves an empty object behind
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dump(doc), encoding="utf-8", newline="\n")

    def _register(self, plugin: str, root: Path) -> None:
        name = plugin.split("@")[0].removeprefix("episteme-")
        folder = self.plugins / name
        if name in TEMPLATES:
            (folder / "skills" / name).mkdir(parents=True, exist_ok=True)
            (folder / "skills" / name / "settings.json").write_text(
                dump(TEMPLATES[name]), encoding="utf-8", newline="\n"
            )
        folder.mkdir(parents=True, exist_ok=True)
        index = self.config / "plugins" / "installed_plugins.json"
        index.parent.mkdir(parents=True, exist_ok=True)
        data = json.loads(index.read_text("utf-8")) if index.exists() else {"plugins": {}}
        data["plugins"][plugin] = [{"installPath": str(folder), "projectPath": str(root)}]
        index.write_text(dump(data), encoding="utf-8", newline="\n")


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    env = make_env(tmp_path, monkeypatch)
    monkeypatch.setattr(_activate, "detect_clients", lambda: ALL_CLIENTS)
    monkeypatch.setattr(components, "installed", lambda name: True)
    assert env.run("init")[0] == 0
    return env


@pytest.fixture
def fake(env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeClaude:
    config = tmp_path / "claude-config"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    fake = FakeClaude(config, tmp_path / "plugins")
    monkeypatch.setattr(claude, "run", fake.run)
    return fake


def read(env: Env, rel: str) -> dict:
    return json.loads((env.project / rel).read_text(encoding="utf-8"))


def snapshot(env: Env) -> dict[str, bytes]:
    """Every file of the project (not .git) and its bytes."""
    return {
        path.relative_to(env.project).as_posix(): path.read_bytes()
        for path in sorted(env.project.rglob("*"))
        if path.is_file() and ".git" not in path.relative_to(env.project).parts
    }


def config_text(env: Env) -> str:
    return (env.project / ".episteme" / "config.toml").read_text(encoding="utf-8")


# add -------------------------------------------------------------------------------------


def test_add_writes_every_client_and_lists_the_component(env: Env, fake: FakeClaude) -> None:
    code, out = env.run("add", "memory")
    assert code == 0, out
    args = ["serve", "memory", "--project", "project"]
    server = {"type": "stdio", "command": "episteme", "args": args}
    assert read(env, ".mcp.json") == {"mcpServers": {"episteme-memory": server}}
    settings = read(env, ".claude/settings.local.json")
    assert settings["enabledPlugins"] == {"episteme-memory@episteme": True}
    assert settings["enabledMcpjsonServers"] == ["episteme-memory"]
    assert "Read(~/.episteme/**)" in settings["permissions"]["deny"]
    # Edit covers every file-editing tool: Claude Code warns that a Write path rule never matches
    assert "Edit(~/.episteme/**)" in settings["permissions"]["deny"]
    assert not any(rule.startswith("Write(") for rule in settings["permissions"]["deny"])
    assert settings["permissions"]["deny"][-1] == "Bash(omega *)"
    ask = settings["permissions"]["ask"]
    assert ask[:2] == ["Bash(episteme config *)", "Bash(episteme index *)"]
    assert settings["autoMemoryEnabled"] is False
    assert settings["hooks"]["Stop"][0]["hooks"][0]["server"] == "episteme-memory"
    server = read(env, ".agents/mcp_config.json")["mcpServers"]["episteme-memory"]
    assert server["args"] == ["serve", "memory", "--project", "project"]
    assert read(env, ".github/mcp.json")["mcpServers"]["episteme-memory"]["tools"] == ["*"]
    assert 'components = ["memory"]' in config_text(env)
    assert project_config.trust_state(env.vault, env.project) is project_config.Trust.TRUSTED


def test_there_is_one_hooks_entry_per_client_whatever_the_components(
    env: Env, fake: FakeClaude
) -> None:
    env.run("add", "memory")
    env.run("add", "docs")
    hooks = read(env, ".agents/hooks.json")
    assert list(hooks) == ["episteme"]
    assert hooks["episteme"]["Stop"][0]["command"] == "episteme hook --client agy Stop"
    copilot = read(env, ".github/hooks/episteme.json")
    start = copilot["hooks"]["sessionStart"][0]
    assert start["bash"] == "episteme hook --client copilot sessionStart"
    assert not (env.project / ".github/hooks/episteme-messages.json").exists()


def test_the_base_block_is_written_once_and_the_plugin_comes_first(
    env: Env, fake: FakeClaude
) -> None:
    env.run("add", "memory")
    env.run("add", "docs")
    deny = read(env, ".claude/settings.local.json")["permissions"]["deny"]
    assert deny.count("Read(~/.episteme/**)") == 1
    assert fake.calls[:2] == [
        ["plugin", "marketplace", "list", "--json"],
        ["plugin", "install", "episteme-memory@episteme", "--scope", "local"],
    ]


def test_the_marketplace_is_added_when_missing(env: Env, fake: FakeClaude) -> None:
    fake.marketplaces.clear()
    env.run("add", "memory")
    assert ["plugin", "marketplace", "add", "Bajmein/episteme-marketplace"] in fake.calls


def test_adding_twice_changes_nothing(env: Env, fake: FakeClaude) -> None:
    env.run("add", "memory")
    first = snapshot(env)
    assert env.run("add", "memory")[0] == 0
    assert snapshot(env) == first


def test_a_missing_template_still_activates(env: Env, fake: FakeClaude) -> None:
    assert env.run("add", "messages")[0] == 0  # no template registered for messages
    settings = read(env, ".claude/settings.local.json")
    assert settings["enabledMcpjsonServers"] == ["episteme-messages"]


@pytest.mark.parametrize("group", project_config.PLUGIN_ONLY)
def test_a_skill_group_is_only_the_plugin(env: Env, fake: FakeClaude, group: str) -> None:
    assert env.run("add", group)[0] == 0
    assert not (env.project / ".mcp.json").exists()
    assert not (env.project / ".agents").exists() and not (env.project / ".github").exists()
    assert read(env, ".claude/settings.local.json")["enabledPlugins"] == {
        f"episteme-{group}@episteme": True
    }


def test_removing_a_skill_group_leaves_the_others(env: Env, fake: FakeClaude) -> None:
    for group in project_config.PLUGIN_ONLY:
        env.run("add", group)
    assert env.run("remove", "python")[0] == 0
    kept = read(env, ".claude/settings.local.json")["enabledPlugins"]
    assert set(kept) == {
        f"episteme-{g}@episteme" for g in project_config.PLUGIN_ONLY if g != "python"
    }
    assert ["plugin", "uninstall", "episteme-python@episteme", "--scope", "local"] in fake.calls


def test_scope_project_installs_into_the_shared_settings(env: Env, fake: FakeClaude) -> None:
    assert env.run("add", "memory", "--scope", "project")[0] == 0
    assert ["plugin", "install", "episteme-memory@episteme", "--scope", "project"] in fake.calls
    enabled = {"enabledPlugins": {"episteme-memory@episteme": True}}
    assert read(env, ".claude/settings.json") == enabled
    assert env.run("remove", "memory")[0] == 0
    assert not (env.project / ".claude").exists()


def test_client_option_limits_the_files_and_is_recorded(env: Env, fake: FakeClaude) -> None:
    assert env.run("add", "memory", "--client", "agy")[0] == 0
    assert (env.project / ".agents/mcp_config.json").exists()
    assert not (env.project / ".mcp.json").exists() and not fake.calls
    assert 'clients = ["agy"]' in config_text(env)


def test_the_configured_clients_win_over_detection(env: Env, fake: FakeClaude) -> None:
    assert env.run("config", "set", "--local", "clients", '["copilot"]')[0] == 0
    assert env.run("add", "docs")[0] == 0
    assert (env.project / ".github/mcp.json").exists() and not (env.project / ".mcp.json").exists()


def test_an_unknown_client_or_component_fails(env: Env, fake: FakeClaude) -> None:
    assert "not one of" in env.run("add", "memory", "--client", "vim")[1]
    assert "not a component" in env.run("add", "nope")[1]


def test_without_clients_it_asks_for_one(
    env: Env, fake: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_activate, "detect_clients", lambda: [("claude", None)])
    assert "no client found" in env.run("add", "memory")[1]


def test_a_broken_settings_file_stops_before_writing_more(env: Env, fake: FakeClaude) -> None:
    (env.project / ".mcp.json").write_text("{nope", encoding="utf-8")
    code, out = env.run("add", "memory")
    assert code == 1 and "not valid JSON" in out
    assert (env.project / ".mcp.json").read_text(encoding="utf-8") == "{nope"


def test_add_without_a_component_installs_the_declared_ones_after_confirming(
    env: Env, fake: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    (env.project / ".episteme" / "config.toml").write_text(
        'project = "p"\ncomponents = ["memory", "docs"]\n', encoding="utf-8"
    )
    monkeypatch.setattr(add, "interactive", lambda: True)
    monkeypatch.setattr(_common, "interactive", lambda: True)
    # trusts the clone's file, then applies it
    assert env.run("add", input="y\ny\n")[0] == 0
    assert read(env, ".mcp.json")["mcpServers"].keys() == {"episteme-memory", "episteme-docs"}


def test_add_without_a_component_needs_a_terminal(env: Env, fake: FakeClaude) -> None:
    assert "name a component" in env.run("add")[1]
    project_config.write_project_setting(
        env.vault, env.project, project_config.Change(("components",), "docs", True)
    )
    code, out = env.run("add")
    assert code == 1 and "confirm in a terminal" in out
    assert not (env.project / ".mcp.json").exists()


def test_add_without_init_asks_for_the_vault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env(tmp_path, monkeypatch)
    assert "Run `episteme init` first" in env.run("add", "memory")[1]


# messages --------------------------------------------------------------------------------


def vault_messages(env: Env) -> object:
    from episteme.core.vault import load_config

    return load_config(env.vault).messages.enabled


def test_messages_stay_off_without_a_terminal(env: Env, fake: FakeClaude) -> None:
    code, out = env.run("add", "messages")
    assert code == 0 and "left as it is" in out and "restart the agent sessions" in out
    assert vault_messages(env) is False


def test_declining_keeps_messages_as_they_were(
    env: Env, fake: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert env.run("config", "set", "messages.enabled", "true")[0] == 0
    monkeypatch.setattr(add, "interactive", lambda: True)
    assert env.run("add", "messages", input="n\n")[0] == 0
    assert vault_messages(env) is True  # installing never turns it off either


def test_messages_asks_in_a_terminal(
    env: Env, fake: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(add, "interactive", lambda: True)
    assert env.run("add", "messages", input="y\n")[0] == 0
    assert vault_messages(env) is True


def test_the_other_components_do_not_touch_messages(env: Env, fake: FakeClaude) -> None:
    before = (env.vault / "episteme.toml").read_bytes()
    env.run("add", "docs")
    assert (env.vault / "episteme.toml").read_bytes() == before


# remove: the round trip ------------------------------------------------------------------

USER_SETTINGS = {
    "model": "opus",
    "permissions": {"allow": ["Bash(ls *)"], "deny": ["Read(.env)"]},
    "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}]},
    "enabledPlugins": {"mine@other": True},
}


def seed(env: Env, indent: int) -> None:
    files = {
        ".mcp.json": {"mcpServers": {"codescene": {"command": "cs"}}},
        ".claude/settings.local.json": USER_SETTINGS,
        ".agents/mcp_config.json": {"mcpServers": {"other": {"command": "x"}}},
        ".agents/hooks.json": {"mine": {"Stop": []}},
        ".github/mcp.json": {"mcpServers": {"other": {"type": "local", "command": "x"}}},
    }
    for rel, data in files.items():
        (env.project / rel).parent.mkdir(parents=True, exist_ok=True)
        # Claude Code rewrites its settings file with 2 spaces on every plugin install
        style = 2 if rel == ".claude/settings.local.json" else indent
        (env.project / rel).write_text(dump(data, style), encoding="utf-8", newline="\n")


@pytest.mark.parametrize("indent", [2, 4])
def test_add_then_remove_gives_back_the_same_bytes(env: Env, fake: FakeClaude, indent: int) -> None:
    seed(env, indent)
    before = snapshot(env)
    config = config_text(env)
    assert env.run("add", "memory")[0] == 0
    assert snapshot(env) != before
    assert env.run("add", "docs")[0] == 0
    assert env.run("remove", "memory")[0] == 0
    assert "Read(~/.episteme/**)" in read(env, ".claude/settings.local.json")["permissions"]["deny"]
    assert env.run("remove", "docs")[0] == 0
    after = snapshot(env)
    assert after.pop(".episteme/config.toml") == config.encode()
    assert after == {k: v for k, v in before.items() if k != ".episteme/config.toml"}


@pytest.mark.parametrize("group", project_config.PLUGIN_ONLY)
def test_add_then_remove_leaves_no_file_the_project_did_not_have(
    env: Env, fake: FakeClaude, group: str
) -> None:
    before = snapshot(env)
    env.run("add", "memory")
    env.run("add", group)
    env.run("remove", group)
    env.run("remove", "memory")
    assert set(snapshot(env)) == set(before)
    assert not (env.project / ".claude").exists() and not (env.project / ".agents").exists()
    assert not (env.project / ".github").exists()


def test_removing_one_component_keeps_the_base_block_and_the_hooks_entry(
    env: Env, fake: FakeClaude
) -> None:
    env.run("add", "memory")
    env.run("add", "docs")
    assert env.run("remove", "docs")[0] == 0
    assert "Read(~/.episteme/**)" in read(env, ".claude/settings.local.json")["permissions"]["deny"]
    assert (env.project / ".agents/hooks.json").exists()
    assert list(read(env, ".mcp.json")["mcpServers"]) == ["episteme-memory"]
    assert ["plugin", "uninstall", "episteme-docs@episteme", "--scope", "local"] in fake.calls


def test_remove_keeps_the_rest_of_the_project_config(env: Env, fake: FakeClaude) -> None:
    env.run("config", "set", "--local", "memory.hooks", "false")
    env.run("add", "memory")
    env.run("remove", "memory")
    assert "[memory]" in config_text(env) and "hooks = false" in config_text(env)
    assert 'components = []' in config_text(env)


def test_removing_what_is_not_active_changes_nothing(env: Env, fake: FakeClaude) -> None:
    before = snapshot(env)
    assert env.run("remove", "docs")[0] == 0
    assert snapshot(env) == before


def test_remove_outside_a_project_asks_for_init(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env(tmp_path, monkeypatch)
    env.run("init", "--global")
    assert "run `episteme init`" in env.run("remove", "memory")[1]


def test_what_the_person_changed_after_add_is_left(env: Env, fake: FakeClaude) -> None:
    env.run("add", "memory")
    path = env.project / ".claude/settings.local.json"
    settings = json.loads(path.read_text(encoding="utf-8"))
    settings["autoMemoryEnabled"] = True  # the person turned it back on
    settings["permissions"]["allow"].append("Bash(git *)")
    path.write_text(dump(settings), encoding="utf-8", newline="\n")
    env.run("remove", "memory")
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "autoMemoryEnabled": True,
        "permissions": {"allow": ["Bash(git *)"]},
    }


def test_a_failing_claude_stops_remove_with_the_files_untouched(
    env: Env, fake: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    env.run("add", "memory")
    before = snapshot(env)

    def broken(args: list[str], root: Path) -> str:
        raise claude.ClaudeError("claude is down")

    monkeypatch.setattr(claude, "run", broken)
    code, out = env.run("remove", "memory")
    assert code == 1 and "claude is down" in out
    assert snapshot(env) == before


# the module: install and uninstall -------------------------------------------------------


@dataclass
class Machine:
    """The package manager, replaced: a uv environment whose commands are recorded."""

    ran: list[list[str]] = field(default_factory=list)
    installed: set[str] = field(default_factory=set)
    relaunched: list[list[str]] = field(default_factory=list)
    prefix: Path = Path()


@pytest.fixture
def machine(env: Env, fake: FakeClaude, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Machine:
    prefix = tmp_path / "tool"
    box = Machine(prefix=prefix)
    prefix.mkdir()
    (prefix / "uv-receipt.toml").write_text(RECEIPT, encoding="utf-8")
    monkeypatch.setattr(components, "installed", lambda name: name in box.installed)
    real = manager.environment
    monkeypatch.setattr(manager, "environment", lambda p=None: real(prefix))
    monkeypatch.setattr(manager, "processes", lambda: [])
    monkeypatch.setattr(manager, "is_windows", lambda: False)  # the POSIX path is under test
    monkeypatch.setattr(manager, "execute", box.ran.append)
    monkeypatch.setattr(add, "_spawn", lambda args: box.relaunched.append(args) or 0)
    monkeypatch.setattr(tags, "cli_minor", lambda: (0, 42))
    return box


@pytest.fixture
def module_repo(tmp_path: Path) -> str:
    tagged = ("0.42.0", "0.42.2", "0.43.0")
    return make_repo(tmp_path / "docs-repo", "episteme-mod-docs", "episteme_docs", tagged)


def test_add_installs_the_module_at_the_highest_patch_and_relaunches(
    env: Env, machine: Machine, module_repo: str
) -> None:
    code, out = env.run("add", "docs", "--source", module_repo)
    assert code == 0, out
    assert "warning: taking docs from" in out
    (command,) = machine.ran
    assert command[:4] == ["uv", "tool", "install", "git+file:///src/cli@71b5300"]
    assert command[4:9] == ["--no-sources", "--python", "3.14", "--prerelease", "allow"]
    withs = [command[i + 1] for i, word in enumerate(command) if word == "--with"]
    assert withs == [
        "git+file:///src/mem@v0.42.0", "rich", f"git+{module_repo}@v0.42.2",
    ]  # fmt: skip
    (relaunch,) = machine.relaunched
    assert relaunch[0].endswith(str(Path("bin") / "episteme")) and relaunch[1:4] == [
        "_activate", "docs", "--root",
    ]  # fmt: skip
    assert "--scope" not in relaunch and "--vault" not in relaunch  # the default is not passed
    assert not (env.project / ".mcp.json").exists()  # the new process writes the files


def test_add_passes_the_client_to_the_new_process(
    env: Env, machine: Machine, module_repo: str
) -> None:
    env.run("add", "docs", "--source", module_repo, "--client", "agy", "--scope", "project")
    relaunch = machine.relaunched[0]
    assert relaunch[relaunch.index("--client") + 1] == "agy"
    assert relaunch[relaunch.index("--scope") + 1] == "project"


def test_a_module_already_installed_is_not_reinstalled(
    env: Env, machine: Machine, module_repo: str
) -> None:
    machine.installed.add("docs")
    assert env.run("add", "docs", "--source", module_repo)[0] == 0
    assert machine.ran == [] and machine.relaunched == []
    assert (env.project / ".mcp.json").exists()


@pytest.mark.parametrize("group", project_config.PLUGIN_ONLY)
def test_a_skill_group_never_installs_a_package(
    env: Env, machine: Machine, monkeypatch: pytest.MonkeyPatch, group: str
) -> None:
    def no_tags(*_args: object, **_kwargs: object) -> str:
        raise AssertionError("a skill group must not look up tags")

    monkeypatch.setattr(tags, "module_tag", no_tags)
    assert env.run("add", group)[0] == 0
    assert machine.ran == [] and machine.relaunched == []


def test_the_default_source_is_github_and_ssh_when_the_cli_came_by_ssh(
    env: Env, machine: Machine, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[tuple[str, bool]] = []

    def module_tag(url: str, minor: tuple[int, int], protected: bool = True) -> tuple[str, str]:
        seen.append((url, protected))
        return url, "v0.42.9"

    monkeypatch.setattr(tags, "module_tag", module_tag)
    env.run("add", "docs")
    receipt = RECEIPT.replace("file:///src/cli", "ssh://git@github.com/o/cli")
    (tmp_path / "tool" / "uv-receipt.toml").write_text(receipt, encoding="utf-8")
    env.run("add", "docs")
    assert seen == [
        ("https://github.com/Bajmein/episteme-docs", True),
        ("ssh://git@github.com/Bajmein/episteme-docs", True),
    ]
    assert "git+https://github.com/Bajmein/episteme-docs@v0.42.9" in machine.ran[0]


def test_the_module_is_installed_from_the_url_that_answered(
    env: Env, machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    ssh = tags.repo_url("docs", ssh=True)

    def read_tags(repo: str, *_args: object, **_options: object) -> list[str]:
        if repo != ssh:
            raise tags.GitError("no username")
        return ["v0.42.9"]

    monkeypatch.setattr(tags, "read_tags", read_tags)
    code, out = env.run("add", "docs")
    assert code == 0, out
    assert f"git+{ssh}@v0.42.9" in machine.ran[0]


def test_source_must_be_a_git_url(env: Env, machine: Machine) -> None:
    code, out = env.run("add", "docs", "--source", "/some/path")
    assert code == 1 and "--source must be a git URL" in out and machine.ran == []


def test_no_tag_of_the_minor_stops_before_installing(
    env: Env, machine: Machine, tmp_path: Path
) -> None:
    repo = make_repo(tmp_path / "r", "episteme-mod-docs", "episteme_docs", ("0.43.0",))
    code, out = env.run("add", "docs", "--source", repo)
    assert code == 1 and "no v0.42.*" in out and machine.ran == []


def test_running_servers_stop_the_install(
    env: Env, machine: Machine, module_repo: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve = f"{machine.prefix}{os.sep}bin{os.sep}python -m episteme serve memory"
    monkeypatch.setattr(manager, "processes", lambda: [(99, serve)])
    code, out = env.run("add", "docs", "--source", module_repo)
    assert code == 1 and "servers of this environment are running (pid 99)" in out
    assert machine.ran == [] and machine.relaunched == []


def test_an_unknown_receipt_prints_the_command_and_changes_nothing(
    env: Env, machine: Machine, module_repo: str, tmp_path: Path
) -> None:
    (tmp_path / "tool" / "uv-receipt.toml").write_text(RECEIPT + "[future]\n", encoding="utf-8")
    code, out = env.run("add", "docs", "--source", module_repo)
    assert code == 1 and "Run this yourself" in out and f"git+{module_repo}@v0.42.2" in out
    assert machine.ran == [] and machine.relaunched == []
    assert 'components = []' in config_text(env)


def test_a_failing_install_or_relaunch_is_an_error(
    env: Env, machine: Machine, module_repo: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(command: list[str]) -> None:
        raise manager.InstallError("`uv` failed.")

    monkeypatch.setattr(manager, "execute", broken)
    assert "`uv` failed." in env.run("add", "docs", "--source", module_repo)[1]
    monkeypatch.setattr(manager, "execute", machine.ran.append)
    monkeypatch.setattr(add, "_spawn", lambda args: 3)
    assert env.run("add", "docs", "--source", module_repo)[0] == 1


def test_activate_resyncs_every_listed_component_and_skips_what_is_not_installed(
    env: Env, machine: Machine
) -> None:
    machine.installed.update({"memory"})
    for name in ("memory", "docs"):
        project_config.write_project_setting(
            env.vault, env.project, project_config.Change(("components",), name, True)
        )
    code, out = env.run("_activate", "--root", str(env.project))
    assert code == 0 and "docs: not installed here" in out
    assert list(read(env, ".mcp.json")["mcpServers"]) == ["episteme-memory"]
    first = snapshot(env)
    assert env.run("_activate", "--root", str(env.project))[0] == 0
    assert snapshot(env) == first  # a resync of an active project writes the same bytes


def test_agy_declares_the_everyday_tools_from_the_start(env: Env, fake: FakeClaude) -> None:
    for component in ("memory", "docs", "messages"):
        assert env.run("add", component)[0] == 0
    servers = read(env, ".agents/mcp_config.json")["mcpServers"]
    eager = {"eager": True}
    names = ("context", "search", "read", "remember", "revise")
    assert servers["episteme-memory"]["tools"] == dict.fromkeys(names, eager)
    assert servers["episteme-messages"]["tools"] == {"messages": eager}
    assert "tools" not in servers["episteme-docs"]


def test_activate_adds_the_eager_tools_to_a_project_of_an_older_version(
    env: Env, fake: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = snapshot(env)
    with monkeypatch.context() as older:
        older.setattr(agy, "_EAGER", {})
        assert env.run("add", "memory")[0] == 0
    assert "tools" not in read(env, agy.MCP_FILE)["mcpServers"]["episteme-memory"]
    assert env.run("_activate", "--root", str(env.project))[0] == 0
    assert "context" in read(env, agy.MCP_FILE)["mcpServers"]["episteme-memory"]["tools"]
    assert env.run("remove", "memory")[0] == 0
    assert snapshot(env).keys() == before.keys()


def test_activate_refuses_a_project_it_does_not_trust(env: Env, machine: Machine) -> None:
    config = env.project / ".episteme" / "config.toml"
    config.write_text('components = ["docs"]\n', encoding="utf-8")
    code, out = env.run("_activate", "docs", "--root", str(env.project))
    assert code == 1 and "not trusted" in out


def test_the_hidden_command_is_not_listed(env: Env) -> None:
    assert "_activate" not in env.run("--help")[1]


# remove --uninstall ----------------------------------------------------------------------


def other_project(env: Env, tmp_path: Path, component: str | None) -> Path:
    root = tmp_path / "other"
    (root / ".episteme").mkdir(parents=True)
    names = f'["{component}"]' if component else "[]"
    (root / ".episteme" / "config.toml").write_text(f"components = {names}\n", encoding="utf-8")
    project_config.record_trust(env.vault, root)
    return root


def test_uninstall_drops_the_module_when_no_project_uses_it(
    env: Env, machine: Machine, tmp_path: Path
) -> None:
    machine.installed.add("memory")
    env.run("add", "memory")
    other_project(env, tmp_path, None)
    code, out = env.run("remove", "memory", "--uninstall")
    assert code == 0 and "memory: uninstalled" in out
    (command,) = machine.ran
    assert "git+file:///src/mem@v0.42.0" not in command and "rich" in command


def test_uninstall_keeps_the_module_while_another_project_activates_it(
    env: Env, machine: Machine, tmp_path: Path
) -> None:
    machine.installed.add("memory")
    env.run("add", "memory")
    other = other_project(env, tmp_path, "memory")
    code, out = env.run("remove", "memory", "--uninstall")
    assert code == 0 and "stays installed" in out
    assert os.path.normcase(str(other)) in os.path.normcase(out)  # the registry keeps normcase
    assert machine.ran == []


def test_uninstall_keeps_the_module_when_another_config_cannot_be_read(
    env: Env, machine: Machine, tmp_path: Path
) -> None:
    machine.installed.add("memory")
    env.run("add", "memory")
    other = other_project(env, tmp_path, "memory")
    too_big = b"#" * (project_config.MAX_BYTES + 1)  # refused on Windows too, unlike a chmod
    project_config.config_path(other).write_bytes(too_big)
    code, out = env.run("remove", "memory", "--uninstall")
    assert code == 0 and "memory stays installed: " in out and "is larger than" in out
    assert machine.ran == []


@pytest.mark.parametrize(
    "case",
    [
        ('components = ["memory"\n', "cannot read"),
        ('components = ["memory"]\nnope = 1\nclients = 3\n', "clients must be"),
        ('components = ["memory"]\n# edited by hand\n', "still active in"),
        ("a = " + "[" * 30000, "cannot read"),
        ("a = " + "1" * 5000, "cannot read"),  # over int's digit limit: a plain ValueError
    ],
    ids=["broken", "invalid", "edited", "nested", "digits"],
)
def test_uninstall_keeps_the_module_when_another_config_was_changed_by_hand(
    env: Env, machine: Machine, tmp_path: Path, case: tuple[str, str]
) -> None:
    text, reason = case
    machine.installed.add("memory")
    env.run("add", "memory")
    other = other_project(env, tmp_path, "memory")
    project_config.config_path(other).write_text(text, encoding="utf-8")
    code, out = env.run("remove", "memory", "--uninstall")
    assert code == 0 and "memory stays installed: " in out and reason in out
    assert machine.ran == []


def test_uninstall_keeps_the_module_while_another_project_still_has_what_add_wrote(
    env: Env, machine: Machine, tmp_path: Path
) -> None:
    """Another project dropped the component from its config.toml by hand: its clients still
    hold what ``add`` wrote."""
    machine.installed.add("memory")
    other = other_project(env, tmp_path, None)
    os.chdir(other)
    assert env.run("add", "memory", "--client", "claude")[0] == 0
    project_config.config_path(other).write_text("components = []\n", encoding="utf-8")
    project_config.record_trust(env.vault, other)
    os.chdir(env.project)
    assert env.run("add", "memory", "--client", "claude")[0] == 0
    code, out = env.run("remove", "memory", "--uninstall")
    assert code == 0 and "memory stays installed: still applied in " in out
    assert os.path.normcase(str(other)) in os.path.normcase(out) and machine.ran == []


def test_uninstall_says_the_path_of_a_config_that_cannot_be_read_once(
    env: Env, machine: Machine, tmp_path: Path
) -> None:
    machine.installed.add("memory")
    env.run("add", "memory")
    other = other_project(env, tmp_path, "memory")
    project_config.config_path(other).write_bytes(b"#" * (project_config.MAX_BYTES + 1))
    out = env.run("remove", "memory", "--uninstall")[1]
    registered = os.path.normcase(str(other.resolve()))  # how the registry keeps it
    assert os.path.normcase(out).count(registered) == 1


@pytest.mark.parametrize("key", ["", "relative", "/a\0b"])
def test_uninstall_stops_on_a_registry_with_an_impossible_path(
    env: Env, machine: Machine, key: str
) -> None:
    machine.installed.add("memory")
    env.run("add", "memory")
    registry = env.vault / ".index" / "trust.json"
    data = json.loads(registry.read_text(encoding="utf-8"))
    data["projects"][key] = "0"
    registry.write_text(json.dumps(data), encoding="utf-8")
    before = registry.read_bytes()
    code, out = env.run("remove", "memory", "--uninstall")
    assert code == 1 and f"{registry} is damaged" in out
    assert registry.read_bytes() == before and machine.ran == []


def test_uninstall_forgets_projects_that_no_longer_exist_before_counting(
    env: Env, machine: Machine, tmp_path: Path
) -> None:
    machine.installed.add("memory")
    env.run("add", "memory")
    gone = other_project(env, tmp_path, "memory")
    shutil.rmtree(gone)
    code, out = env.run("remove", "memory", "--uninstall")
    assert code == 0 and len(machine.ran) == 1
    assert os.path.normcase(f"forgot {gone}") in os.path.normcase(out)
    trust = json.loads((env.vault / ".index" / "trust.json").read_text("utf-8"))["projects"]
    assert os.path.normcase(str(gone.resolve())) not in trust


def test_uninstall_through_pipx_uninjects(
    env: Env, machine: Machine, tmp_path: Path
) -> None:
    (tmp_path / "tool" / "uv-receipt.toml").unlink()
    (tmp_path / "tool" / "pipx_metadata.json").write_text(
        '{"main_package": {"package": "episteme-cli"}}', encoding="utf-8"
    )
    machine.installed.add("memory")
    env.run("add", "memory")
    assert env.run("remove", "memory", "--uninstall")[0] == 0
    assert machine.ran == [["pipx", "uninject", "episteme-cli", "episteme-mod-memory"]]


@pytest.mark.parametrize("group", project_config.PLUGIN_ONLY)
def test_uninstall_of_a_component_that_is_not_installed_or_has_no_package(
    env: Env, machine: Machine, group: str
) -> None:
    env.run("add", group)
    assert env.run("remove", group, "--uninstall")[0] == 0
    assert env.run("remove", "docs", "--uninstall")[0] == 0
    assert machine.ran == []


def test_remove_without_uninstall_leaves_the_module(env: Env, machine: Machine) -> None:
    machine.installed.add("memory")
    env.run("add", "memory")
    assert env.run("remove", "memory")[0] == 0
    assert machine.ran == []


def test_the_reason_to_keep_names_the_project_unless_the_error_names_its_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whether the error already names the config file is what it says (``path``), not a
    substring: a message that merely contains the path still gets the project."""
    remove = importlib.import_module("episteme.cli.remove")
    config = project_config.config_path(tmp_path)

    def failing(error: project_config.ProjectConfigError):
        def load(root: Path, component: str | None = None) -> None:
            raise error

        return load

    named = project_config.ProjectConfigError(f"cannot read {config}: nope.", config)
    monkeypatch.setattr(project_config, "load_project_config", failing(named))
    assert remove._why_keep(tmp_path, tmp_path, "memory") == f"cannot read {config}: nope"
    mentioned = project_config.ProjectConfigError(f"clients must be a list (see {config}).")
    monkeypatch.setattr(project_config, "load_project_config", failing(mentioned))
    why = remove._why_keep(tmp_path, tmp_path, "memory")
    assert why == f"{tmp_path}: clients must be a list (see {config})"
