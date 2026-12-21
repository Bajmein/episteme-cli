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


class Hook:
    """A vault, a project and ``dispatch.main`` run in process with a stubbed component list."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
        self.tmp_path = tmp_path
        self.monkeypatch = monkeypatch
        self.capsys = capsys
        self.vault = tmp_path / "vault"
        self.vault.mkdir()
        self.seen: list[dict] = []
        monkeypatch.setenv("EPISTEME_VAULT", str(self.vault))
        monkeypatch.setenv("NO_COLOR", "1")
        monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)

    def allow_fake(self) -> None:
        """The closed component list of ``config.toml`` also names ``fake``."""
        lists = {**project_config._LIST_KEYS, "components": (*project_config.COMPONENTS, "fake")}
        self.monkeypatch.setattr(project_config, "_LIST_KEYS", lists)

    def project(self, components: str | None, trust: bool = True) -> Path:
        root = self.tmp_path / "proj"
        (root / ".episteme").mkdir(parents=True)
        if components is not None:
            config = root / ".episteme" / "config.toml"
            config.write_text(f"components = {components}\n", encoding="utf-8")
            if trust:
                record_trust(self.vault, root)
        return root

    def stub(self, results: dict[str, dict]) -> None:
        """Components answer ``results`` without an entry point; ``seen`` keeps their payloads."""

        def call(name: str, payload: dict) -> dict:
            self.seen.append(payload)
            return results[name]

        self.monkeypatch.setattr(dispatch, "_call", call)
        self.monkeypatch.setattr(dispatch, "_hooked", sorted)

    def spy(self) -> None:
        """Record the payloads of the real components, which still answer."""
        real = dispatch._call

        def call(name: str, payload: dict) -> dict:
            self.seen.append(payload)
            return real(name, payload)

        self.monkeypatch.setattr(dispatch, "_call", call)

    def run(self, data: dict, *argv: str) -> tuple[int, dict, str]:
        """``(exit code, stdout JSON, stderr)`` of ``--client claude`` (or ``argv``)."""
        self.monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))
        code = dispatch.main(list(argv) or ["--client", "claude", "Stop"])
        captured = self.capsys.readouterr()
        return code, json.loads(captured.out), captured.err


@pytest.fixture
def hook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> Hook:
    return Hook(tmp_path, monkeypatch, capsys)


@pytest.fixture
def fake_hook(hook: Hook, fake_component: Path) -> Hook:
    hook.allow_fake()
    return hook


def test_without_a_client_it_is_a_valid_noop(capsys: pytest.CaptureFixture[str]) -> None:
    assert dispatch.main([]) == 0
    assert capsys.readouterr().out == "{}\n"


def test_a_project_without_config_dispatches_nothing(fake_hook: Hook) -> None:
    root = fake_hook.project(None)
    assert fake_hook.run({"cwd": str(root)})[1] == {}


def test_an_untrusted_config_dispatches_nothing(fake_hook: Hook) -> None:
    fake_hook.stub({"fake": {"context": "x"}})
    root = fake_hook.project('["fake"]', trust=False)
    fake_hook.run({"cwd": str(root)})
    assert fake_hook.seen == []


def test_only_the_active_components_are_called(fake_hook: Hook) -> None:
    fake_hook.stub({"docs": {}})
    fake_hook.run({"cwd": str(fake_hook.project('["docs"]'))})
    assert [p["project_dir"] for p in fake_hook.seen] == [str(fake_hook.tmp_path / "proj")]


def test_a_component_with_hooks_false_is_not_called(fake_hook: Hook) -> None:
    fake_hook.stub({"docs": {}, "memory": {}})
    root = fake_hook.project('["docs", "memory"]')
    (root / ".episteme" / "config.toml").write_text(
        'components = ["docs", "memory"]\n[memory]\nhooks = false\n', encoding="utf-8"
    )
    record_trust(fake_hook.vault, root)
    fake_hook.run({"cwd": str(root)})
    assert len(fake_hook.seen) == 1  # only docs; memory's table says hooks = false


def test_hooks_true_or_missing_keeps_the_component(fake_hook: Hook) -> None:
    fake_hook.stub({"docs": {}, "memory": {}})
    root = fake_hook.project('["docs", "memory"]')
    (root / ".episteme" / "config.toml").write_text(
        'components = ["docs", "memory"]\n[memory]\nhooks = true\n', encoding="utf-8"
    )
    record_trust(fake_hook.vault, root)
    fake_hook.run({"cwd": str(root)})
    assert len(fake_hook.seen) == 2


def test_the_fake_component_is_called_with_the_payload(fake_hook: Hook) -> None:
    fake_hook.stub({"fake": {}})
    root = fake_hook.project('["fake"]')
    fake_hook.run({"workspacePaths": [str(root)], "x": 1}, "--client", "agy", "Stop")
    seen = fake_hook.seen[0]
    assert seen["client"] == "agy" and seen["event"] == "Stop"
    assert seen["input"]["x"] == 1 and seen["project_dir"] == str(root.resolve())


def test_the_real_fake_component_says_nothing_without_known_keys(fake_hook: Hook) -> None:
    fake_hook.spy()
    root = fake_hook.project('["fake"]')
    assert fake_hook.run({"cwd": str(root)}) == (0, {}, "")
    assert [p["client"] for p in fake_hook.seen] == ["claude"]  # it was called, and said nothing


def test_event_name_of_the_input_wins(fake_hook: Hook) -> None:
    fake_hook.stub({"fake": {}})
    root = fake_hook.project('["fake"]')
    fake_hook.run({"cwd": str(root), "hook_event_name": "Stop"}, "--client", "claude", "Start")
    assert fake_hook.seen[0]["event"] == "Stop"


def test_the_payload_carries_args_and_the_session_id(fake_hook: Hook) -> None:
    fake_hook.stub({"fake": {}})
    root = fake_hook.project('["fake"]')
    fake_hook.run({"cwd": str(root), "session_id": "s1"}, "--client", "claude", "Stop", "--wait")
    assert fake_hook.seen[0]["args"] == ["--wait"] and fake_hook.seen[0]["session_id"] == "s1"


def test_the_session_id_falls_back_to_the_environment(fake_hook: Hook) -> None:
    fake_hook.monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "env-1")
    fake_hook.stub({"fake": {}})
    fake_hook.run({"cwd": str(fake_hook.project('["fake"]'))})
    assert fake_hook.seen[0]["session_id"] == "env-1"


def test_a_cwd_in_a_subfolder_finds_the_project(fake_hook: Hook) -> None:
    fake_hook.stub({"fake": {}})
    root = fake_hook.project('["fake"]')
    (root / "sub").mkdir()
    fake_hook.run({"cwd": str(root / "sub")})
    assert fake_hook.seen[0]["project_dir"] == str(root.resolve())


def test_response_is_merged_and_the_first_component_wins(fake_hook: Hook) -> None:
    fake_hook.stub({
        "docs": {"response": {"decision": "continue", "a": 1}},
        "fake": {"response": {"decision": "block", "b": 2}},
    })
    root = fake_hook.project('["docs", "fake"]')
    code, out, err = fake_hook.run({"cwd": str(root)})
    assert code == 0 and out == {"decision": "continue", "a": 1, "b": 2}
    assert "'decision' given twice" in err


def test_exit_code_2_sends_the_notice_to_stderr(fake_hook: Hook) -> None:
    fake_hook.stub({"docs": {"exit_code": 2, "notice": "wake up"}, "fake": {"exit_code": 0}})
    root = fake_hook.project('["docs", "fake"]')
    assert fake_hook.run({"cwd": str(root)}) == (2, {}, "wake up\n")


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


def _process(hook: Hook, data: dict | str, *argv: str) -> subprocess.CompletedProcess[str]:
    """``python -m episteme hook`` with the ``memory`` stub installed; ``data`` is stdin."""
    site = _site_with_memory_hook(hook.tmp_path)
    env = {**os.environ, "PYTHONPATH": str(site), "EPISTEME_VAULT": str(hook.vault)}
    args = argv or ("--client", "claude", "UserPromptSubmit")
    return subprocess.run(
        [sys.executable, "-m", "episteme", "hook", *args],
        input=data if isinstance(data, str) else json.dumps(data),
        capture_output=True, text=True, timeout=60, env=env, check=False,
    )


def test_end_to_end_claude_gets_context_and_notice(hook: Hook) -> None:
    root = hook.project('["memory"]')
    proc = _process(hook, {"cwd": str(root)})
    assert proc.returncode == 0
    out = json.loads(proc.stdout)
    assert out["hookSpecificOutput"] == {
        "hookEventName": "UserPromptSubmit",
        "additionalContext": "memory says hi",
    }
    assert "memory notice" in out["systemMessage"]
    assert '["args", "client", "event", "input", "project_dir", "session_id"]' in proc.stderr


def test_end_to_end_a_raising_component_gives_valid_json_and_exit_0(hook: Hook) -> None:
    root = hook.project('["memory"]')
    proc = _process(hook, {"cwd": str(root), "boom": True})
    assert proc.returncode == 0
    assert json.loads(proc.stdout) == {}
    assert "memory: RuntimeError: boom" in proc.stderr


def test_end_to_end_garbage_on_stdin_gives_empty_json(hook: Hook) -> None:
    proc = _process(hook, "not json", "--client", "copilot", "x")
    assert proc.returncode == 0 and json.loads(proc.stdout) == {}


def test_end_to_end_the_stop_waiter_exits_2_with_empty_json_and_the_notice_on_stderr(
    hook: Hook,
) -> None:
    """What an ``asyncRewake`` hook is read for: code 2, ``{}`` on stdout, notice on stderr."""
    root = hook.project('["memory"]')
    proc = _process(hook, {"cwd": str(root), "exit": 2}, "--client", "claude", "Stop", "--wait")
    assert proc.returncode == 2
    assert json.loads(proc.stdout) == {}
    assert "memory notice" in proc.stderr


@pytest.mark.parametrize(
    ("argv", "event", "args"),
    [
        (["--client", "claude", "Stop", "--timeout", "10"], "Stop", ["--timeout", "10"]),
        (["--client=agy", "--wait", "Stop"], "Stop", ["--wait"]),
        (["Stop", "--client", "copilot", "extra"], "Stop", ["extra"]),
    ],
)
def test_only_the_first_positional_is_the_event(
    argv: list[str], event: str, args: list[str]
) -> None:
    parsed = dispatch._parse(argv)
    assert parsed is not None and parsed[1:] == (event, args)


def test_a_response_dict_merges_one_level_into_the_generated_one() -> None:
    ours = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": "c"}}
    theirs = {"hookSpecificOutput": {"permissionDecision": "allow", "hookEventName": "X"}}
    merged = dispatch._merge(ours, theirs)
    assert merged["hookSpecificOutput"] == {
        "hookEventName": "X", "additionalContext": "c", "permissionDecision": "allow",
    }


def test_response_lists_concatenate() -> None:
    assert dispatch._merge({"injectSteps": [1]}, {"injectSteps": [2]}) == {"injectSteps": [1, 2]}


def test_any_other_clash_is_won_by_the_response_with_a_warning(capsys) -> None:
    assert dispatch._merge({"k": "a"}, {"k": {"b": 1}}) == {"k": {"b": 1}}
    assert "replaces the generated one" in capsys.readouterr().err


def test_a_response_key_without_a_clash_is_added() -> None:
    assert dispatch._merge({"a": 1}, {"b": 2}) == {"a": 1, "b": 2}


def test_the_notice_on_stderr_is_cleaned(fake_hook: Hook) -> None:
    fake_hook.stub({"fake": {"exit_code": 2, "notice": "a\x1b[31mb"}})
    root = fake_hook.project('["fake"]')
    assert fake_hook.run({"cwd": str(root)})[2] == "a[31mb\n"


def test_a_session_start_adds_the_startup_notices_to_the_answer(hook: Hook) -> None:
    hook.monkeypatch.setattr(dispatch, "_startup_notices", lambda active: ["hello there"])
    root = hook.project(None)
    data = {"cwd": str(root), "source": "startup"}
    code, out, _ = hook.run(data, "--client", "claude", "SessionStart")
    assert (code, out) == (0, {"systemMessage": "hello there"})
    assert hook.run({**data, "source": "clear"}, "--client", "claude", "SessionStart")[1] == {}
