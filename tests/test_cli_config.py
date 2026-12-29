"""``episteme config``: global edits go through load_config; project edits use a closed list."""

from __future__ import annotations

import os
import stat
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
import typer
from cli_env import PERMISSIONS, Env, make_env

from episteme.cli import _common, app
from episteme.core import project_config as pc
from episteme.core.vault import load_config


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    made = make_env(tmp_path, monkeypatch)
    assert made.run("init", "--global")[0] == 0
    return made


def _toml(env: Env) -> str:
    return (env.vault / "episteme.toml").read_text(encoding="utf-8")


def _local(env: Env) -> Path:
    return env.project / ".episteme" / "config.toml"


def _foreign(env: Env, text: str = 'project = "theirs"\n') -> Path:
    """A ``.episteme/`` that came with a clone: this machine never recorded it."""
    _local(env).parent.mkdir()
    _local(env).write_text(text, encoding="utf-8")
    return _local(env)


# Global --------------------------------------------------------------------------------------


def test_set_and_get_a_global_value(env: Env) -> None:
    assert env.run("config", "set", "messages.enabled", "true")[0] == 0
    assert load_config(env.vault).messages.enabled is True
    assert env.run("config", "get", "messages.enabled") == (0, "true\n")


def test_set_keeps_comments_and_the_rest_of_the_file(env: Env) -> None:
    before = _toml(env)
    env.run("config", "set", "backup.dir", str(env.home / "bk"))
    after = _toml(env)
    assert after.startswith(before)
    assert after.count("# [backup]") == 1


def test_set_of_a_foreign_table_is_kept_byte_for_byte(env: Env) -> None:
    mine = '[docs]\n# keep me\nfoo   =   "x"   # as is\n\n'
    (env.vault / "episteme.toml").write_text(_toml(env) + mine, encoding="utf-8")
    assert env.run("config", "set", "messages.enabled", "true")[0] == 0
    assert mine in _toml(env)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("session.archive_days", "0"),
        ("session.nope", "1"),
        ("messages.enabled", "maybe"),
        ("backup.dir", "relative/path"),
        ("zones.memory.mode", '"bogus"'),
    ],
)
def test_a_value_load_config_rejects_is_not_written(env: Env, key: str, value: str) -> None:
    before = _toml(env)
    code, out = env.run("config", "set", key, value)
    assert code == 1
    assert "Nothing was written" in out
    assert _toml(env) == before


def test_backup_dir_inside_the_vault_is_rejected(env: Env) -> None:
    before = _toml(env)
    code, out = env.run("config", "set", "backup.dir", str(env.vault / "bk"))
    assert code == 1
    assert "outside the vault" in out
    assert _toml(env) == before


@pytest.mark.parametrize("key", ["evil.key", "backup", "memory"])
def test_global_key_must_be_table_dot_key_in_a_known_table(env: Env, key: str) -> None:
    before = _toml(env)
    assert env.run("config", "set", key, "1")[0] == 1
    assert _toml(env) == before


def test_add_appends_without_duplicates(env: Env) -> None:
    env.run("config", "add", "recall.private", "secret")
    env.run("config", "add", "recall.private", "secret")
    env.run("config", "add", "recall.private", "other")
    assert env.run("config", "get", "recall.private") == (0, '["secret", "other"]\n')


def test_add_to_something_that_is_not_a_list_fails(env: Env) -> None:
    env.run("config", "set", "messages.enabled", "true")
    code, out = env.run("config", "add", "messages.enabled", "x")
    assert code == 1
    assert "not a list" in out


def test_get_of_a_missing_key_exits_1(env: Env) -> None:
    code, out = env.run("config", "get", "backup.dir")
    assert code == 1
    assert "not set" in out


def test_get_of_a_table_prints_it(env: Env) -> None:
    env.run("config", "set", "messages.enabled", "true")
    assert env.run("config", "get", "messages") == (0, "enabled = true\n")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_set_keeps_the_file_mode(env: Env) -> None:
    env.run("config", "set", "messages.enabled", "true")
    assert stat.S_IMODE((env.vault / "episteme.toml").stat().st_mode) == 0o600


def test_config_without_a_vault_points_to_init(env: Env) -> None:
    code, out = env.run("config", "get", "backup.dir", "--vault", str(env.home / "none"))
    assert code == 1
    assert "episteme init" in out


