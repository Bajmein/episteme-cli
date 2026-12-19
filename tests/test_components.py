"""The component contract (D11): entry points for servers, CLI apps and hooks."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import mcp_client
from fake_component import install_fake_component
from typer.testing import CliRunner

from episteme.cli import app
from episteme.core import components

HEAVY = ("typer", "rich", "mcp")


def _run(*args: str, code: str | None = None) -> subprocess.CompletedProcess[str]:
    base = {k: v for k, v in os.environ.items() if k != "EPISTEME_VAULT"}
    cmd = [sys.executable, "-c", code] if code else [sys.executable, "-m", "episteme", *args]
    return subprocess.run(
        cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60, env=base
    )


def test_find_and_names_do_not_import_the_component(fake_component: Path) -> None:
    entry = components.find(components.SERVERS, "fake")
    assert entry is not None
    assert entry.value == "episteme_fake.server:build_server"
    assert "episteme_fake" not in sys.modules
    assert {"fake", "solo"} <= set(components.names(components.CLI))
    assert components.find(components.HOOKS, "nope") is None
    assert components.installed("solo") and not components.installed("nope")


@pytest.mark.anyio
async def test_serve_resolves_a_component_by_entry_point(fake_component: Path, vault: Path) -> None:
    async with mcp_client(vault, server="fake") as c:
        assert await c.call("ping") == (False, "pong")


def test_serve_refuses_a_component_with_another_api_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, vault: Path
) -> None:
    install_fake_component(tmp_path, monkeypatch, api_version=components.API_VERSION + 1)
    proc = _run("serve", "fake", "--vault", str(vault))
    assert proc.returncode == 2
    assert f"API {components.API_VERSION + 1}" in proc.stderr


@pytest.mark.anyio
async def test_serve_reads_the_api_version_of_the_package_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, vault: Path
) -> None:
    install_fake_component(tmp_path, monkeypatch, api_in_init=True)
    async with mcp_client(vault, server="fake") as c:
        assert await c.call("ping") == (False, "pong")


def test_core_exports_the_api_version() -> None:
    from episteme.core import API_VERSION

    assert API_VERSION == components.API_VERSION


def test_serve_of_a_missing_component_does_not_create_the_default_vault(tmp_path: Path) -> None:
    env = {"HOME": str(tmp_path), "USERPROFILE": str(tmp_path)}
    base = {k: v for k, v in os.environ.items() if k != "EPISTEME_VAULT"}
    proc = subprocess.run(
        [sys.executable, "-m", "episteme", "serve", "nope"],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=60,
        env={**base, **env},
    )
    assert proc.returncode == 2
    assert "is not installed" in proc.stderr
    assert not (tmp_path / ".episteme").exists()


def test_serve_with_a_missing_vault_does_not_import_the_server(tmp_path: Path) -> None:
    base = {k: v for k, v in os.environ.items() if k != "EPISTEME_VAULT"}
    args = ["serve", "memory", "--vault", str(tmp_path / "nope")]
    proc = subprocess.run(
        [sys.executable, "-X", "importtime", "-m", "episteme", *args],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=60,
        env=base,
    )
    assert proc.returncode == 2
    assert "episteme.servers.memory" not in proc.stderr


def test_serve_of_a_missing_component_suggests_add_without_rich() -> None:
    code = (
        "import sys\n"
        "from episteme.__main__ import main\n"
        "try:\n"
        "    main(['serve', 'nope'])\n"
        "except SystemExit as exc:\n"
        "    print(exc.code, 'rich' in sys.modules)\n"
    )
    proc = _run(code=code)
    assert proc.stdout.split() == ["2", "False"]
    assert 'component "nope" is not installed. Run: episteme add nope' in proc.stderr


def test_cli_app_of_a_component_is_mounted(fake_component: Path) -> None:
    runner = CliRunner()
    helped = runner.invoke(app, ["--help"])
    assert "fake" in helped.output and "solo" in helped.output
    result = runner.invoke(app, ["fake", "hello"])
    assert (result.exit_code, result.output) == (0, "hello from fake\n")
    assert "bye" in runner.invoke(app, ["fake", "--help"]).output


def test_a_single_command_app_keeps_its_subcommand(fake_component: Path) -> None:
    result = CliRunner().invoke(app, ["solo", "only"])
    assert (result.exit_code, result.output) == (0, "only from solo\n")


def test_unknown_command_is_still_an_error(fake_component: Path) -> None:
    assert CliRunner().invoke(app, ["nope"]).exit_code == 2


def test_hook_resolves_without_heavy_imports(fake_component: Path) -> None:
    code = (
        "import sys\n"
        "from episteme.core import components\n"
        "handle = components.find(components.HOOKS, 'fake').load()\n"
        "assert handle({}) == {'fake': True}\n"
        f"loaded = [m for m in {HEAVY!r} if m in sys.modules]\n"
        "assert not loaded, loaded\n"
    )
    proc = _run(code=code)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize(("component", "expected"), [("fake", 0), ("nope", 1)])
@pytest.mark.parametrize("spelling", ["split", "equals"])
def test_status_quiet_reports_through_the_exit_code(
    fake_component: Path, component: str, expected: int, spelling: str
) -> None:
    flag = ["--component", component] if spelling == "split" else [f"--component={component}"]
    argv = ["status", *flag, "--quiet"]
    code = (
        "import sys\n"
        "from episteme.__main__ import main\n"
        "try:\n"
        f"    main({argv!r})\n"
        "except SystemExit as exc:\n"
        f"    loaded = [m for m in {HEAVY!r} if m in sys.modules]\n"
        "    sys.exit(exc.code if not loaded else 99)\n"
    )
    proc = _run(code=code)
    assert proc.returncode == expected
    assert proc.stdout == "" and proc.stderr == ""


def test_status_component_through_typer_behaves_the_same(fake_component: Path) -> None:
    runner = CliRunner()
    assert runner.invoke(app, ["status", "--component", "fake", "--quiet"]).exit_code == 0
    result = runner.invoke(app, ["status", "--component", "nope", "--quiet"])
    assert (result.exit_code, result.output) == (1, "")
