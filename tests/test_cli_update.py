"""``episteme update``: the common minor, the commands and the resync (M4.4).

git is real (``file://`` repos with tags); the package manager and the relaunch are replaced.
"""

from __future__ import annotations

import importlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from cli_env import Env, make_env
from test_install import make_repo

from episteme.core import components, project_config
from episteme.install import manager, tags

add = importlib.import_module("episteme.cli.add")


@dataclass
class Box:
    prefix: Path
    cli: str = ""
    memory: str = ""
    ran: list[list[str]] = field(default_factory=list)
    spawned: list[list[str]] = field(default_factory=list)

    def receipt(self, cli_ref: str, memory_ref: str, extra: str = "") -> None:
        (self.prefix / "uv-receipt.toml").write_text(
            "[tool]\nrequirements = [\n"
            f'  {{ name = "episteme-cli", git = "{self.cli}?rev={cli_ref}" }},\n'
            f'  {{ name = "episteme-mod-memory", git = "{self.memory}?rev={memory_ref}" }},\n'
            f'{extra}]\npython = "3.14"\n',
            encoding="utf-8",
        )


def build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cli: tuple, memory: tuple
) -> tuple[Env, Box]:
    env = make_env(tmp_path, monkeypatch)
    box = Box(tmp_path / "tool")
    box.prefix.mkdir()
    box.cli = make_repo(tmp_path / "cli", "episteme-cli", "episteme_cli", cli)
    box.memory = make_repo(tmp_path / "mem", "episteme-mod-memory", "episteme_memory", memory)
    box.receipt("v0.42.0", "v0.42.0")
    real = manager.environment
    monkeypatch.setattr(manager, "environment", lambda p=None: real(box.prefix))
    monkeypatch.setattr(manager, "processes", lambda: [])
    monkeypatch.setattr(manager, "is_windows", lambda: False)
    monkeypatch.setattr(manager, "execute", box.ran.append)
    monkeypatch.setattr(add, "_spawn", lambda args: box.spawned.append(args) or 0)
    monkeypatch.setattr(tags, "cli_minor", lambda: (0, 42))
    monkeypatch.setattr(components, "installed", lambda name: name == "memory")
    assert env.run("init")[0] == 0
    return env, box


@pytest.fixture
def box(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Env, Box]:
    return build(tmp_path, monkeypatch, ("0.42.0", "0.42.1", "0.43.0"), ("0.42.0", "0.42.2"))


def withs(command: list[str]) -> list[str]:
    return [command[i + 1] for i, word in enumerate(command) if word == "--with"]


def test_a_module_that_lags_holds_the_minor_and_says_which(box: tuple[Env, Box]) -> None:
    env, machine = box
    code, out = env.run("update")
    assert code == 0, out
    assert "staying on v0.42: memory has no v0.43.* tag yet" in out
    (command,) = machine.ran
    assert command[3] == f"git+{machine.cli}@v0.42.1"
    assert withs(command) == [f"git+{machine.memory}@v0.42.2"]
    assert "--python" in command
    assert out.count("warning: ") == 2  # both sources are file://, not GitHub


def test_the_projects_are_resynced_after_the_install(box: tuple[Env, Box]) -> None:
    env, machine = box
    env.run("update")
    (spawn,) = machine.spawned
    assert spawn[0].endswith(str(Path("bin") / "episteme"))
    assert spawn[1:3] == ["_activate", "--root"]
    assert spawn[3] == os.path.normcase(str(env.project.resolve()))  # the trust key is normcased
    assert len(spawn) == 4


def test_the_newest_minor_is_taken_when_all_have_it(tmp_path, monkeypatch) -> None:
    env, machine = build(tmp_path, monkeypatch, ("0.42.0", "0.43.1"), ("0.42.0", "0.43.0"))
    code, out = env.run("update")
    assert code == 0 and "staying" not in out
    (command,) = machine.ran
    assert command[3].endswith("@v0.43.1") and withs(command)[0].endswith("@v0.43.0")


def test_tags_that_are_not_final_do_not_count(tmp_path, monkeypatch) -> None:
    env, machine = build(tmp_path, monkeypatch, ("0.42.0", "0.42.1"), ("0.42.0",))
    for name in ("v0.43.0-rc1", "v0.43"):
        make_tag = importlib.import_module("test_install").git
        make_tag("tag", name, cwd=tmp_path / "cli")
    code, out = env.run("update")
    assert code == 0 and "staying" not in out and machine.ran[0][3].endswith("@v0.42.1")