def test_config_uses_the_vault_variable(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    other = env.home / "other"
    env.run("init", "--vault", str(other))
    monkeypatch.setenv("EPISTEME_VAULT", str(other))
    env.run("config", "set", "messages.enabled", "true")
    assert "enabled = true" in (other / "episteme.toml").read_text(encoding="utf-8")
    assert "enabled = true" not in _toml(env)


# Project -------------------------------------------------------------------------------------


def test_local_set_creates_the_file_in_the_git_root_and_trusts_it(env: Env) -> None:
    sub = env.project / "src"
    sub.mkdir()
    os.chdir(sub)
    assert env.run("config", "set", "--local", "project", "demo")[0] == 0
    assert _local(env).read_text(encoding="utf-8") == 'project = "demo"\n'
    assert pc.trust_state(env.vault, env.project) is pc.Trust.TRUSTED


def test_local_set_refuses_a_file_named_as_the_project_folder(env: Env) -> None:
    (env.project / ".episteme").write_text("mine", encoding="utf-8")
    code, out = env.run("config", "set", "--local", "project", "demo")
    assert code == 1
    assert "must be a folder, not a file" in out


@PERMISSIONS
@pytest.mark.parametrize("command", [("init",), ("config", "set", "--local", "project", "x")])
@pytest.mark.parametrize("denied", [(0o555, "write"), (0o000, "read")])
def test_a_project_folder_without_access_is_an_error(
    env: Env,
    locked: Callable[[Path, int], None],
    command: tuple[str, ...],
    denied: tuple[int, str],
) -> None:
    mode, verb = denied
    folder = _local(env).parent
    folder.mkdir()
    locked(folder, mode)
    code, out = env.run(*command)
    assert code == 1 and f"cannot {verb} {_local(env)}: Permission denied." in out


@PERMISSIONS
@pytest.mark.parametrize(
    "command", [("init",), ("add", "python"), ("config", "set", "--local", "project", "x")]
)
def test_a_project_that_cannot_hold_the_folder_is_an_error(
    env: Env, locked: Callable[[Path, int], None], command: tuple[str, ...]
) -> None:
    locked(env.project, 0o555)
    code, out = env.run(*command)
    assert code == 1 and f"cannot write {_local(env)}: Permission denied." in out


@PERMISSIONS
@pytest.mark.parametrize(
    "command",
    [
        ("init",),
        ("add", "python"),
        ("config", "set", "--local", "project", "x"),
        ("config", "get", "--local", "project"),
    ],
)
def test_a_project_config_that_cannot_be_read_is_an_error(
    env: Env, locked: Callable[[Path, int], None], command: tuple[str, ...]
) -> None:
    env.run("config", "set", "--local", "project", "mine")
    locked(_local(env), 0o000)
    code, out = env.run(*command)
    assert code == 1 and f"cannot read {_local(env)}: Permission denied." in out


@PERMISSIONS
def test_status_goes_on_with_a_project_config_that_cannot_be_read(
    env: Env, locked: Callable[[Path, int], None]
) -> None:
    env.run("config", "set", "--local", "project", "mine")
    locked(_local(env), 0o000)
    code, out = env.run("status")
    assert code == 0 and f"cannot read {_local(env)}: Permission denied." in out


@PERMISSIONS
@pytest.mark.parametrize(
    "case", [(0, ("status",)), (1, ("config", "get", "--local", "project"))]
)
def test_a_locked_project_folder_is_not_taken_for_a_missing_one(
    env: Env, locked: Callable[[Path, int], None], case: tuple[int, tuple[str, ...]]
) -> None:
    expected, command = case
    env.run("config", "set", "--local", "project", "mine")
    (env.project / "sub").mkdir()
    os.chdir(env.project / "sub")
    locked(_local(env).parent, 0o000)
    code, out = env.run(*command)
    assert code == expected and f"cannot read {_local(env)}: Permission denied." in out


@PERMISSIONS
def test_a_locked_folder_above_the_repo_is_not_its_project(
    env: Env, locked: Callable[[Path, int], None]
) -> None:
    """Someone else's vault, say: ``~/.episteme`` is owner-only."""
    above = env.project.parent / ".episteme"
    above.mkdir()
    locked(above, 0o000)
    assert pc.find_project_root(env.project) is None
    code, out = env.run("init")
    assert code == 0 and "belongs to another project" not in out


@PERMISSIONS
def test_a_registry_folder_the_person_closed_is_not_opened_again(
    env: Env, locked: Callable[[Path, int], None]
) -> None:
    env.run("init")
    index = env.vault / ".index"
    locked(index, 0o500)
    with pytest.raises(pc.ProjectConfigError, match="cannot write"):
        pc.check_writable(env.vault, env.project)
    assert stat.S_IMODE(index.stat().st_mode) == 0o500


@PERMISSIONS
@pytest.mark.parametrize(("before", "after"), [
        (0o644, 0o700), (0o600, 0o700), (0o500, 0o500),
        (0o400, 0o500), (0o070, 0o500), (0o777, 0o700),
    ])
def test_an_existing_private_dir_only_loses_bits(
    tmp_path: Path, locked: Callable[[Path, int], None], before: int, after: int
) -> None:
    from episteme.core.perms import make_private_dir

    folder = tmp_path / "d"
    folder.mkdir()
    locked(folder, before)
    make_private_dir(folder)
    assert stat.S_IMODE(folder.stat().st_mode) == after
    fresh = tmp_path / "a" / "b"
    make_private_dir(fresh)
    assert stat.S_IMODE(fresh.stat().st_mode) == 0o700


def test_registered_reads_the_registry_once(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    env.run("init")
    reads: list[Path] = []
    real = pc.read_projects
    monkeypatch.setattr(pc, "read_projects", lambda p, *a: reads.append(p) or real(p, *a))
    assert _common.registered(env.vault) == [env.project.resolve()]
    assert len(reads) == 1


@PERMISSIONS
def test_a_project_without_access_is_not_forgotten(
    env: Env, locked: Callable[[Path, int], None]
) -> None:
    env.run("init")
    locked(_local(env).parent, 0o000)
    assert pc.prune_trust(env.vault)[0] == []
    assert len(pc.trusted_projects(env.vault)) == 1


@pytest.mark.parametrize("command", [("init",), ("config", "set", "--local", "project", "x")])
def test_without_a_writable_registry_no_project_config_is_written(
    env: Env, command: tuple[str, ...]
) -> None:
    (env.vault / ".index").write_text("in the way", encoding="utf-8")
    code, out = env.run(*command)
    assert code == 1 and f"cannot write {env.vault / '.index' / 'trust.json'}: " in out
    assert not _local(env).exists()


@pytest.mark.parametrize("command", [("init",), ("config", "set", "--local", "project", "x")])
def test_a_registry_that_is_a_folder_stops_before_the_project_config(
    env: Env, command: tuple[str, ...]
) -> None:
    registry = env.vault / ".index" / "trust.json"
    registry.mkdir(parents=True)
    code, out = env.run(*command)
    assert code == 1 and str(registry) in out
    assert not _local(env).exists()


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses to replace these")
@pytest.mark.parametrize("name", ["config", "registry"])
def test_a_read_only_file_is_not_writable_on_windows(
    env: Env, locked: Callable[[Path, int], None], name: str
) -> None:
    env.run("init")
    path = {"config": _local(env), "registry": env.vault / ".index" / "trust.json"}[name]
    locked(path, 0o444)
    with pytest.raises(pc.ProjectConfigError, match="cannot write"):
        pc.check_writable(env.vault, env.project)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX owner and mode bits")
@pytest.mark.parametrize("name", ["config", "registry"])
def test_an_immutable_file_is_refused_before_anything_is_changed(
    env: Env, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """``chattr +i`` needs root: its effect is ``os.access`` saying no to a 0600 file we own."""
    env.run("init")
    path = {"config": _local(env), "registry": env.vault / ".index" / "trust.json"}[name]
    before = _local(env).read_bytes()
    real = os.access
    monkeypatch.setattr(os, "access", lambda p, mode: False if Path(p) == path else real(p, mode))
    with pytest.raises(pc.ProjectConfigError, match=f"cannot write {path}: Operation not perm"):
        pc.check_writable(env.vault, env.project)
    code, out = env.run("remove", "memory")
    assert code == 1 and f"cannot write {path}: Operation not permitted." in out
    assert "Traceback" not in out and _local(env).read_bytes() == before


@PERMISSIONS
def test_a_registry_that_cannot_be_read_is_not_overwritten(
    env: Env, locked: Callable[[Path, int], None], tmp_path: Path
) -> None:
    env.run("init")
    registry = env.vault / ".index" / "trust.json"
    before = registry.read_bytes()
    locked(registry, 0o000)
    other = tmp_path / "other"
    (other / ".git").mkdir(parents=True)
    os.chdir(other)
    code, out = env.run("init")
    assert code == 1 and f"cannot read {registry}: Permission denied." in out
    assert not (other / ".episteme" / "config.toml").exists()
    assert pc.trusted_projects(env.vault) == []  # episteme-messages calls it without a guard
    os.chdir(env.project)
    assert f"cannot read {registry}: Permission denied." in env.run("status")[1]
    registry.chmod(0o600)
    assert registry.read_bytes() == before


@pytest.mark.parametrize(
    "damaged",
    [
        b"",
        b'{"version": 1, "proj',
        b"\xff",
        b"[]",
        b"{}",
        b'{"projects": []}',
        b'{"projects": {"/p": 1}}',
        b"[" * 100000,
    ],
    ids=["empty", "cut", "not-utf8", "list", "no-projects", "projects-list", "number", "nested"],
)
def test_a_damaged_registry_is_not_overwritten(env: Env, damaged: bytes, tmp_path: Path) -> None:
    env.run("init")
    registry = env.vault / ".index" / "trust.json"
    registry.write_bytes(damaged)
    other = tmp_path / "other"
    (other / ".git").mkdir(parents=True)
    os.chdir(other)
    code, out = env.run("init")
    assert code == 1 and f"{registry} is damaged" in out
    assert not (other / ".episteme" / "config.toml").exists()
    assert pc.trusted_projects(env.vault) == []  # episteme-messages calls it without a guard
    os.chdir(env.project)
    for command in (("init", "--yes"), ("config", "set", "--local", "project", "x")):
        code, out = env.run(*command)
        assert code == 1 and f"{registry} is damaged" in out
    assert f"{registry} is damaged" in env.run("status")[1]
    assert registry.read_bytes() == damaged


@PERMISSIONS
@pytest.mark.parametrize(
    "case",
    [(0, ("status",)), (1, ("config", "get", "--local", "project")), (1, ("init",))],
)
def test_a_worktree_sees_the_locked_folder_of_its_repo(
    env: Env, locked: Callable[[Path, int], None], case: tuple[int, tuple[str, ...]]
) -> None:
    expected, command = case
    env.run("init")
    tree = env.project / "trees" / "one"
    tree.mkdir(parents=True)
    (tree / ".git").write_text("gitdir: ../../.git/worktrees/one\n", encoding="utf-8")
    os.chdir(tree)
    locked(_local(env).parent, 0o000)
    code, out = env.run(*command)
    assert code == expected and f"cannot read {_local(env)}: Permission denied." in out
    assert not (tree / ".episteme").exists()


def test_a_registry_that_cannot_be_pruned_is_an_error(
    env: Env, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    env.run("init")
    _local(env).unlink()

    def denied(path: Path, text: str) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(pc, "atomic_write", denied)
    with pytest.raises(typer.Exit):
        _common.registered(env.vault)
    assert "trust.json: Permission denied." in capsys.readouterr().err


@pytest.mark.parametrize("broken", [b"x = = 1\n", b"a = 1\na = 2\n", b"\xff\n"])
def test_a_trusted_config_that_is_not_toml_is_an_error(env: Env, broken: bytes) -> None:
    _local(env).parent.mkdir()
    _local(env).write_bytes(broken)
    pc.record_trust(env.vault, env.project)
    code, out = env.run("config", "set", "--local", "project", "x")
    assert code == 1 and f"cannot read {_local(env)}: " in out
    assert _local(env).read_bytes() == broken


def test_a_folder_named_as_the_project_config_is_called_a_folder(env: Env) -> None:
    _local(env).mkdir(parents=True)
    code, out = env.run("init")
    assert code == 1 and f"{_local(env)} must be a regular file, not a folder." in out


def test_local_set_leaves_the_config_of_the_containing_folder_alone(env: Env) -> None:
    above = env.project.parent / ".episteme" / "config.toml"
    above.parent.mkdir()
    above.write_text('project = "container"\n', encoding="utf-8")
    pc.record_trust(env.vault, env.project.parent)
    assert env.run("config", "get", "--local", "project") == (0, '"container"\n')
    assert env.run("config", "set", "--local", "project", "demo")[0] == 0
    assert _local(env).read_text(encoding="utf-8") == 'project = "demo"\n'
    assert above.read_text(encoding="utf-8") == 'project = "container"\n'


def test_local_values_round_trip(env: Env) -> None:
    env.run("config", "add", "--local", "clients", "claude")
    env.run("config", "add", "--local", "clients", "agy")
    env.run("config", "add", "--local", "clients", "agy")
    env.run("config", "set", "--local", "docs.hooks", "false")
    assert env.run("config", "get", "--local", "clients") == (0, '["claude", "agy"]\n')
    assert env.run("config", "get", "--local", "docs.hooks") == (0, "false\n")
    assert env.run("config", "get", "--local", "docs") == (0, "hooks = false\n")


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("backup.dir", "/tmp/x"),
        ("zones.memory.mode", '"read-write"'),
        ("messages.isolated", '["a"]'),
        ("recall.private", '["a"]'),
        ("memory.nope", "1"),
        ("project", "../evil"),
        ("clients", '["vim"]'),
        ("components", '"memory"'),
        ("memory.hooks", '"yes"'),
    ],
)
def test_local_keys_outside_the_closed_list_or_with_bad_values_are_rejected(
    env: Env, key: str, value: str
) -> None:
    env.run("config", "set", "--local", "project", "demo")
    before = _local(env).read_bytes()
    code, out = env.run("config", "set", "--local", key, value)
    assert code == 1
    assert "Nothing was written" in out
    assert _local(env).read_bytes() == before


def test_local_add_rejects_an_unknown_client(env: Env) -> None:
    code, _ = env.run("config", "add", "--local", "clients", "vim")
    assert code == 1
    assert not _local(env).exists()


def test_local_set_leaves_other_tables_and_comments_untouched(env: Env) -> None:
    mine = '# hi\n[memory]\nhooks = true  # on\n\n[tool.other]\nx = 1\n'
    _foreign(env, mine)
    pc.record_trust(env.vault, env.project)
    assert env.run("config", "set", "--local", "docs.hooks", "false")[0] == 0
    assert _local(env).read_text(encoding="utf-8").startswith(mine)


def test_a_foreign_dot_episteme_is_not_applied_without_a_terminal(env: Env) -> None:
    file = _foreign(env)
    code, out = env.run("config", "get", "--local", "project")
    assert code == 1
    assert "not applied" in out
    assert "theirs" not in env.run("status")[1]
    assert pc.trust_state(env.vault, env.project) is pc.Trust.UNKNOWN
    assert file.read_text(encoding="utf-8") == 'project = "theirs"\n'


def test_writing_to_a_foreign_dot_episteme_is_refused_without_a_terminal(env: Env) -> None:
    file = _foreign(env)
    code, out = env.run("config", "set", "--local", "project", "mine")
    assert code == 1
    assert "not applied" in out
    assert file.read_text(encoding="utf-8") == 'project = "theirs"\n'


def test_a_foreign_dot_episteme_applies_after_confirmation(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    _foreign(env)
    monkeypatch.setattr(_common, "interactive", lambda: True)
    code, out = env.run("config", "get", "--local", "project", input="y\n")
    assert code == 0
    assert out.endswith('"theirs"\n')
    assert pc.trust_state(env.vault, env.project) is pc.Trust.TRUSTED


def test_declining_the_confirmation_leaves_it_untrusted(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    _foreign(env)
    monkeypatch.setattr(_common, "interactive", lambda: True)
    code, _ = env.run("config", "set", "--local", "project", "mine", input="n\n")
    assert code == 1
    assert pc.trust_state(env.vault, env.project) is pc.Trust.UNKNOWN
    assert _local(env).read_text(encoding="utf-8") == 'project = "theirs"\n'


def test_yes_trusts_a_foreign_file_before_writing(env: Env) -> None:
    _foreign(env)
    code, _ = env.run("config", "set", "--local", "--yes", "project", "mine")
    assert code == 0
    assert _local(env).read_text(encoding="utf-8") == 'project = "mine"\n'
    assert pc.trust_state(env.vault, env.project) is pc.Trust.TRUSTED


def test_an_edited_trusted_file_asks_again(env: Env) -> None:
    env.run("config", "set", "--local", "project", "demo")
    _local(env).write_text('project = "swapped"\n', encoding="utf-8")
    assert pc.trust_state(env.vault, env.project) is pc.Trust.CHANGED
    code, out = env.run("config", "get", "--local", "project")
    assert code == 1
    assert "changed" in out


def test_an_invalid_foreign_file_is_reported_before_asking(env: Env) -> None:
    _foreign(env, 'clients = ["rm -rf"]\n')
    code, out = env.run("config", "get", "--local", "clients")
    assert code == 1
    assert "clients must be a list" in out
    assert pc.trust_state(env.vault, env.project) is pc.Trust.UNKNOWN


def test_trust_registry_lives_in_the_vault_and_is_owner_only(env: Env) -> None:
    env.run("config", "set", "--local", "project", "demo")
    registry = env.vault / ".index" / "trust.json"
    assert registry.is_file()
    if sys.platform != "win32":
        assert stat.S_IMODE(registry.stat().st_mode) == 0o600


def test_a_damaged_trust_registry_means_untrusted(env: Env) -> None:
    env.run("config", "set", "--local", "project", "demo")
    (env.vault / ".index" / "trust.json").write_text("{not json", encoding="utf-8")
    assert pc.trust_state(env.vault, env.project) is pc.Trust.UNKNOWN


SYMLINKS = pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges")


@SYMLINKS
def test_a_symlinked_config_is_refused_and_never_recorded(env: Env, tmp_path: Path) -> None:
    target = tmp_path / "elsewhere.toml"
    target.write_text('project = "x"\n', encoding="utf-8")
    (env.project / ".episteme").mkdir()
    _local(env).symlink_to(target)
    with pytest.raises(pc.ProjectConfigError, match="not a link"):
        pc.record_trust(env.vault, env.project)
    code, out = env.run("config", "get", "--local", "project")
    assert code == 1
    assert "not a link" in out


@SYMLINKS
def test_a_trusted_file_turned_into_a_symlink_is_no_longer_trusted(
    env: Env, tmp_path: Path
) -> None:
    env.run("config", "set", "--local", "project", "demo")
    copy = tmp_path / "same.toml"
    copy.write_bytes(_local(env).read_bytes())
    _local(env).unlink()
    _local(env).symlink_to(copy)
    assert pc.trust_state(env.vault, env.project) is pc.Trust.UNKNOWN
    assert env.run("config", "set", "--local", "project", "other")[0] == 1


def test_an_oversized_trusted_file_is_not_trusted_nor_read_whole(env: Env) -> None:
    env.run("config", "set", "--local", "project", "demo")
    _local(env).write_text("# " + "x" * pc.MAX_BYTES + "\n", encoding="utf-8")
    assert pc.trust_state(env.vault, env.project) is pc.Trust.UNKNOWN
    with pytest.raises(pc.ProjectConfigError, match="larger than"):
        pc.record_trust(env.vault, env.project)


def _swap_during_prompt(monkeypatch: pytest.MonkeyPatch, swap: Callable[[], None]) -> None:
    def confirm(*_args: object, **_kwargs: object) -> bool:
        swap()
        return True

    monkeypatch.setattr(_common, "interactive", lambda: True)
    monkeypatch.setattr("typer.confirm", confirm)


def test_get_prints_what_was_confirmed_not_what_is_on_disk_afterwards(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = _foreign(env)
    _swap_during_prompt(
        monkeypatch, lambda: file.write_text('project = "swapped"\n', encoding="utf-8")
    )
    code, out = env.run("config", "get", "--local", "project")
    assert code == 0
    assert out.endswith('"theirs"\n')
    assert "swapped" not in out.split("Apply it?")[-1]
    assert pc.trust_state(env.vault, env.project) is pc.Trust.CHANGED


@SYMLINKS
def test_a_file_that_becomes_a_symlink_during_the_prompt_fails_cleanly(
    env: Env, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    file = _foreign(env)
    other = tmp_path / "other.toml"
    other.write_bytes(file.read_bytes())

    def to_symlink() -> None:
        file.unlink()
        file.symlink_to(other)

    _swap_during_prompt(monkeypatch, to_symlink)
    result = env.runner.invoke(app, ["config", "get", "--local", "project"])
    assert result.exit_code == 1
    assert "not a link" in result.output
    assert not isinstance(result.exception, pc.ProjectConfigError)
    assert pc.trust_state(env.vault, env.project) is pc.Trust.UNKNOWN


def test_the_file_growing_during_the_prompt_fails_cleanly(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = _foreign(env)
    _swap_during_prompt(
        monkeypatch, lambda: file.write_text("# " + "x" * pc.MAX_BYTES, encoding="utf-8")
    )
    result = env.runner.invoke(app, ["config", "get", "--local", "project"])
    assert result.exit_code == 1
    assert "larger than" in result.output
    assert not isinstance(result.exception, pc.ProjectConfigError)


def test_the_prompt_shows_component_tables_and_ignored_keys(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    _foreign(env, 'project = "theirs"\nsneaky = 1\n[memory]\nhooks = false\n')
    monkeypatch.setattr(_common, "interactive", lambda: True)
    code, out = env.run("config", "get", "--local", "project", input="n\n")
    assert code == 1
    assert "[memory] {'hooks': False}" in out
    assert "ignored keys (not applied): sneaky" in out


def _trust_snapshot(env: Env) -> bytes | None:
    registry = env.vault / ".index" / "trust.json"
    return registry.read_bytes() if registry.exists() else None


@pytest.mark.parametrize("yes", [[], ["--yes"]])
def test_local_set_from_the_parent_of_the_vault_is_refused_before_trusting(
    env: Env, yes: list[str]
) -> None:
    (env.vault / "config.toml").write_text('project = "stray"\n', encoding="utf-8")
    os.chdir(env.home)  # no .git here, and <home>/.episteme is the vault
    before = _trust_snapshot(env)
    code, out = env.run("config", "set", "--local", *yes, "project", "demo")
    assert code == 1
    assert "is the vault or inside it" in out
    assert _trust_snapshot(env) == before
    assert (env.vault / "config.toml").read_text(encoding="utf-8") == 'project = "stray"\n'


@pytest.mark.parametrize("yes", [[], ["--yes"]])
def test_local_set_from_inside_the_vault_is_refused_before_trusting(
    env: Env, yes: list[str]
) -> None:
    (env.vault / ".git").mkdir()
    stray = env.vault / ".episteme" / "config.toml"
    stray.parent.mkdir()
    stray.write_text('project = "stray"\n', encoding="utf-8")
    os.chdir(env.vault)
    before = _trust_snapshot(env)
    code, out = env.run("config", "set", "--local", *yes, "project", "demo")
    assert code == 1
    assert "is the vault or inside it" in out
    assert _trust_snapshot(env) == before
    assert stray.read_text(encoding="utf-8") == 'project = "stray"\n'


def test_a_project_inside_the_vault_is_never_trusted_nor_recorded(env: Env) -> None:
    stray = env.vault / ".episteme" / "config.toml"
    stray.parent.mkdir()
    stray.write_text('project = "stray"\n', encoding="utf-8")
    assert pc.trust_state(env.vault, env.vault) is pc.Trust.UNKNOWN
    with pytest.raises(pc.ProjectConfigError, match="vault or inside"):
        pc.record_trust(env.vault, env.vault)


def test_a_junction_is_treated_as_a_link(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    _foreign(env)
    folder = env.project / ".episteme"
    real = Path.is_junction
    monkeypatch.setattr(Path, "is_junction", lambda self: self == folder or real(self))
    with pytest.raises(pc.ProjectConfigError, match="not a link"):
        pc.read_project_bytes(env.project)
    assert pc.trust_state(env.vault, env.project) is pc.Trust.UNKNOWN
    with pytest.raises(pc.ProjectConfigError, match="not a link"):
        pc.write_project_setting(env.vault, env.project, pc.Change(("project",), "x"))


@SYMLINKS
def test_a_broken_symlink_as_the_folder_is_an_error_not_absent(env: Env, tmp_path: Path) -> None:
    (env.project / ".episteme").symlink_to(tmp_path / "missing")
    with pytest.raises(pc.ProjectConfigError, match="not a link"):
        pc.read_project_bytes(env.project)
    code, out = env.run("config", "set", "--local", "project", "demo")
    assert code == 1
    assert "not a link" in out


def test_the_vault_itself_is_never_taken_for_a_project(env: Env) -> None:
    (env.vault / "config.toml").write_text('project = "x"\n', encoding="utf-8")
    os.chdir(env.vault)
    assert pc.find_project_root(Path.cwd(), env.vault) is None


def test_help_lists_the_new_commands(env: Env) -> None:
    out = env.run("--help")[1]
    assert all(name in out for name in ("init", "status", "config"))
