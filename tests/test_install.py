"""``episteme.install``: the uv receipt, the tag, the commands and the guards (M4.2)."""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, ClassVar

import pytest

from episteme.hooks import update
from episteme.install import manager, tags
from episteme.install.receipt import Receipt, ReceiptError, parse, read

CLI = "git+file:///src/cli@71b5300"
RECEIPT = """\
[tool]
requirements = [
    { name = "episteme-cli", git = "file:///src/cli?rev=71b5300" },
    { name = "episteme-mod-memory", git = "file:///src/mem?rev=v0.42.0" },
    { name = "rich" },
]
python = "3.14"
entrypoints = [
    { name = "episteme", install-path = "/home/x/.local/bin/episteme", from = "episteme-cli" },
]

[tool.options]
prerelease = "allow"
"""


def test_the_receipt_keeps_the_cli_source_python_options_and_every_with() -> None:
    receipt = parse(RECEIPT)
    assert receipt.cli == CLI
    assert receipt.withs == {"episteme-mod-memory": "git+file:///src/mem@v0.42.0", "rich": "rich"}
    assert (receipt.python, receipt.prerelease) == ("3.14", "allow")


def test_a_pypi_cli_and_a_specifier_are_kept() -> None:
    text = (
        '[tool]\nrequirements = [{ name = "episteme-cli", specifier = ">=0.42" }, '
        '{ name = "x" }]\n'
    )
    assert parse(text) == Receipt("episteme-cli>=0.42", {"x": "x"})


def test_a_git_source_without_a_ref_and_over_ssh() -> None:
    text = '[tool]\nrequirements = [{ name = "episteme-cli", git = "ssh://git@github.com/o/r" }]\n'
    receipt = parse(text)
    assert receipt.cli == "git+ssh://git@github.com/o/r" and receipt.via_ssh


@pytest.mark.parametrize(
    "text",
    [
        '[tool]\nrequirements = [{ name = "episteme-cli", editable = "/x" }]\n',  # unknown key
        '[tool]\nrequirements = [{ name = "episteme-cli" }]\n[tool.options]\nresolution = "x"\n',
        '[tool]\nrequirements = [{ name = "episteme-cli" }]\nextra = 1\n',
        '[tool]\nrequirements = [{ name = "episteme-cli" }]\n[extra]\na = 1\n',
        '[tool]\nrequirements = [{ name = "x" }]\n',  # not the CLI
        '[tool]\nrequirements = [{ name = "episteme-cli", git = "https://h/r?rev=a&tag=b" }]\n',
        '[tool]\nrequirements = [{ name = "episteme-cli", git = "https://h/r?subdirectory=x" }]\n',
        '[tool]\nrequirements = [{ name = "episteme-cli", git = "https://h/r#subdirectory=x" }]\n',
        "not toml [",
    ],
)
def test_anything_unknown_fails_closed(text: str) -> None:
    with pytest.raises(ReceiptError):
        parse(text)


def test_a_missing_receipt_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ReceiptError):
        read(tmp_path)


def test_a_branch_ref_is_kept() -> None:
    text = '[tool]\nrequirements = [{ name = "episteme-cli", git = "https://h/r?branch=main" }]\n'
    assert parse(text).cli == "git+https://h/r@main"


# tags ------------------------------------------------------------------------------------


def test_the_highest_final_patch_of_the_minor_wins() -> None:
    found = ["v0.43.0", "v0.42.10", "v0.42.9", "v0.42.11-rc1", "v0.42", "0.42.50", "v1.42.99"]
    assert tags.highest(found, (0, 42)) == "v0.42.10"
    assert tags.highest(found, (0, 44)) is None


def test_repo_urls() -> None:
    assert tags.repo_url("memory") == "https://github.com/Bajmein/episteme-memory"
    assert tags.repo_url("docs", ssh=True) == "ssh://git@github.com/Bajmein/episteme-docs"
    assert tags.module_dist("messages") == "episteme-mod-messages"