def test_at_the_highest_tags_nothing_is_reinstalled_but_projects_are_resynced(
    box: tuple[Env, Box],
) -> None:
    env, machine = box
    machine.receipt("v0.42.1", "v0.42.2")
    code, out = env.run("update")
    assert code == 0 and "already at the highest tags" in out
    assert machine.ran == [] and len(machine.spawned) == 1


def test_other_modules_and_options_are_kept(box: tuple[Env, Box]) -> None:
    env, machine = box
    machine.receipt("v0.42.0", "v0.42.0", '  { name = "rich" },\n')
    env.run("update")
    assert withs(machine.ran[0])[-1] == "rich"


def test_a_cli_from_pypi_stays_and_the_modules_follow_its_minor(box: tuple[Env, Box]) -> None:
    env, machine = box
    (machine.prefix / "uv-receipt.toml").write_text(
        "[tool]\nrequirements = [\n"
        '  { name = "episteme-cli", specifier = ">=0.42" },\n'
        f'  {{ name = "episteme-mod-memory", git = "{machine.memory}?rev=v0.42.0" }},\n]\n',
        encoding="utf-8",
    )
    code, out = env.run("update")
    assert code == 0 and "cli: not installed from git" in out
    assert machine.ran[0][3] == "episteme-cli>=0.42"
    assert withs(machine.ran[0]) == [f"git+{machine.memory}@v0.42.2"]


def test_a_module_without_a_tag_of_the_installed_minor_stops(tmp_path, monkeypatch) -> None:
    env, machine = build(tmp_path, monkeypatch, ("0.42.0",), ("0.43.0",))
    code, out = env.run("update")
    assert code == 1 and "share no" in out and machine.ran == []


def test_an_unreachable_repo_stops_before_installing(box: tuple[Env, Box]) -> None:
    env, machine = box
    machine.receipt("v0.42.0", "v0.42.0")
    text = (machine.prefix / "uv-receipt.toml").read_text(encoding="utf-8")
    (machine.prefix / "uv-receipt.toml").write_text(
        text.replace(machine.memory, (machine.prefix / "nope").as_uri()), encoding="utf-8"
    )
    code, out = env.run("update")
    assert code == 1 and "could not list" in out and machine.ran == []


def test_every_unreachable_repo_is_named_with_a_blank_line_between(
    box: tuple[Env, Box], monkeypatch: pytest.MonkeyPatch
) -> None:
    env, machine = box
    monkeypatch.setattr(tags, "RETRY_PAUSE", 0)
    text = (machine.prefix / "uv-receipt.toml").read_text(encoding="utf-8")
    gone = {machine.cli: (machine.prefix / "no-cli").as_uri(),
            machine.memory: (machine.prefix / "no-memory").as_uri()}
    for here, there in gone.items():
        text = text.replace(here, there)
    (machine.prefix / "uv-receipt.toml").write_text(text, encoding="utf-8")
    code, out = env.run("update")
    assert code == 1 and machine.ran == []
    assert out.count("could not list the tags of") == 2
    assert "no-cli" in out and "no-memory" in out
    assert re.search(r"\n[ \t]*\n[^\n]*could not list the tags of", out)


def test_running_servers_stop_the_install(box: tuple[Env, Box], monkeypatch) -> None:
    env, machine = box
    running = f"{machine.prefix}{os.sep}bin{os.sep}python x"
    monkeypatch.setattr(manager, "processes", lambda: [(4242, running)])
    code, out = env.run("update")
    assert code == 1 and "4242" in out and machine.ran == [] and machine.spawned == []


def test_windows_and_unknown_environments_only_print(box: tuple[Env, Box], monkeypatch) -> None:
    env, machine = box
    monkeypatch.setattr(manager, "is_windows", lambda: True)
    code, out = env.run("update")
    assert code == 1 and "uv tool install" in out and "does not reinstall itself" in out
    assert machine.ran == [] and machine.spawned == []
    (machine.prefix / "uv-receipt.toml").unlink()
    code, out = env.run("update")
    assert code == 1 and "Run this yourself" in out


def test_an_unreadable_receipt_prints_and_runs_nothing(box: tuple[Env, Box]) -> None:
    env, machine = box
    (machine.prefix / "uv-receipt.toml").write_text('[tool]\nextra = 1\nrequirements = []\n')
    code, out = env.run("update")
    assert code == 1 and "nothing was run" in out and machine.ran == []


