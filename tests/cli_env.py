"""A sandbox for the CLI tests: HOME, the vault variable and the cwd all live in tmp_path."""

from __future__ import annotations

import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
from typer.testing import CliRunner

from episteme.cli import app

PERMISSIONS = pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0, reason="POSIX permissions, not as root"
)
ANSI = re.compile(r"\x1b\[[0-9;]*m")


@dataclass
class Env:
    home: Path
    project: Path
    runner: CliRunner

    @property
    def vault(self) -> Path:
        return self.home / ".episteme"

    def run(self, *args: str, input: str | None = None) -> tuple[int, str]:
        result = self.runner.invoke(app, list(args), input=input)
        return result.exit_code, ANSI.sub("", result.output)


def make_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    home, project = tmp_path / "home", tmp_path / "project"
    home.mkdir()
    project.mkdir()
    (project / ".git").mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("EPISTEME_VAULT", raising=False)
    monkeypatch.chdir(project)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    return Env(home, project, CliRunner())
