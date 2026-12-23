"""The ``episteme`` command line: Typer app, version fast-path and ``serve``."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from importlib import metadata
from pathlib import Path

import pytest

HEAVY = ("typer", "rich", "mcp")
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _run(*args: str, code: str | None = None) -> subprocess.CompletedProcess[str]:
    base = {k: v for k, v in os.environ.items() if k != "EPISTEME_VAULT"}
    cmd = [sys.executable, "-c", code] if code else [sys.executable, "-m", "episteme", *args]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        stdin=subprocess.DEVNULL,
        timeout=60,
        env=base,
    )
    # Rich emits ANSI (and splits "--vault" across styles) when CI forces colour.
    proc.stdout = ANSI.sub("", proc.stdout)
    return proc


def test_help_lists_serve() -> None:
    proc = _run("--help")
    assert proc.returncode == 0
    assert "serve" in proc.stdout


def test_serve_help_shows_its_options() -> None:
    proc = _run("serve", "--help")
    assert proc.returncode == 0
    assert "--vault" in proc.stdout
    assert "--project" in proc.stdout


@pytest.mark.parametrize("flag", ["--version", "-V"])
def test_version_prints_the_installed_version(flag: str) -> None:
    proc = _run(flag)
    assert proc.returncode == 0
    assert proc.stdout.strip() == f"episteme {metadata.version('episteme-cli')}"


@pytest.mark.parametrize("flag", ["--version", "-V"])
def test_version_does_not_import_typer_rich_or_mcp(flag: str) -> None:
    code = (
        "import sys\n"
        "from episteme.__main__ import main\n"
        f"main([{flag!r}])\n"
        f"loaded = [m for m in {HEAVY!r} if m in sys.modules]\n"
        "assert not loaded, loaded\n"
    )
    proc = _run(code=code)
    assert proc.returncode == 0, proc.stderr


def test_serve_relative_vault_fails(fake_component: Path) -> None:
    proc = _run("serve", "fake", "--vault", "relative" + os.sep + "vault")
    assert proc.returncode == 2
    assert "not absolute" in proc.stderr


@pytest.mark.anyio
async def test_serve_starts_with_valid_vault(fake_component: Path, vault: Path) -> None:
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "episteme", "serve", "fake", "--vault", str(vault)],
        env={"PYTHONPATH": os.environ["PYTHONPATH"]},
    )
    with open(os.devnull, "w") as errlog:
        async with (
            stdio_client(params, errlog=errlog) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            info = await session.list_tools()
    assert info.tools


def test_no_arguments_shows_the_help() -> None:
    proc = _run()
    assert proc.returncode == 2
    assert "Usage: episteme" in proc.stdout + proc.stderr


@pytest.mark.parametrize("args", [("--vault", "/x"), ("--vault=/x",), ("--project", "p")])
def test_the_pre_cli_start_is_gone(args: tuple[str, ...]) -> None:
    proc = _run(*args)
    assert proc.returncode == 2
    assert "No such option" in ANSI.sub("", proc.stderr)
