"""``Vault`` writes: recall groups, zone removal, exclusive creation, the lock and removal."""

from __future__ import annotations

from pathlib import Path

import pytest

from episteme.core.errors import EpistemeError
from episteme.core.vault import CONFIG_FILE, Vault


def test_recall_groups_are_written_and_the_rest_of_the_file_is_kept(vault: Path) -> None:
    v = Vault(vault)

    recall = v.update_recall_groups(lambda _: [["a", "b"]])

    assert [list(g) for g in recall.groups] == [["a", "b"]]
    assert '[zones."plans"]' in (vault / CONFIG_FILE).read_text("utf-8")
    assert Vault(vault).config.recall.groups == recall.groups


def test_no_groups_drops_the_key(vault: Path) -> None:
    v = Vault(vault)
    v.update_recall_groups(lambda _: [["a", "b"]])

    recall = v.update_recall_groups(lambda _: [])

    assert not recall.groups
    assert "groups" not in (vault / CONFIG_FILE).read_text("utf-8")


def test_a_zone_is_removed_from_the_text_and_then_written(vault: Path) -> None:
    v = Vault(vault)

    with v.write_lock():
        text = v.zone_removed_text("plans")
        v.write_zones(text)

    assert "plans" not in (vault / CONFIG_FILE).read_text("utf-8")
    assert "plans" not in {z.path for z in Vault(vault).config.zones}


def test_removing_a_zone_that_is_gone_says_to_restart(vault: Path) -> None:
    with pytest.raises(EpistemeError, match="restart the server"):
        Vault(vault).zone_removed_text("nope")


def test_create_exclusive_refuses_an_existing_file(vault: Path) -> None:
    v = Vault(vault)

    assert v.create_exclusive("plans/new.md", "one") is True
    assert v.create_exclusive("plans/new.md", "two") is False
    assert (vault / "plans" / "new.md").read_text("utf-8") == "one"


def test_remove_deletes_the_file(vault: Path) -> None:
    v = Vault(vault)
    v.write_atomic("plans/gone.md", "x")

    v.remove("plans/gone.md")

    assert not (vault / "plans" / "gone.md").exists()


def test_the_write_lock_makes_its_file_under_index(vault: Path) -> None:
    with Vault(vault).write_lock():
        assert (vault / ".index" / "write.lock").exists()
