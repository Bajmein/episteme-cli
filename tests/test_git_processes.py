"""``git ls-remote`` as a process: an interrupt, a stop and a timeout must leave none running.

The git stand-ins are shell scripts (``update.GIT_SAFE``); ``ssh`` is real.
"""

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
from typing import cast

import pytest
from test_install import make_repo

from episteme.hooks import update
from episteme.install import tags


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


def wait_for_text(path: Path) -> None:
    """Wait (up to 10 s) until the stand-in wrote something into ``path``."""
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if path.exists() and path.read_text(encoding="utf-8"):
            return
        time.sleep(0.01)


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
        wait_for_text(child_file)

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


@pytest.mark.skipif(sys.platform == "win32", reason="the git stand-in is a shell script")
def test_a_timeout_does_not_wait_for_a_child_that_holds_the_pipes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On Windows only git itself is killed: its child keeps the pipes open, and reading them
    to the end would last as long as the child."""
    child_file = tmp_path / "childpid"
    script = fake_git(tmp_path, f"sleep 10 &\necho $! > {child_file}\nwait")
    monkeypatch.setattr(update, "GIT_SAFE", (str(script),))
    started = time.monotonic()
    try:
        with monkeypatch.context() as windows:
            windows.setattr(update.sys, "platform", "win32")  # kill git alone, no session
            with pytest.raises(update.GitTimeoutError):
                update.read_tags("https://example.invalid/x", timeout=1)
        assert time.monotonic() - started < 3
    finally:
        wait_for_text(child_file)
        os.kill(int(child_file.read_text(encoding="utf-8")), signal.SIGKILL)


def test_the_output_of_git_is_read_as_utf_8_whatever_the_locale() -> None:
    """A byte that is not UTF-8 is replaced, not a crash of the reader (issue #306)."""
    script = "import sys; sys.stdout.buffer.write(bytes([0xe2, 0x9c, 0x94, 0x20, 0xff]))"
    assert update._git_output([sys.executable, "-c", script], 10) == "\u2714 \ufffd"


def test_the_output_of_git_is_utf_8_even_when_python_is_not_in_utf_8_mode() -> None:
    """Without ``encoding="utf-8"`` the reader would use the locale's (ASCII here): a ``✔``
    from the child must survive. Run in a Python started without UTF-8 mode (issue #306)."""
    child = "import sys; sys.stdout.buffer.write('\\u2714'.encode())"
    code = (
        "from episteme.hooks import update; import sys; "
        "sys.stdout.buffer.write("
        f"update._git_output([sys.executable, '-c', {child!r}], 10).encode())"
    )
    env = {**os.environ, "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0", "LC_ALL": "C"}
    done = subprocess.run(  # nosec B603
        [sys.executable, "-X", "utf8=0", "-c", code],
        env=env, capture_output=True, check=False, timeout=60,
    )
    assert done.stdout.decode("utf-8").strip() == "\u2714", done.stderr


class _Child:
    """What ``_signal`` reads of a ``Popen``: ``returncode``, ``pid`` and ``kill``."""

    returncode = None
    pid = 4242

    def __init__(self) -> None:
        self.killed = False

    def kill(self) -> None:
        self.killed = True


def test_on_windows_a_stopped_git_takes_its_whole_tree_with_taskkill(monkeypatch) -> None:
    calls: list[list[str]] = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        assert kwargs["timeout"] == update.TASKKILL_TIMEOUT and not kwargs.get("shell")
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(update.sys, "platform", "win32")
    monkeypatch.setenv("SYSTEMROOT", r"C:\Win")
    monkeypatch.setattr(update.subprocess, "run", fake_run)
    child = _Child()
    update._signal(cast(subprocess.Popen[str], child), hard=True)
    taskkill = os.path.join(r"C:\Win", "System32", "taskkill.exe")  # never from the working folder
    assert calls == [[taskkill, "/T", "/F", "/PID", "4242"]] and not child.killed


def test_on_windows_stopping_many_gits_runs_one_taskkill_for_all(monkeypatch) -> None:
    calls: list[list[str]] = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        assert kwargs["timeout"] == update.TASKKILL_TIMEOUT
        return subprocess.CompletedProcess(argv, 0)

    class Numbered(_Child):
        def __init__(self, pid: int) -> None:
            super().__init__()
            self.pid = pid

    children = [Numbered(pid) for pid in (11, 12, 13)]
    monkeypatch.setattr(update.sys, "platform", "win32")
    monkeypatch.setenv("SYSTEMROOT", r"C:\Win")
    monkeypatch.setattr(update.subprocess, "run", fake_run)
    monkeypatch.setattr(update, "_running", set(children))
    update.stop_running()
    assert len(calls) == 1  # not one taskkill (up to TASKKILL_TIMEOUT s) after another
    taskkill = os.path.join(r"C:\Win", "System32", "taskkill.exe")
    assert calls[0][:3] == [taskkill, "/T", "/F"]
    pairs = calls[0][3:]  # each pid is announced by its own /PID
    assert pairs[0::2] == ["/PID"] * 3 and sorted(pairs[1::2]) == ["11", "12", "13"]
    assert not any(c.killed for c in children)


@pytest.mark.parametrize("failure", ["timeout", "missing", "refused"])
def test_on_windows_a_failing_taskkill_falls_back_to_killing_git(monkeypatch, failure) -> None:
    def fake_run(argv, **kwargs):
        if failure == "timeout":
            raise subprocess.TimeoutExpired(argv, 5)
        if failure == "missing":
            raise FileNotFoundError(argv[0])
        return subprocess.CompletedProcess(argv, 128)

    monkeypatch.setattr(update.sys, "platform", "win32")
    monkeypatch.setattr(update.subprocess, "run", fake_run)
    child = _Child()
    update._signal(cast(subprocess.Popen[str], child), hard=True)
    assert child.killed


def test_on_windows_a_second_ctrl_c_during_taskkill_still_kills_git(monkeypatch) -> None:
    def fake_run(argv, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(update.sys, "platform", "win32")
    monkeypatch.setattr(update.subprocess, "run", fake_run)
    child = _Child()
    with pytest.raises(KeyboardInterrupt):
        update._signal(cast(subprocess.Popen[str], child), hard=True)
    assert child.killed


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX: signals the process group")
def test_on_posix_a_stopped_git_gets_a_signal_to_its_group_not_taskkill(monkeypatch) -> None:
    sent: list[tuple[int, int]] = []
    monkeypatch.setattr(update.os, "killpg", lambda pid, sig: sent.append((pid, sig)))
    monkeypatch.setattr(update.subprocess, "run", lambda *a, **k: pytest.fail("taskkill"))
    child = _Child()
    update._signal(cast(subprocess.Popen[str], child), hard=True)
    update._signal(cast(subprocess.Popen[str], child), hard=False)
    assert sent == [(4242, signal.SIGKILL), (4242, signal.SIGTERM)] and not child.killed
