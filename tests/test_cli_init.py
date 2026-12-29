"""``episteme init``: creates the vault once and detects the clients."""

from __future__ import annotations

import os
import shutil
import stat
import sys
from pathlib import Path

import pytest
from cli_env import PERMISSIONS, Env, make_env

from episteme.cli import _common
from episteme.core import components
from episteme.core.project_config import (
    PLUGIN_ONLY,
    Trust,
    record_trust,
    trust_state,
    trusted_config,
)
from episteme.core.vault import load_config
from episteme.startup import DEFAULT_TOML


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    return make_env(tmp_path, monkeypatch)


def test_init_creates_the_default_vault(env: Env) -> None:
    code, out = env.run("init")
    assert code == 0
    assert f"Vault created: {env.vault}" in out
    assert (env.vault / "episteme.toml").read_text(encoding="utf-8") == DEFAULT_TOML
    assert load_config(env.vault).zones


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
@PERMISSIONS
def test_init_in_a_vault_folder_the_person_closed_says_it_in_one_line(env: Env) -> None:
    env.vault.mkdir()
    env.vault.chmod(0o500)
    try:
        code, out = env.run("init")
    finally:
        env.vault.chmod(0o700)
    assert code == 1 and "Traceback" not in out
    assert f"cannot write {env.vault / 'episteme.toml'}: Permission denied." in out


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_init_makes_the_vault_owner_only(env: Env) -> None:
    env.run("init")
    assert stat.S_IMODE(env.vault.stat().st_mode) == 0o700
    assert stat.S_IMODE((env.vault / "episteme.toml").stat().st_mode) == 0o600


def test_init_twice_does_not_overwrite_episteme_toml(env: Env) -> None:
    env.run("init")
    toml = env.vault / "episteme.toml"
    toml.write_text(DEFAULT_TOML + "\n# mine\n", encoding="utf-8")
    code, out = env.run("init")
    assert code == 0
    assert "already set up" in out
    assert toml.read_text(encoding="utf-8").endswith("# mine\n")