def git(*args: str, cwd: Path) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd, check=True, capture_output=True,
    )  # fmt: skip


def make_repo(path: Path, dist: str, module: str, versions: tuple[str, ...]) -> str:
    """A git repo with a tiny package (``dist``, import ``module``) tagged ``v<versions>``;
    its ``file://`` URL. The CLI stand-in has an ``episteme`` script."""
    (path / "src" / module).mkdir(parents=True)
    (path / "src" / module / "__init__.py").write_text("def main():\n    pass\n", encoding="utf-8")
    script = f'[project.scripts]\nepisteme = "{module}:main"\n' if dist == "episteme-cli" else ""
    (path / "pyproject.toml").write_text(
        f'[project]\nname = "{dist}"\nversion = "0.0.0"\nrequires-python = ">=3.14"\n'
        '[build-system]\nrequires = ["uv_build>=0.13.8,<0.15"]\nbuild-backend = "uv_build"\n'
        f'{script}[tool.uv.build-backend]\nmodule-name = "{module}"\n',
        encoding="utf-8",
    )
    git("init", "-q", "-b", "main", cwd=path)
    git("add", "-A", cwd=path)
    git("commit", "-qm", "init", cwd=path)
    for version in versions:
        git("tag", f"v{version}", cwd=path)
    return path.as_uri()


def test_module_tag_asks_git_and_takes_the_highest_patch(tmp_path: Path) -> None:
    url = make_repo(tmp_path, "m", "m", ("0.42.0", "0.42.3", "0.43.0"))
    assert tags.module_tag(url, (0, 42), protected=False) == (url, "v0.42.3")


def test_module_tag_fails_when_the_minor_has_no_tag_or_git_fails(tmp_path: Path) -> None:
    url = make_repo(tmp_path, "m", "m", ("0.43.0",))
    with pytest.raises(tags.TagError, match=r"no v0\.42\.\*"):
        tags.module_tag(url, (0, 42), protected=False)
    with pytest.raises(tags.TagError, match="could not list"):
        tags.module_tag((tmp_path / "nope").as_uri(), (0, 42), protected=False)


class FakeGit:
    """Stands in for the ``Popen`` of ``update``: records the timeout and the ssh options."""

    waits: ClassVar[list[tuple[float, int]]] = []

    def __init__(self, command: list[str], **options: Any) -> None:
        self.command, self.env = command, options["env"]
        self.returncode = 0

    def communicate(self, timeout: float | None = None) -> tuple[str, str]:
        ssh = self.env["GIT_SSH_COMMAND"].split()
        connect = next(word for word in ssh if word.startswith("ConnectTimeout="))
        self.waits.append((timeout or 0, int(connect.partition("=")[2])))
        return "0\trefs/tags/v0.42.0\n", ""


def test_an_install_waits_longer_for_the_tags_than_the_notice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A slow SSH handshake must not look like a repo out of reach."""
    FakeGit.waits = []
    monkeypatch.setattr(update.subprocess, "Popen", FakeGit)
    monkeypatch.delenv("EPISTEME_UPDATE_REPO", raising=False)
    url = "ssh://git@github.com/o/r"
    assert tags.module_tag(url, (0, 42)) == (url, "v0.42.0")
    assert update.remote_tag() == "v0.42.0"
    (long_wait, _), (short_wait, _) = FakeGit.waits
    assert (long_wait, short_wait) == (tags.TIMEOUT, update.UPDATE_TIMEOUT)
    assert long_wait > short_wait


def test_ssh_gives_up_connecting_before_the_subprocess_times_out() -> None:
    """Equal timeouts could kill git first and report a lack of access instead of a timeout."""
    for timeout in (1, 5, tags.TIMEOUT):
        assert 1 <= update.connect_timeout(timeout) <= timeout
    assert update.connect_timeout(5) < 5 and update.connect_timeout(tags.TIMEOUT) < tags.TIMEOUT
    assert "ConnectTimeout=3" in update.git_env(5)["GIT_SSH_COMMAND"]


def test_the_default_url_is_not_reachable_over_file(tmp_path: Path) -> None:
    """A protected call (the default) refuses the file protocol: file:// is only for --source."""
    url = make_repo(tmp_path, "m", "m", ("0.42.0",))
    with pytest.raises(tags.TagError):
        tags.module_tag(url, (0, 42), protected=True)


