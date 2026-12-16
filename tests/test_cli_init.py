"""``episteme init``: creates the vault once and detects the clients."""

from __future__ import annotations

import shutil
import stat
import sys
from pathlib import Path

import pytest
from cli_env import Env, make_env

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


def test_init_detects_clients_in_order_and_registers_nothing(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}" if name != "agy" else None)
    code, out = env.run("init")
    assert code == 0
    order = ("claude: /bin/claude", "agy: not found", "copilot: /bin/copilot")
    assert [out.index(line) for line in order] == sorted(out.index(line) for line in order)
    assert [p.name for p in env.project.iterdir()] == [".git"]