def test_init_uses_the_environment_variable(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    other = env.home / "elsewhere"
    monkeypatch.setenv("EPISTEME_VAULT", str(other))
    assert env.run("init")[0] == 0
    assert (other / "episteme.toml").is_file()
    assert not env.vault.exists()


def test_init_vault_option_wins_over_the_environment(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("EPISTEME_VAULT", str(env.home / "from-env"))
    chosen = env.home / "chosen"
    assert env.run("init", "--vault", str(chosen))[0] == 0
    assert (chosen / "episteme.toml").is_file()
    assert not (env.home / "from-env").exists()


def test_init_rejects_a_relative_vault(env: Env) -> None:
    code, out = env.run("init", "--vault", "relative")
    assert code == 1
    assert "not absolute" in out


def test_init_rejects_a_file_as_vault(env: Env) -> None:
    target = env.home / "file"
    target.write_text("x", encoding="utf-8")
    code, out = env.run("init", "--vault", str(target))
    assert code == 1
    assert "not a directory" in out


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_init_rejects_a_broken_link_as_vault(env: Env) -> None:
    env.vault.symlink_to(env.home / "gone")
    code, out = env.run("init")
    assert code == 1
    assert "not a directory" in out
    assert not (env.home / "gone").exists()


def test_init_rejects_a_file_named_as_the_project_folder(env: Env) -> None:
    taken = env.project / ".episteme"
    taken.write_text("mine", encoding="utf-8")
    code, out = env.run("init")
    assert code == 1
    assert "must be a folder, not a file" in out
    assert taken.read_text(encoding="utf-8") == "mine"


def test_init_global_detects_clients_in_order_and_registers_nothing(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}" if name != "agy" else None)
    code, out = env.run("init", "--global")
    assert code == 0
    order = ("claude: /bin/claude", "agy: not found", "copilot: /bin/copilot")
    assert [out.index(line) for line in order] == sorted(out.index(line) for line in order)
    assert [p.name for p in env.project.iterdir()] == [".git"]


def test_init_global_leaves_the_project_alone(env: Env) -> None:
    code, out = env.run("init", "--global")
    assert code == 0
    assert (env.vault / "episteme.toml").is_file()
    assert not (env.project / ".episteme").exists()
    assert "Project config" not in out


def test_init_in_a_new_project_creates_and_trusts_its_config(env: Env) -> None:
    code, out = env.run("init")
    assert code == 0
    config = env.project / ".episteme" / "config.toml"
    assert config.read_text(encoding="utf-8") == 'project = "project"\ncomponents = []\n'
    assert f"Project config created: {config}" in out
    assert trust_state(env.vault, env.project) is Trust.TRUSTED
    assert "Components: -" in out
    assert "episteme add" not in out


def test_init_twice_keeps_the_project_config(env: Env) -> None:
    env.run("init")
    config = env.project / ".episteme" / "config.toml"
    config.write_text('project = "mine"\ncomponents = ["memory"]\n', encoding="utf-8")
    record_trust(env.vault, env.project)
    code, out = env.run("init")
    assert code == 0
    assert "already trusted" in out
    assert "project = \"mine\"" in config.read_text(encoding="utf-8")


def _container(env: Env) -> Path:
    """A trusted config in the folder that holds the project; its path."""
    config = env.project.parent / ".episteme" / "config.toml"
    config.parent.mkdir()
    config.write_text('project = "container"\ncomponents = []\n', encoding="utf-8")
    env.run("init", "--global")
    record_trust(env.vault, env.project.parent)
    return config


def test_init_in_a_repo_inside_a_configured_folder_makes_its_own_config(env: Env) -> None:
    container = _container(env)
    before = container.read_bytes()
    sub = env.project / "src"
    sub.mkdir()
    os.chdir(sub)
    code, out = env.run("init")
    assert code == 0, out
    config = env.project / ".episteme" / "config.toml"
    assert 'project = "project"' in config.read_text(encoding="utf-8")
    assert str(container) in out and "belongs to another project" in out
    assert container.read_bytes() == before
    assert "belongs to another project" not in env.run("init")[1]


def test_init_in_a_worktree_keeps_the_config_of_its_repo(env: Env) -> None:
    env.run("init")
    tree = env.project / "trees" / "one"
    tree.mkdir(parents=True)
    (tree / ".git").write_text("gitdir: ../../.git/worktrees/one\n", encoding="utf-8")
    os.chdir(tree)
    code, out = env.run("init")
    assert code == 0 and "already trusted" in out
    assert not (tree / ".episteme").exists()


def test_init_outside_a_repo_uses_the_config_above(env: Env) -> None:
    _container(env)
    (env.project / ".git").rmdir()
    code, out = env.run("init")
    assert code == 0 and "already trusted" in out
    assert not (env.project / ".episteme").exists()


def test_init_completes_an_existing_vault_without_episteme_toml(env: Env) -> None:
    env.vault.mkdir()
    (env.vault / "note.md").write_text("x", encoding="utf-8")
    code, out = env.run("init", "--global")
    assert code == 0
    assert f"Vault created: {env.vault}" in out
    assert (env.vault / "episteme.toml").read_text(encoding="utf-8") == DEFAULT_TOML
    assert (env.vault / "note.md").read_text(encoding="utf-8") == "x"


def test_init_in_a_project_completes_a_vault_made_by_record_trust(env: Env) -> None:
    env.vault.mkdir()
    (env.vault / ".index").mkdir()
    assert env.run("init")[0] == 0
    assert load_config(env.vault).zones


def _foreign_clone(env: Env) -> Path:
    config = env.project / ".episteme" / "config.toml"
    config.parent.mkdir()
    config.write_text('project = "theirs"\ncomponents = ["memory"]\n', encoding="utf-8")
    return config


def test_init_asks_before_trusting_a_foreign_config(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    _foreign_clone(env)
    monkeypatch.setattr(_common, "interactive", lambda: True)
    code, out = env.run("init", input="y\n")
    assert code == 0
    assert "unknown on this machine" in out
    assert "project='theirs'" in out
    assert trust_state(env.vault, env.project) is Trust.TRUSTED


def test_init_does_not_trust_a_foreign_config_when_declined(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    _foreign_clone(env)
    monkeypatch.setattr(_common, "interactive", lambda: True)
    code, out = env.run("init", input="n\n")
    assert code == 1
    assert "not applied" in out
    assert trust_state(env.vault, env.project) is Trust.UNKNOWN


def test_init_without_a_terminal_does_not_trust_a_foreign_config(env: Env) -> None:
    _foreign_clone(env)
    code, out = env.run("init")
    assert code == 1
    assert "no terminal" in out
    assert trust_state(env.vault, env.project) is Trust.UNKNOWN


def test_init_yes_trusts_a_foreign_config(env: Env) -> None:
    _foreign_clone(env)
    assert env.run("init", "--yes")[0] == 0
    assert trust_state(env.vault, env.project) is Trust.TRUSTED


def test_init_rejects_an_invalid_project_config(env: Env) -> None:
    config = _foreign_clone(env)
    config.write_text('components = ["nope"]\n', encoding="utf-8")
    code, out = env.run("init", "--yes")
    assert code == 1
    assert "components must be a list" in out
    assert trust_state(env.vault, env.project) is Trust.UNKNOWN


def test_init_reports_declared_components_that_are_not_installed(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    _foreign_clone(env)
    monkeypatch.setattr(components, "installed", lambda name: False)
    code, out = env.run("init", "--yes")
    assert code == 0
    assert "Components: memory" in out
    assert "memory: not installed; run `episteme add memory`" in out


@pytest.mark.parametrize("group", PLUGIN_ONLY)
def test_init_does_not_flag_a_skill_group_which_has_no_package(
    env: Env, monkeypatch: pytest.MonkeyPatch, group: str
) -> None:
    _foreign_clone(env).write_text(f'components = ["{group}"]\n', encoding="utf-8")
    monkeypatch.setattr(components, "installed", lambda name: False)
    code, out = env.run("init", "--yes")
    assert code == 0
    assert f"Components: {group}" in out
    assert "not installed" not in out


def test_init_does_not_flag_an_installed_component(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    _foreign_clone(env)
    monkeypatch.setattr(components, "installed", lambda name: True)
    code, out = env.run("init", "--yes")
    assert code == 0
    assert "not installed" not in out


def test_trusted_config_needs_a_trusted_file(env: Env) -> None:
    env.run("init")
    config = trusted_config(env.vault, env.project)
    assert config is not None and config.components == ()
    (env.project / ".episteme" / "config.toml").write_text(
        'components = ["docs"]\n', encoding="utf-8"
    )
    assert trusted_config(env.vault, env.project) is None  # changed since it was trusted
    record_trust(env.vault, env.project)
    config = trusted_config(env.vault, env.project)
    assert config is not None and config.components == ("docs",)