def test_a_private_repo_of_ours_is_asked_over_ssh_when_https_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked = []

    def read_tags(repo: str, protected: bool = True, *, timeout: int = 5) -> list[str]:
        asked.append((repo, protected))
        if not repo.startswith("ssh://"):
            raise tags.GitError("no username")
        return ["v0.42.0"]

    monkeypatch.setattr(tags, "read_tags", read_tags)
    https, ssh = tags.repo_url("docs"), tags.repo_url("docs", ssh=True)
    assert tags.module_tag(https, (0, 42)) == (ssh, "v0.42.0")
    assert asked == [(https, True), (ssh, True)]


@pytest.mark.parametrize(
    "url",
    ["https://github.com/evil/r", "https://evil.example/Bajmein/r", "https://github.com/BajmeinX/r"],
)
def test_another_url_has_no_ssh_fallback(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    asked = failing_reads(monkeypatch, 2)
    with pytest.raises(tags.TagError, match="could not list"):
        tags.published(url)
    assert asked == [url, url]


def failing_reads(monkeypatch: pytest.MonkeyPatch, failures: int) -> list[str]:
    """The first ``failures`` reads of the tags fail ("failure 1", ...); returns the URLs asked."""
    asked: list[str] = []

    def read_tags(repo: str, *_args: object, **_options: object) -> list[str]:
        asked.append(repo)
        if len(asked) <= failures:
            raise tags.GitError(f"failure {len(asked)}")
        return ["v0.42.0"]

    monkeypatch.setattr(tags, "read_tags", read_tags)
    return asked


def test_a_dropped_connection_is_asked_once_more(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = failing_reads(monkeypatch, 1)
    url = tags.repo_url("memory", ssh=True)
    assert tags.published(url) == (url, ["v0.42.0"]) and asked == [url, url]


def test_the_error_has_what_git_said_of_each_url(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = failing_reads(monkeypatch, 4)
    https, ssh = tags.repo_url("memory"), tags.repo_url("memory", ssh=True)
    with pytest.raises(tags.TagError) as error:
        tags.published(https)
    assert asked == [https, ssh, https, ssh]
    assert str(error.value).endswith(f"git said:\n  {https}: failure 3\n  {ssh}: failure 4")


@pytest.mark.parametrize(
    ("slow", "hint"), [("https", "SSH key"), ("ssh", "connection"), ("", "SSH key")]
)
def test_the_error_tells_a_timeout_from_a_lack_of_access(
    monkeypatch: pytest.MonkeyPatch, slow: str, hint: str
) -> None:
    def read_tags(repo: str, *_args: object, **_options: object) -> list[str]:
        if slow and repo.startswith(slow):
            raise update.GitTimeoutError("no answer in 60 s")
        raise tags.GitError("denied")

    monkeypatch.setattr(tags, "read_tags", read_tags)
    with pytest.raises(tags.TagError) as error:
        tags.published(tags.repo_url("memory"))
    head = str(error.value).partition("git said:")[0]
    assert [word for word in ("connection", "SSH key") if word in head] == [hint]


def test_every_repo_is_asked_at_once_and_answers_in_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    together = threading.Barrier(3, timeout=10)  # broken unless the three reads overlap

    def read_tags(repo: str, *_args: object, **_options: object) -> list[str]:
        together.wait()
        return [repo[-1]]

    monkeypatch.setattr(tags, "read_tags", read_tags)
    urls = [f"https://h/{name}" for name in "abc"]
    assert tags.published_all(urls) == [(url, [url[-1]]) for url in urls]
    assert tags.published_all([]) == []


def test_every_repo_that_fails_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    def read_tags(repo: str, *_args: object, **_options: object) -> list[str]:
        if repo.endswith("ok"):
            return []
        raise tags.GitError("denied")

    monkeypatch.setattr(tags, "read_tags", read_tags)
    with pytest.raises(tags.TagError) as error:
        tags.published_all(["https://h/one", "https://h/ok", "https://h/two"])
    said = str(error.value)
    assert "https://h/one" in said and "https://h/two" in said and "https://h/ok" not in said


def test_a_failed_read_says_why(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    with pytest.raises(update.GitError, match="nope"):
        update.read_tags((tmp_path / "nope").as_uri(), protected=False)

    class Hung(FakeGit):
        def communicate(self, timeout: float | None = None) -> tuple[str, str]:
            if timeout is not None:
                raise subprocess.TimeoutExpired(self.command, timeout)
            return "", ""

        def kill(self) -> None:
            pass

    monkeypatch.setattr(update.subprocess, "Popen", Hung)
    with pytest.raises(update.GitTimeoutError, match="no answer in 60 s"):
        update.read_tags("ssh://git@github.com/o/r", timeout=60)
    assert update.ls_tags("ssh://git@github.com/o/r") is None


def test_https_that_answers_is_not_asked_again(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = []
    monkeypatch.setattr(
        tags, "read_tags", lambda repo, *_args, **_options: asked.append(repo) or []
    )
    url = tags.repo_url("cli")
    assert tags.published(url) == (url, []) and asked == [url]


# commands --------------------------------------------------------------------------------


def uv_env(tmp_path: Path, receipt: Receipt | None = None) -> manager.Environment:
    return manager.Environment(tmp_path, "uv", receipt or parse(RECEIPT))


def test_the_uv_command_repeats_everything_and_adds_one_with(tmp_path: Path) -> None:
    command = manager.add_command(uv_env(tmp_path), "episteme-mod-docs", "git+file:///d@v0.42.1")
    assert command == [
        "uv", "tool", "install", CLI, "--no-sources", "--python", "3.14", "--prerelease", "allow",
        "--with", "git+file:///src/mem@v0.42.0", "--with", "rich",
        "--with", "git+file:///d@v0.42.1",
    ]  # fmt: skip


def test_the_receipt_of_a_no_sources_install_is_readable() -> None:
    """uv writes ``--no-sources`` in the receipt: the next ``add`` or ``update`` reads it."""
    text = '[tool]\nrequirements = [{ name = "episteme-cli" }]\n[tool.options]\nno-sources = true\n'
    assert parse(text).cli == "episteme-cli"


def test_the_link_mode_of_the_install_is_repeated(tmp_path: Path) -> None:
    """uv writes ``UV_LINK_MODE`` or ``--link-mode`` in the receipt."""
    text = (
        '[tool]\nrequirements = [{ name = "episteme-cli" }]\n'
        '[tool.options]\nlink-mode = "copy"\n'
    )
    command = manager.add_command(uv_env(tmp_path, parse(text)), "d", "d")
    assert command is not None and command[command.index("--link-mode") + 1] == "copy"


def test_a_second_add_of_the_same_module_replaces_its_with(tmp_path: Path) -> None:
    command = manager.add_command(uv_env(tmp_path), "episteme-mod-memory", "git+file:///m@v0.42.2")
    assert command is not None
    assert command.count("--with") == 2
    assert "git+file:///m@v0.42.2" in command and "git+file:///src/mem@v0.42.0" not in command


def test_drop_command_reinstalls_without_that_with(tmp_path: Path) -> None:
    command = manager.drop_command(uv_env(tmp_path), "episteme-mod-memory")
    assert command is not None and "git+file:///src/mem@v0.42.0" not in command
    assert command[-2:] == ["--with", "rich"]


def test_pipx_injects_and_uninjects(tmp_path: Path) -> None:
    (tmp_path / "pipx_metadata.json").write_text(
        '{"main_package": {"package": "episteme-cli"}}', encoding="utf-8"
    )
    env = manager.environment(tmp_path)
    assert env.kind == "pipx"
    assert manager.add_command(env, "episteme-mod-docs", "git+https://h/d@v0.42.1") == [
        "pipx", "inject", "--force", "episteme-cli", "git+https://h/d@v0.42.1",
    ]  # fmt: skip
    assert manager.drop_command(env, "episteme-mod-docs") == [
        "pipx", "uninject", "episteme-cli", "episteme-mod-docs",
    ]  # fmt: skip


def test_the_environment_is_told_apart_by_its_files(tmp_path: Path) -> None:
    assert manager.environment(tmp_path).kind == "other"
    (tmp_path / "uv-receipt.toml").write_text(RECEIPT, encoding="utf-8")
    assert manager.environment(tmp_path).receipt == parse(RECEIPT)


def test_an_unknown_receipt_key_gives_no_command_and_runs_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "uv-receipt.toml").write_text(RECEIPT + "[future]\nx = 1\n", encoding="utf-8")
    env = manager.environment(tmp_path)
    assert env.kind == "uv" and env.receipt is None and env.problem
    monkeypatch.setattr(manager, "execute", lambda command: pytest.fail("ran"))
    command = manager.add_command(env, "episteme-mod-docs", "git+https://h/d@v0.42.1")
    assert command is None
    shown = manager.fallback(env, "add", "episteme-mod-docs", "git+https://h/d@v0.42.1")
    out = manager.run_all(env, [], shown)
    assert out is not None
    assert "nothing was run" in out and "uv tool install" in out
    assert "git+https://h/d@v0.42.1" in out


def test_other_environments_only_print_a_pip_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = manager.environment(tmp_path)
    monkeypatch.setattr(manager, "execute", lambda command: pytest.fail("ran"))
    shown = manager.fallback(env, "add", "d", "git+https://h/d@v1")
    assert manager.add_command(env, "d", "x") is None
    assert "-m pip install git+https://h/d@v1" in (manager.run_all(env, [], shown) or "")
    assert "pip uninstall d" in manager.fallback(env, "remove", "d", "")


def test_on_windows_the_command_is_only_printed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(manager, "execute", lambda command: pytest.fail("ran"))
    env = uv_env(tmp_path)
    command = manager.add_command(env, "episteme-mod-docs", "git+https://h/d@v0.42.1")
    assert command is not None
    out = manager.run_all(env, [command], "")
    assert out is not None
    assert "does not reinstall itself on Windows" in out and "uv tool install" in out


# guards ----------------------------------------------------------------------------------


def fake_ps(monkeypatch: pytest.MonkeyPatch, rows: list[tuple[int, str]] | None) -> None:
    monkeypatch.setattr(manager, "processes", lambda: rows)


def test_busy_does_not_block_on_itself_or_its_parent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = f"{tmp_path}{os.sep}bin{os.sep}python {tmp_path}{os.sep}bin{os.sep}episteme add memory"
    fake_ps(monkeypatch, [(os.getpid(), run), (os.getppid(), run), (1, "/usr/bin/other")])
    assert manager.servers_running(tmp_path) == []


def test_busy_sees_another_server_of_the_same_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve = f"{tmp_path}{os.sep}bin{os.sep}python -m episteme serve memory"
    fake_ps(monkeypatch, [(os.getpid() + 7, serve), (os.getpid() + 8, "/other/prefix/bin/python")])
    assert manager.servers_running(tmp_path) == [os.getpid() + 7]
    assert manager.servers_running(Path(f"{tmp_path}2")) == []  # a sibling folder is not it


def test_a_running_server_stops_the_reinstall(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(manager, "is_windows", lambda: False)  # the POSIX path
    fake_ps(monkeypatch, [(4242, f"{tmp_path}{os.sep}bin{os.sep}python -m episteme serve docs")])
    monkeypatch.setattr(manager, "execute", lambda command: pytest.fail("ran"))
    with pytest.raises(manager.InstallError, match="4242"):
        manager.run_all(uv_env(tmp_path), [["uv"]], "")


def test_not_being_able_to_check_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(manager, "is_windows", lambda: False)  # the POSIX path
    fake_ps(monkeypatch, None)
    with pytest.raises(manager.InstallError, match="unknown"):
        manager.run_all(uv_env(tmp_path), [["uv"]], "")


@pytest.mark.skipif(sys.platform == "win32", reason="needs ps")
def test_the_real_process_list_includes_this_process() -> None:
    rows = manager.processes()
    assert rows is not None and os.getpid() in {pid for pid, _ in rows}


def test_free_environments_run_the_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(manager, "is_windows", lambda: False)  # the POSIX path
    fake_ps(monkeypatch, [])
    ran: list[list[str]] = []
    monkeypatch.setattr(manager, "execute", ran.append)
    assert manager.run_all(uv_env(tmp_path), [["uv", "tool"]], "") is None
    assert ran == [["uv", "tool"]]


def test_execute_reports_a_missing_binary_and_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(manager.InstallError, match="not in the PATH"):
        manager.execute(["uv", "tool"])
    monkeypatch.setattr(shutil, "which", lambda name: sys.executable)
    with pytest.raises(manager.InstallError, match="failed"):
        manager.execute(["python", "-c", "raise SystemExit(3)"])


def test_execute_never_waits_for_an_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    given: dict[str, object] = {}
    monkeypatch.setattr(shutil, "which", lambda name: "/bin/uv")

    def run(command: list[str], **options: object) -> subprocess.CompletedProcess[str]:
        given.update(options)
        return subprocess.CompletedProcess(command, 0, "")

    monkeypatch.setattr(subprocess, "run", run)
    manager.execute(["uv"])
    assert given["stdin"] == subprocess.DEVNULL  # its output is captured: nobody sees a question


def test_execute_shows_the_output_only_when_it_fails(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: sys.executable)
    code = "import sys; print('on stdout'); print('on stderr', file=sys.stderr); sys.exit({})"
    manager.execute(["python", "-c", code.format(0)])
    assert capfd.readouterr() == ("", "")
    with pytest.raises(manager.InstallError, match=r"(?s)(?=.*on stdout)(?=.*on stderr)"):
        manager.execute(["python", "-c", code.format(3)])


# the spike, with real uv and local repos -------------------------------------------------


@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv")
def test_a_real_uv_reinstall_keeps_the_cli_python_options_and_every_with(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The M4.2 spike: install a stand-in CLI with one module, add another, drop the first."""
    cli = make_repo(tmp_path / "cli", "episteme-cli", "cli_stub", ("0.42.0",))
    docs = make_repo(tmp_path / "docs", "episteme-mod-docs", "episteme_docs", ("0.42.0", "0.42.3"))
    mem = make_repo(tmp_path / "mem", "episteme-mod-memory", "episteme_memory", ("0.42.0",))
    monkeypatch.setenv("UV_TOOL_DIR", str(tmp_path / "tools"))
    monkeypatch.setenv("UV_TOOL_BIN_DIR", str(tmp_path / "bin"))
    first = ["uv", "tool", "install", f"git+{cli}@v0.42.0", "--python", "3.14"]
    first += ["--prerelease", "allow", "--with", f"git+{docs}@v0.42.0"]
    done = subprocess.run(first, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        pytest.skip(f"uv could not build the stand-in packages (offline?): {done.stderr[-300:]}")
    env = manager.environment(tmp_path / "tools" / "episteme-cli")
    assert env.receipt is not None and env.receipt.python == "3.14"
    command = manager.add_command(env, "episteme-mod-memory", f"git+{mem}@v0.42.0")
    assert command is not None
    manager.execute(command)  # a second add keeps the first --with
    after = manager.environment(tmp_path / "tools" / "episteme-cli").receipt
    assert after is not None
    assert after.cli == f"git+{cli}@v0.42.0"
    assert (after.python, after.prerelease) == ("3.14", "allow")
    assert after.withs == {
        "episteme-mod-docs": f"git+{docs}@v0.42.0",
        "episteme-mod-memory": f"git+{mem}@v0.42.0",
    }
    now = manager.environment(tmp_path / "tools" / "episteme-cli")
    drop = manager.drop_command(now, "episteme-mod-docs")
    assert drop is not None
    manager.execute(drop)
    final = manager.environment(tmp_path / "tools" / "episteme-cli").receipt
    assert final is not None and list(final.withs) == ["episteme-mod-memory"]


@pytest.mark.skipif(sys.platform == "win32", reason="the git stand-in is a shell script")
def test_an_interrupt_terminates_the_git_processes_in_flight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SIGINT reaches only this process: its ``git ls-remote`` must not run on until the timeout."""
    pid_file = tmp_path / "pid"
    script = tmp_path / "git"
    script.write_text(f"#!/bin/sh\necho $$ > {pid_file}\nexec sleep 60\n", encoding="utf-8")
    script.chmod(0o755)
    monkeypatch.setattr(update, "GIT_SAFE", (str(script),))
    monkeypatch.setattr(tags, "RETRY_PAUSE", 60)  # the thread must not ask again after the kill

    def interrupted(_answers: object, timeout: float) -> None:
        deadline = time.monotonic() + 10
        while not pid_file.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        raise KeyboardInterrupt

    monkeypatch.setattr(tags, "wait", interrupted)
    with pytest.raises(KeyboardInterrupt):
        tags.published_all(["https://example.invalid/Bajmein/x"])
    pid = int(pid_file.read_text(encoding="utf-8"))
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)
    os.kill(pid, 9)
    pytest.fail("git was left running after the interrupt")


@pytest.mark.skipif(sys.platform == "win32", reason="the git stand-in is a shell script")
def test_no_git_is_launched_after_an_interrupt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The killed git must not send the thread on to the ssh twin or to the retry."""
    log = tmp_path / "pids"
    script = tmp_path / "git"
    script.write_text(f"#!/bin/sh\necho $$ >> {log}\nexec sleep 30\n", encoding="utf-8")
    script.chmod(0o755)
    monkeypatch.setattr(update, "GIT_SAFE", (str(script),))
    monkeypatch.setattr(tags, "RETRY_PAUSE", 0)

    def interrupted(_answers: object, timeout: float) -> None:
        deadline = time.monotonic() + 10
        while not log.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        raise KeyboardInterrupt

    monkeypatch.setattr(tags, "wait", interrupted)
    try:
        with pytest.raises(KeyboardInterrupt):
            tags.published_all([tags.repo_url("cli")])  # https, then its ssh twin, twice
        time.sleep(1)  # long enough for the thread to launch any further git
        assert len(log.read_text(encoding="utf-8").split()) == 1
    finally:
        for pid in log.read_text(encoding="utf-8").split():
            with contextlib.suppress(ProcessLookupError):
                os.kill(int(pid), 9)


def test_a_batch_after_an_interrupt_works(tmp_path: Path) -> None:
    update.stop_running()
    url = make_repo(tmp_path, "m", "m", ("0.42.0",))
    assert tags.published_all([url]) == [(url, ["v0.42.0"])]


def fake_git(tmp_path: Path, body: str) -> Path:
    """A shell script that stands in for git (``update.GIT_SAFE``)."""
    script = tmp_path / "git"
    script.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    script.chmod(0o755)
    return script


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def wait_gone(pid: int) -> bool:
    deadline = time.monotonic() + 10
    while alive(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    return not alive(pid)


@pytest.mark.skipif(shutil.which("ssh") is None, reason="needs ssh")
@pytest.mark.skipif(sys.platform == "win32", reason="a silent local socket, as on POSIX")
def test_an_ssh_connect_timeout_is_a_timeout_not_a_lack_of_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ssh gives up (exit 128, "timed out") before git's own timeout: still a timeout."""
    monkeypatch.setattr(tags, "TIMEOUT", 3)
    monkeypatch.setattr(tags, "RETRY_PAUSE", 0)
    with socket.socket() as silent:  # accepts the connection (the backlog) and says nothing
        silent.bind(("127.0.0.1", 0))
        silent.listen(1)
        url = f"ssh://git@127.0.0.1:{silent.getsockname()[1]}/o/r"
        with pytest.raises(update.GitTimeoutError):
            update.read_tags(url, timeout=3)
        with pytest.raises(tags.TagError, match="did not answer in time"):
            tags.published(url)


@pytest.mark.skipif(sys.platform == "win32", reason="the git stand-in is a shell script")
def test_a_direct_interrupt_kills_the_git_of_the_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``add`` calls ``module_tag`` in the main thread: Ctrl-C there must not leave git running."""
    pid_file = tmp_path / "pid"
    script = fake_git(tmp_path, f"echo $$ > {pid_file}\nexec sleep 60")
    monkeypatch.setattr(update, "GIT_SAFE", (str(script),))

    def interrupt() -> None:
        while not pid_file.exists():
            time.sleep(0.01)
        os.kill(os.getpid(), signal.SIGINT)

    threading.Thread(target=interrupt, daemon=True).start()
    with pytest.raises(KeyboardInterrupt):
        tags.module_tag("https://example.invalid/x", (0, 42))
    assert wait_gone(int(pid_file.read_text(encoding="utf-8")))


@pytest.mark.skipif(sys.platform == "win32", reason="the git stand-in is a shell script")
@pytest.mark.parametrize("how", ["stop_running", "interrupt"])
def test_the_children_of_git_die_with_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    """ssh and the remote helpers are git's children: the whole session must go."""
    child_file = tmp_path / "childpid"
    script = fake_git(tmp_path, f"sleep 60 &\necho $! > {child_file}\nwait")
    monkeypatch.setattr(update, "GIT_SAFE", (str(script),))
    monkeypatch.setattr(tags, "RETRY_PAUSE", 60)

    def child_started() -> None:
        deadline = time.monotonic() + 10
        while (not child_file.exists() or not child_file.read_text("utf-8")) and (
            time.monotonic() < deadline
        ):
            time.sleep(0.01)

    if how == "stop_running":
        threading.Thread(
            target=lambda: (child_started(), update.stop_running()), daemon=True
        ).start()
        with pytest.raises(tags.TagError):
            tags.published_all(["https://example.invalid/x"])
    else:
        def interrupted(_answers: object, timeout: float) -> None:
            child_started()
            raise KeyboardInterrupt

        monkeypatch.setattr(tags, "wait", interrupted)
        with pytest.raises(KeyboardInterrupt):
            tags.published_all(["https://example.invalid/x"])
    assert wait_gone(int(child_file.read_text(encoding="utf-8")))


@pytest.mark.skipif(sys.platform == "win32", reason="the git stand-in is a shell script")
def test_the_threads_of_an_interrupted_batch_stay_stopped_when_a_new_one_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "asked"
    script = fake_git(  # ignores TERM and fails after 0.3 s, so the stale threads wake later
        tmp_path, f"echo \"$@\" >> {log}\ntrap '' TERM\nsleep 0.3\necho no >&2\nexit 1"
    )
    monkeypatch.setattr(update, "GIT_SAFE", (str(script),))
    monkeypatch.setattr(tags, "RETRY_PAUSE", 0)
    real_wait = tags.wait

    def interrupted(_answers: object, timeout: float) -> None:
        while not log.exists() or len(log.read_text("utf-8").splitlines()) < 2:
            time.sleep(0.01)
        raise KeyboardInterrupt

    monkeypatch.setattr(tags, "wait", interrupted)
    with pytest.raises(KeyboardInterrupt):
        tags.published_all(["https://example.invalid/a", "https://example.invalid/b"])
    monkeypatch.setattr(tags, "wait", real_wait)
    with pytest.raises(tags.TagError):  # a new batch right away: the old threads wake after it
        tags.published_all(["https://example.invalid/z"])
    time.sleep(1)
    asked = log.read_text(encoding="utf-8")
    assert asked.count("/a") == 1 and asked.count("/b") == 1
