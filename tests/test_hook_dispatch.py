"""``episteme hook``: dispatch to the active components of the project (M2.5)."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from episteme.core import project_config
from episteme.core.project_config import record_trust
from episteme.hooks import dispatch

STUB_HOOK = '''\
import json
import sys


def handle(payload):
    if payload["input"].get("boom"):
        raise RuntimeError("boom")
    sys.stderr.write("payload " + json.dumps(sorted(payload)) + "\\n")
    code = payload["input"].get("exit", 0)
    return {"context": "memory says hi", "notice": "memory notice", "extra": 1, "exit_code": code}
'''


@pytest.fixture
def vault(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "vault"
    path.mkdir()
    monkeypatch.setenv("EPISTEME_VAULT", str(path))
    monkeypatch.setenv("NO_COLOR", "1")
    return path


def _project(tmp_path: Path, vault: Path, components: str | None, trust: bool = True) -> Path:
    root = tmp_path / "proj"
    (root / ".episteme").mkdir(parents=True)
    if components is not None:
        (root / ".episteme" / "config.toml").write_text(
            f"components = {components}\n", encoding="utf-8"
        )
        if trust:
            record_trust(vault, root)
    return root


def _hook(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    root: Path,
    event: str = "UserPromptSubmit",
    extra: dict | None = None,
    client: str = "claude",
) -> tuple[dict, str]:
    data = {"cwd": str(root), **(extra or {})}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))
    dispatch.main(["--client", client, event])
    captured = capsys.readouterr()
    return json.loads(captured.out), captured.err


def _allow_fake(monkeypatch: pytest.MonkeyPatch) -> None:
    """The closed component list of ``config.toml`` also names ``fake``."""
    lists = {**project_config._LIST_KEYS, "components": (*project_config.COMPONENTS, "fake")}
    monkeypatch.setattr(project_config, "_LIST_KEYS", lists)


def test_without_a_client_it_is_a_valid_noop(capsys: pytest.CaptureFixture[str]) -> None:
    dispatch.main([])
    assert capsys.readouterr().out == "{}\n"


def test_a_project_without_config_dispatches_nothing(
    tmp_path: Path, vault: Path, fake_component: Path, capsys, monkeypatch
) -> None:
    _allow_fake(monkeypatch)
    out, _ = _hook(capsys, monkeypatch, _project(tmp_path, vault, None))
    assert out == {}


def test_an_untrusted_config_dispatches_nothing(
    tmp_path: Path, vault: Path, fake_component: Path, capsys, monkeypatch
) -> None:
    _allow_fake(monkeypatch)
    root = _project(tmp_path, vault, '["fake"]', trust=False)
    assert _hook(capsys, monkeypatch, root)[0] == {}


def test_only_the_active_components_are_called(
    tmp_path: Path, vault: Path, fake_component: Path, capsys, monkeypatch
) -> None:
    _allow_fake(monkeypatch)
    calls: list[dict] = []
    monkeypatch.setattr(dispatch, "_call", lambda name, payload: calls.append(payload) or {})
    _hook(capsys, monkeypatch, _project(tmp_path, vault, '["docs"]'))
    assert calls and "fake" not in str(calls)


def test_the_fake_component_is_called_with_the_payload(
    tmp_path: Path, vault: Path, fake_component: Path, monkeypatch
) -> None:
    _allow_fake(monkeypatch)
    seen: list[dict] = []
    handle = dispatch._call
    monkeypatch.setattr(dispatch, "_call", lambda n, p: seen.append(p) or handle(n, p))
    root = _project(tmp_path, vault, '["fake"]')
    data = {"workspacePaths": [str(root)], "x": 1}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))
    dispatch.main(["--client", "agy", "Stop"])
    assert seen[0]["client"] == "agy" and seen[0]["event"] == "Stop"
    assert seen[0]["input"]["x"] == 1 and seen[0]["project_dir"] == str(root)


def test_the_fake_result_without_known_keys_says_nothing(
    tmp_path: Path, vault: Path, fake_component: Path, capsys, monkeypatch
) -> None:
    _allow_fake(monkeypatch)
    out, _ = _hook(capsys, monkeypatch, _project(tmp_path, vault, '["fake"]'))
    assert out == {}


def test_event_name_of_the_input_wins(
    tmp_path: Path, vault: Path, fake_component: Path, monkeypatch
) -> None:
    _allow_fake(monkeypatch)
    seen: list[dict] = []
    monkeypatch.setattr(dispatch, "_call", lambda n, p: seen.append(p) or {})
    root = _project(tmp_path, vault, '["fake"]')
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"hook_event_name": "Stop"})))
    monkeypatch.chdir(root)
    dispatch.main(["--client", "claude", "SessionStart"])
    assert seen[0]["event"] == "Stop"


def _site_with_memory_hook(tmp_path: Path) -> Path:
    site = tmp_path / "site"
    (site / "episteme_memory").mkdir(parents=True)
    (site / "episteme_memory" / "__init__.py").write_text("", encoding="utf-8")
    (site / "episteme_memory" / "hook.py").write_text(STUB_HOOK, encoding="utf-8")
    dist = site / "episteme_memory-0.0.0.dist-info"
    dist.mkdir()
    (dist / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: episteme-memory\nVersion: 0.0.0\n", encoding="utf-8"
    )
    (dist / "entry_points.txt").write_text(
        "[episteme.hooks]\nmemory = episteme_memory.hook:handle\n", encoding="utf-8"
    )
    return site


def _subprocess_hook(
    tmp_path: Path, vault: Path, data: dict, client: str = "claude", event: str = "UserPromptSubmit"
) -> subprocess.CompletedProcess[str]:
    site = _site_with_memory_hook(tmp_path)
    env = {**os.environ, "PYTHONPATH": str(site), "EPISTEME_VAULT": str(vault), "NO_COLOR": "1"}
    return subprocess.run(
        [sys.executable, "-m", "episteme", "hook", "--client", client, event],
        input=json.dumps(data), capture_output=True, text=True, timeout=60, env=env, check=False,
    )


def test_end_to_end_claude_gets_context_and_notice(tmp_path: Path, vault: Path) -> None:
    root = _project(tmp_path, vault, '["memory"]')
    proc = _subprocess_hook(tmp_path, vault, {"cwd": str(root)})
    assert proc.returncode == 0
    assert json.loads(proc.stdout) == {
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": "memory says hi",
        },
        "systemMessage": "memory notice",
    }
    assert '["args", "client", "event", "input", "project_dir", "session_id"]' in proc.stderr


def test_end_to_end_a_raising_component_gives_valid_json_and_exit_0(
    tmp_path: Path, vault: Path
) -> None:
    root = _project(tmp_path, vault, '["memory"]')
    proc = _subprocess_hook(tmp_path, vault, {"cwd": str(root), "boom": True})
    assert proc.returncode == 0
    assert json.loads(proc.stdout) == {}
    assert "memory: RuntimeError: boom" in proc.stderr


def test_end_to_end_garbage_on_stdin_gives_empty_json(tmp_path: Path, vault: Path) -> None:
    site = _site_with_memory_hook(tmp_path)
    env = {**os.environ, "PYTHONPATH": str(site), "EPISTEME_VAULT": str(vault)}
    proc = subprocess.run(
        [sys.executable, "-m", "episteme", "hook", "--client", "copilot", "x"],
        input="not json", capture_output=True, text=True, timeout=60, env=env, check=False,
    )
    assert proc.returncode == 0 and json.loads(proc.stdout) == {}


def _stub(monkeypatch: pytest.MonkeyPatch, results: dict[str, dict]) -> list[dict]:
    seen: list[dict] = []

    def call(name: str, payload: dict) -> dict:
        seen.append(payload)
        return results[name]

    monkeypatch.setattr(dispatch, "_call", call)
    return seen


def _stdin(monkeypatch: pytest.MonkeyPatch, data: dict) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))


@pytest.mark.usefixtures("fake_component")
def test_the_payload_carries_args_and_the_session_id(
    tmp_path: Path, vault: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_fake(monkeypatch)
    seen = _stub(monkeypatch, {"fake": {}})
    root = _project(tmp_path, vault, '["fake"]')
    _stdin(monkeypatch, {"cwd": str(root), "session_id": "s1"})
    dispatch.main(["--client", "claude", "Stop", "--wait"])
    assert seen[0]["args"] == ["--wait"] and seen[0]["session_id"] == "s1"


@pytest.mark.usefixtures("fake_component")
def test_the_session_id_falls_back_to_the_environment(
    tmp_path: Path, vault: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_fake(monkeypatch)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "env-1")
    seen = _stub(monkeypatch, {"fake": {}})
    _stdin(monkeypatch, {"cwd": str(_project(tmp_path, vault, '["fake"]'))})
    dispatch.main(["--client", "claude", "Stop"])
    assert seen[0]["session_id"] == "env-1"
    assert dispatch.session_id({"sessionId": "c"}) == "c"


@pytest.mark.usefixtures("fake_component")
def test_a_cwd_in_a_subfolder_finds_the_project(
    tmp_path: Path, vault: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_fake(monkeypatch)
    seen = _stub(monkeypatch, {"fake": {}})
    root = _project(tmp_path, vault, '["fake"]')
    (root / "sub").mkdir()
    _stdin(monkeypatch, {"cwd": str(root / "sub")})
    dispatch.main(["--client", "claude", "Stop"])
    assert seen[0]["project_dir"] == str(root.resolve())


@pytest.mark.usefixtures("fake_component")
def test_response_is_merged_and_the_first_component_wins(
    tmp_path: Path, vault: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    _allow_fake(monkeypatch)
    root = _project(tmp_path, vault, '["docs", "fake"]')
    _stub(monkeypatch, {
        "docs": {"response": {"decision": "continue", "a": 1}},
        "fake": {"response": {"decision": "block", "b": 2}},
    })
    _stdin(monkeypatch, {"cwd": str(root)})
    assert dispatch.main(["--client", "claude", "Stop"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {"decision": "continue", "a": 1, "b": 2}
    assert "'decision' given twice" in captured.err


@pytest.mark.usefixtures("fake_component")
def test_exit_code_2_sends_the_notice_to_stderr(
    tmp_path: Path, vault: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    _allow_fake(monkeypatch)
    root = _project(tmp_path, vault, '["docs", "fake"]')
    _stub(monkeypatch, {"docs": {"exit_code": 2, "notice": "wake up"}, "fake": {"exit_code": 0}})
    _stdin(monkeypatch, {"cwd": str(root)})
    assert dispatch.main(["--client", "claude", "Stop"]) == 2
    captured = capsys.readouterr()
    assert captured.err == "wake up\n"
    assert json.loads(captured.out) == {}


def test_end_to_end_the_process_exits_with_the_component_code(
    tmp_path: Path, vault: Path
) -> None:
    root = _project(tmp_path, vault, '["memory"]')
    proc = _subprocess_hook(tmp_path, vault, {"cwd": str(root), "exit": 2}, event="Stop")
    assert proc.returncode == 2
    assert "memory notice" in proc.stderr