def test_pipx_upgrades_then_injects_each_module(box: tuple[Env, Box], monkeypatch) -> None:
    env, machine = box
    (machine.prefix / "uv-receipt.toml").unlink()
    (machine.prefix / "pipx_metadata.json").write_text(
        '{"main_package": {"package": "episteme-cli"}}', encoding="utf-8"
    )
    monkeypatch.setattr(
        tags, "published", lambda url, protected=True: (url, ["v0.42.3", "v0.42.0", "v0.41.0"])
    )
    code, out = env.run("update")
    assert code == 0, out
    assert machine.ran[0] == ["pipx", "upgrade", "episteme-cli"]
    assert machine.ran[1][:4] == ["pipx", "inject", "--force", "episteme-cli"]
    assert machine.ran[1][4].endswith("episteme-memory@v0.42.3")


def test_a_private_module_is_updated_from_its_ssh_url(box: tuple[Env, Box], monkeypatch) -> None:
    env, machine = box
    machine.cli, machine.memory = tags.repo_url("cli"), tags.repo_url("memory")
    machine.receipt("v0.42.0", "v0.42.0")

    def read_tags(repo: str, *_args: object, **_options: object) -> list[str]:
        if repo == machine.memory:
            raise tags.GitError("no username")
        return ["v0.42.1", "v0.42.0"]

    monkeypatch.setattr(tags, "read_tags", read_tags)
    code, out = env.run("update")
    assert code == 0 and "warning" not in out
    assert machine.ran[0][3] == f"git+{machine.cli}@v0.42.1"
    assert withs(machine.ran[0]) == [f"git+{tags.repo_url('memory', ssh=True)}@v0.42.1"]


def test_a_failing_resync_is_reported_and_the_others_still_run(
    box: tuple[Env, Box], monkeypatch, tmp_path: Path
) -> None:
    env, machine = box
    other = tmp_path / "other"
    (other / ".git").mkdir(parents=True)
    (other / ".episteme").mkdir()
    (other / ".episteme" / "config.toml").write_text("components = []\n", encoding="utf-8")
    project_config.record_trust(env.vault, other)
    monkeypatch.setattr(add, "_spawn", lambda args: machine.spawned.append(args) or 1)
    code, out = env.run("update")
    assert code == 1 and len(machine.spawned) == 2 and "could not resync" in out


@pytest.mark.parametrize("name", ["applied.json", "trust.json"])
def test_a_damaged_registry_stops_before_installing(box: tuple[Env, Box], name: str) -> None:
    env, machine = box
    path = env.vault / ".index" / name
    path.write_text("{nope", encoding="utf-8")
    (env.project / ".episteme" / "config.toml").unlink()
    code, out = env.run("update")
    assert code == 1 and f"{path} is damaged" in out and "forgot" not in out
    assert machine.ran == [] and machine.spawned == []
    assert path.read_text(encoding="utf-8") == "{nope"


def test_projects_that_are_gone_are_forgotten_not_resynced(box: tuple[Env, Box]) -> None:
    env, machine = box
    (env.project / ".episteme" / "config.toml").unlink()
    code, out = env.run("update")
    assert code == 0 and "forgot" in out and machine.spawned == []


def test_update_needs_a_vault(tmp_path, monkeypatch) -> None:
    env = make_env(tmp_path, monkeypatch)
    code, out = env.run("update")
    assert code == 1 and "episteme init" in out


def test_the_ssh_url_user_is_not_a_ref() -> None:
    assert tags.git_source("git+ssh://git@github.com/o/r") == ("ssh://git@github.com/o/r", None)
    assert tags.git_source("git+ssh://git@github.com/o/r@v1.2.3") == (
        "ssh://git@github.com/o/r", "v1.2.3",
    )  # fmt: skip
    assert tags.git_source("git+https://h/r") == ("https://h/r", None)
    assert tags.git_source("episteme-cli>=0.42") is None


def test_common_minor() -> None:
    a, b = (0, 42), (0, 43)
    assert tags.common_minor({a, b}, {"x": {a, b}, "y": {a}}) == (a, ["y"])
    assert tags.common_minor({a, b}, {"x": {a, b}}) == (b, [])
    assert tags.common_minor({a}, {"x": {b}}) == (None, ["x"])
    assert tags.common_minor(set(), {}) == (None, [])
