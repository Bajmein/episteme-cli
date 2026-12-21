"""End to end (M4.4): ``uv tool install`` of the CLI, then init, add, hook, update and remove.

Real uv, git and processes, in a throwaway ``UV_TOOL_DIR``, ``HOME`` and ``CLAUDE_CONFIG_DIR``;
nothing of the machine is touched. The CLI is installed from a ``file://`` clone of this working
tree and the module is a stand-in package named ``episteme-mod-memory`` (the real repos are
private until M5.1, so the CI could not reach them); both are tagged in the clones only.

It needs ``uv`` (and its network or cache for the dependencies), so it is skipped without it.
The Claude Code part needs ``claude``: it uses a marketplace named ``episteme`` made in the
scratch config before ``add``, and is skipped where ``claude`` is missing (the CI).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from test_install import git

ROOT = Path(__file__).resolve().parents[1]
_CLI_VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]
MAJOR, MINOR = map(int, _CLI_VERSION.split(".")[:2])  # the stand-in follows the CLI's minor
pytestmark = [
    pytest.mark.skipif(shutil.which("uv") is None, reason="uv is not installed"),
    # on Windows `add` and `update` never reinstall the CLI: they print the command
    pytest.mark.skipif(sys.platform == "win32", reason="no self-reinstall on Windows"),
]

HOOK = '''\
from importlib.metadata import version


def handle(payload):
    return {"context": f"welcome from the stand-in memory {version('episteme-mod-memory')}"}
'''
PYPROJECT = """\
[project]
name = "episteme-mod-memory"
version = "{version}"
requires-python = ">=3.14"
dependencies = ["episteme-cli>={major}.{minor},<{major}.{next_minor}"]

[project.entry-points."episteme.hooks"]
memory = "episteme_memory.hook:handle"

# as the real modules: a development source of the CLI, which `add` must not follow
[tool.uv.sources]
episteme-cli = {{ git = "https://github.com/Bajmein/episteme-cli", branch = "main" }}

[build-system]
requires = ["uv_build>=0.13.8,<0.15"]
build-backend = "uv_build"

