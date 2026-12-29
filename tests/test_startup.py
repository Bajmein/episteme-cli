"""Case 12: the server refuses to start without a valid vault."""

from __future__ import annotations

import os
import subprocess
import sys
from importlib import metadata
from pathlib import Path

import pytest
from cli_env import PERMISSIONS

import episteme
from episteme.core.startup_error import StartupError
from episteme.core.vault import Session, load_config
from episteme.startup import DEFAULT_TOML, ensure_vault, resolve_vault


def _start(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    base = {k: v for k, v in os.environ.items() if k != "EPISTEME_VAULT"}
    return subprocess.run(
        [sys.executable, "-m", "episteme", *args],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=30,
        env={**base, **(env or {})},
    )


def _imported_roots(
    *args: str, stdin: str = ""
) -> tuple[subprocess.CompletedProcess[str], set[str]]:
    """Run ``python -X importtime -m episteme`` and return the top-level modules imported."""
    proc = subprocess.run(
        [sys.executable, "-X", "importtime", "-m", "episteme", *args],
        capture_output=True,
        text=True,
        input=stdin,
        timeout=30,
        env={k: v for k, v in os.environ.items() if k != "EPISTEME_VAULT"},
    )
    roots = {
        line.rsplit("|", 1)[1].strip().split(".")[0]
        for line in proc.stderr.splitlines()
        if line.startswith("import time:") and "|" in line
    }
    return proc, roots


def test_hook_noop_prints_empty_json_without_heavy_imports() -> None:
    proc, roots = _imported_roots("hook", stdin="{}")
    assert proc.returncode == 0
    assert proc.stdout == "{}\n"
    assert not roots & {"mcp", "rich", "typer", "click", "pydantic"}


def test_serve_with_a_missing_vault_does_not_import_rich(
    fake_component: Path, tmp_path: Path
) -> None:
    proc, roots = _imported_roots("serve", "fake", "--vault", str(tmp_path / "nope"))
    assert proc.returncode == 2
    assert "rich" not in roots


def test_default_vault_is_created(fake_component: Path, tmp_path: Path) -> None:
    _start("serve", "fake", env={"HOME": str(tmp_path), "USERPROFILE": str(tmp_path)})
    toml = tmp_path / ".episteme" / "episteme.toml"
    assert toml.is_file()
    assert "checkpoint" not in toml.read_text(encoding="utf-8")


def test_default_vault_without_toml_is_completed(fake_component: Path, tmp_path: Path) -> None:
    (tmp_path / ".episteme" / ".index").mkdir(parents=True)
    _start("serve", "fake", env={"HOME": str(tmp_path), "USERPROFILE": str(tmp_path)})
    assert (tmp_path / ".episteme" / "episteme.toml").is_file()


def test_default_vault_that_is_a_file_fails_cleanly(fake_component: Path, tmp_path: Path) -> None:
    (tmp_path / ".episteme").write_text("x", encoding="utf-8")
    proc = _start("serve", "fake", env={"HOME": str(tmp_path), "USERPROFILE": str(tmp_path)})
    assert proc.returncode != 0
    assert "does not exist or is not a directory" in proc.stderr
    assert "Traceback" not in proc.stderr


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
@pytest.mark.parametrize("make", ["file", "broken link"])
def test_something_in_the_way_of_the_vault_is_not_an_existing_vault(
    tmp_path: Path, make: str
) -> None:
    in_the_way = tmp_path / "in_the_way"
    if make == "file":
        in_the_way.write_text("x", encoding="utf-8")
    else:
        in_the_way.symlink_to(tmp_path / "missing")
    for path in (in_the_way, in_the_way / "vault"):
        with pytest.raises(StartupError, match="cannot write"):
            ensure_vault(path)


@PERMISSIONS
def test_a_default_vault_folder_the_person_closed_is_a_startup_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / ".episteme"
    folder.mkdir()
    folder.chmod(0o500)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("EPISTEME_VAULT", raising=False)
    try:
        with pytest.raises(StartupError, match=r"cannot write .*episteme\.toml: Permission denied"):
            resolve_vault(None)
    finally:
        folder.chmod(0o700)


@PERMISSIONS
def test_serve_in_a_closed_default_vault_fails_in_one_line(
    fake_component: Path, tmp_path: Path
) -> None:
    folder = tmp_path / ".episteme"
    folder.mkdir()
    folder.chmod(0o500)
    try:
        proc = _start("serve", "fake", env={"HOME": str(tmp_path), "USERPROFILE": str(tmp_path)})
    finally:
        folder.chmod(0o700)
    assert proc.returncode != 0 and "cannot write" in proc.stderr
    assert "Traceback" not in proc.stderr


def test_explicit_missing_vault_is_not_created(fake_component: Path, tmp_path: Path) -> None:
    env = {"HOME": str(tmp_path), "USERPROFILE": str(tmp_path)}
    proc = _start("serve", "fake", "--vault", str(tmp_path / "nope"), env=env)
    assert proc.returncode != 0
    assert "does not exist" in proc.stderr
    assert not (tmp_path / ".episteme").exists()


def test_relative_vault_fails(fake_component: Path, tmp_path: Path) -> None:
    proc = _start("serve", "fake", "--vault", "tests/fixtures/vault")
    assert proc.returncode != 0
    assert "not absolute" in proc.stderr


def test_missing_vault_fails(fake_component: Path, tmp_path: Path) -> None:
    proc = _start("serve", "fake", "--vault", str(tmp_path / "nope"))
    assert proc.returncode != 0
    assert "does not exist" in proc.stderr
    assert not (tmp_path / "nope").exists()


def test_vault_without_toml_fails(fake_component: Path, tmp_path: Path) -> None:
    (tmp_path / "notes").mkdir()
    proc = _start("serve", "fake", "--vault", str(tmp_path / "notes"))
    assert proc.returncode != 0
    assert "episteme.toml" in proc.stderr
    assert not (tmp_path / "notes" / ".index").exists()


def test_env_var_is_used(fake_component: Path, tmp_path: Path) -> None:
    proc = _start("serve", "fake", env={"EPISTEME_VAULT": str(tmp_path / "nope")})
    assert proc.returncode != 0
    assert "does not exist" in proc.stderr


def test_package_version_comes_from_the_installed_metadata() -> None:
    assert episteme.__version__ == metadata.version("episteme-cli")


def test_default_toml_session_block_uncommented_loads_the_defaults(tmp_path: Path) -> None:
    lines = DEFAULT_TOML.splitlines()
    start = lines.index("# [session]")
    block = []
    for line in lines[start:]:
        if not line.startswith("# "):
            break
        block.append(line[2:])
    (tmp_path / "episteme.toml").write_text(
        DEFAULT_TOML + "\n" + "\n".join(block) + "\n", encoding="utf-8"
    )

    session = load_config(tmp_path).session

    assert session == Session()
    assert "block_manual_compact" not in DEFAULT_TOML


def test_a_startup_error_does_not_import_mcp(fake_component: Path, tmp_path: Path) -> None:
    for args in (("serve", "fake", "--vault", str(tmp_path / "nope")), ("serve", "nobody")):
        proc, roots = _imported_roots(*args)
        assert proc.returncode == 2
        assert "mcp" not in roots, args


def test_the_light_config_name_is_the_vaults() -> None:
    from episteme import startup
    from episteme.core import errors, startup_error, vault

    assert startup.CONFIG_FILE == vault.CONFIG_FILE
    assert errors.StartupError is startup_error.StartupError
