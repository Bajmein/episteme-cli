"""``episteme status``: the vault, the clients and the project, trusted or not."""

from __future__ import annotations

from pathlib import Path

import pytest
from cli_env import Env, make_env

from episteme.core.project_config import record_trust


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    return make_env(tmp_path, monkeypatch)


def test_status_without_a_vault_points_to_init_and_creates_nothing(env: Env) -> None:
    code, out = env.run("status")
    assert code == 0
    assert "not initialized" in out
    assert "Project: none" in out
    assert not env.vault.exists()


def test_status_reports_the_vault(env: Env) -> None:
    env.run("init", "--global")
    code, out = env.run("status")
    assert code == 0
    assert f"Vault: {env.vault}" in out
    assert "zones: memory, sesiones, planes" in out
    assert "backup: off" in out


def test_status_fails_on_an_invalid_episteme_toml(env: Env) -> None:
    env.run("init", "--global")
    (env.vault / "episteme.toml").write_text("[backup]\nkeep = 0\n", encoding="utf-8")
    code, out = env.run("status")
    assert code == 1
    assert "is invalid" in out


def test_status_reports_a_trusted_project(env: Env) -> None:
    env.run("init", "--global")
    env.run("config", "set", "--local", "project", "demo")
    env.run("config", "add", "--local", "components", "memory")
    code, out = env.run("status")
    assert code == 0
    assert "(trusted)" in out
    assert "project: demo" in out
    assert "components: memory" in out


def test_status_does_not_apply_a_foreign_project_config(env: Env) -> None:
    env.run("init", "--global")
    (env.project / ".episteme").mkdir()
    (env.project / ".episteme" / "config.toml").write_text('project = "evil"\n', encoding="utf-8")
    code, out = env.run("status")
    assert code == 0
    assert "(unknown)" in out
    assert "not applied" in out
    assert "evil" not in out


def test_status_lists_ignored_keys_of_a_trusted_file(env: Env) -> None:
    env.run("init", "--global")
    file = env.project / ".episteme" / "config.toml"
    file.parent.mkdir()
    file.write_text('project = "demo"\nbackup = "x"\n[memory]\nanything = 1\n', encoding="utf-8")
    record_trust(env.vault, env.project)
    code, out = env.run("status")
    assert code == 0
    assert "ignored keys: backup" in out


def test_status_flags_a_trusted_file_that_changed(env: Env) -> None:
    env.run("init", "--global")
    env.run("config", "set", "--local", "project", "demo")
    file = env.project / ".episteme" / "config.toml"
    file.write_text(file.read_text(encoding="utf-8") + "# edited\n", encoding="utf-8")
    code, out = env.run("status")
    assert code == 0
    assert "(changed)" in out