[tool.uv.build-backend]
module-name = "episteme_memory"
"""
PLUGIN = {"name": "episteme-memory", "version": "0.0.1", "description": "stand-in"}


def run(*args: str, cwd: Path, env: dict[str, str], stdin: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(
        list(args), cwd=cwd, env=env, input=stdin, capture_output=True, text=True,
        encoding="utf-8", timeout=600, check=False,
    )  # fmt: skip


def checked(*args: str, cwd: Path, env: dict[str, str], stdin: str = "") -> str:
    done = run(*args, cwd=cwd, env=env, stdin=stdin)
    assert done.returncode == 0, f"{args}\n{done.stdout}\n{done.stderr}"
    return done.stdout


def copy_tree(dest: Path) -> str:
    """A git repo of this working tree (tracked and new files) tagged with the CLI's version."""
    listed = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "-z"],
        cwd=ROOT, capture_output=True, check=True,
    ).stdout.decode().split("\0")  # fmt: skip
    for name in filter(None, listed):
        if (ROOT / name).is_file():
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, dest / name)
    version = tomllib.loads((dest / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    git("init", "-q", "-b", "main", cwd=dest)
    git("add", "-A", cwd=dest)
    git("commit", "-qm", "snapshot", cwd=dest)
    git("tag", f"v{version}", cwd=dest)
    return f"v{version}"


def next_version(repo: Path) -> tuple[str, str]:
    """``(highest, next)`` patch of the stand-in's tags: its tests share one repo."""
    done = subprocess.run(["git", "tag"], cwd=repo, capture_output=True, text=True, check=True)
    count = len(done.stdout.split())
    return f"{MAJOR}.{MINOR}.{count - 1}", f"{MAJOR}.{MINOR}.{count}"


def release(repo: Path, version: str) -> None:
    """Commit and tag ``v<version>`` of the stand-in module."""
    pyproject = PYPROJECT.format(version=version, major=MAJOR, minor=MINOR, next_minor=MINOR + 1)
    (repo / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    (repo / "plugin" / ".claude-plugin").mkdir(parents=True, exist_ok=True)
    (repo / "plugin" / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({**PLUGIN, "version": version}), encoding="utf-8"
    )
    git("add", "-A", cwd=repo)
    git("commit", "-qm", f"release {version}", cwd=repo)
    git("tag", f"v{version}", cwd=repo)


def module_repo(path: Path) -> None:
    package = path / "src" / "episteme_memory"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "hook.py").write_text(HOOK, encoding="utf-8")
    git("init", "-q", "-b", "main", cwd=path)
    release(path, f"{MAJOR}.{MINOR}.0")


def marketplace(path: Path, plugin: Path) -> Path:
    """A local marketplace named ``episteme`` with a copy of the stand-in's ``plugin/`` (Claude
    Code wants the source inside the marketplace)."""
    shutil.copytree(plugin, path / "plugins" / "episteme-memory")
    (path / ".claude-plugin").mkdir(parents=True)
    entry = {"name": "episteme-memory", "description": "stand-in",
             "source": "./plugins/episteme-memory"}  # fmt: skip
    (path / ".claude-plugin" / "marketplace.json").write_text(
        json.dumps({"name": "episteme", "owner": {"name": "t"}, "plugins": [entry]}),
        encoding="utf-8",
    )
    return path


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> dict:
    base = tmp_path_factory.mktemp("e2e")
    cache = subprocess.run(["uv", "cache", "dir"], capture_output=True, text=True, check=True)
    env = {
        **os.environ,
        "HOME": str(base / "home"), "USERPROFILE": str(base / "home"),
        "UV_TOOL_DIR": str(base / "tools"), "UV_TOOL_BIN_DIR": str(base / "bin"),
        "UV_CACHE_DIR": cache.stdout.strip(),
        "CLAUDE_CONFIG_DIR": str(base / "claude"),
        "PATH": os.pathsep.join([str(base / "bin"), os.environ["PATH"]]),
    }  # fmt: skip
    env.pop("EPISTEME_VAULT", None)
    (base / "home").mkdir()
    cli, module = base / "cli-clone", base / "module-clone"
    cli.mkdir()
    tag = copy_tree(cli)
    module_repo(module)
    checked("uv", "tool", "install", f"git+{cli.as_uri()}@{tag}", cwd=base, env=env)
    return {"base": base, "env": env, "cli": cli, "module": module}


def project(world: dict, name: str) -> Path:
    path = world["base"] / name
    (path / ".git").mkdir(parents=True)
    return path


def files(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git" not in p.relative_to(root).parts
    }


def welcome(world: dict, root: Path, client: str) -> str:
    stdin = {
        "claude": {"cwd": str(root), "hook_event_name": "SessionStart", "source": "startup"},
        "agy": {"workspacePaths": [str(root)], "hookEventName": "SessionStart"},
    }[client]
    out = checked("episteme", "hook", "--client", client, "SessionStart", cwd=root,
                  env=world["env"], stdin=json.dumps(stdin))  # fmt: skip
    return out


def receipt(world: dict) -> str:
    return (world["base"] / "tools" / "episteme-cli" / "uv-receipt.toml").read_text("utf-8")


def lifecycle(world: dict, client: str, name: str) -> None:
    """init, add, welcome, a new module tag, update, remove --uninstall: no residue."""
    env, root, module = world["env"], project(world, name), world["module"]
    old, new = next_version(module)
    checked("episteme", "init", cwd=root, env=env)
    before = files(root)
    checked("episteme", "add", "memory", "--client", client, "--source", module.as_uri(),
            cwd=root, env=env)  # fmt: skip
    assert "memory" in (root / ".episteme" / "config.toml").read_text("utf-8")
    assert f"welcome from the stand-in memory {old}" in welcome(world, root, client)
    assert "episteme-mod-memory" in receipt(world)

    release(module, new)
    out = checked("episteme", "update", cwd=root, env=env)
    assert f"memory: v{old} -> v{new}" in out and "warning: memory comes from" in out
    assert f"welcome from the stand-in memory {new}" in welcome(world, root, client)
    assert f"v{new}" in receipt(world)

    checked("episteme", "remove", "memory", "--uninstall", cwd=root, env=env)
    assert "episteme-mod-memory" not in receipt(world)
    after = files(root)
    config = ".episteme/config.toml"
    assert {k for k in after if k != config} == {k for k in before if k != config}
    assert "memory" not in after[config].decode().replace("components = []", "")
    assert run("episteme", "hook", "--client", client, "SessionStart", cwd=root, env=env,
               stdin="{}").stdout.strip() in ("{}", "")  # fmt: skip


def test_uv_install_init_add_hook_update_remove_with_agy(world: dict) -> None:
    lifecycle(world, "agy", "agy-project")


@pytest.mark.skipif(shutil.which("claude") is None, reason="claude is not installed")
def test_the_same_with_claude_code_and_a_local_marketplace(world: dict) -> None:
    env = world["env"]
    market = marketplace(world["base"] / "market", world["module"] / "plugin")
    checked("claude", "plugin", "marketplace", "add", str(market), cwd=world["base"], env=env)
    lifecycle(world, "claude", "claude-project")
