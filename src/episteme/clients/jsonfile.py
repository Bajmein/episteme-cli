"""Merge a fragment into a client's JSON file and undo it exactly.

``merge`` adds what the fragment has and the document lacks: dicts are merged key by key, lists
get the items they miss, and a scalar that differs is replaced. It returns a ``Record`` (plain
JSON) of what it changed, and ``unmerge`` reverses that record. Nothing else in the document is
touched. A file is written with the indent it already had, so an add followed by a remove gives
back the same bytes for the usual 2- or 4-space (or tab) files.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

from episteme.core.project_config import atomic_write

Record = dict[str, Any]
_MISSING = object()


class Whole(dict):
    """A dict of a fragment that is merged as one value (replaced if different), not key by key."""


class JsonFileError(Exception):
    """The file is not a JSON object, or is a link."""


def empty_record() -> Record:
    return {"added": [], "set": [], "created": []}


def _indent(text: str) -> str | int:
    match = re.search(r"^([ \t]+)\S", text, re.M)
    if match is None:
        return 2
    return match.group(1) if "\t" in match.group(1) else len(match.group(1))


class JsonFile:
    """A JSON object file: ``doc`` is its content, ``save`` writes it back in its own style."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.existed = path.exists()
        self.indent: str | int = 2
        self.final_newline = True
        self.doc: dict[str, Any] = {}
        if self.existed:
            self._load()
        self._before = copy.deepcopy(self.doc)

    def _load(self) -> None:
        if self.path.is_symlink() or not self.path.is_file():
            raise JsonFileError(f"{self.path} must be a regular file.")
        text = self.path.read_text(encoding="utf-8")
        try:
            doc = json.loads(text) if text.strip() else {}
        except ValueError as exc:
            raise JsonFileError(f"{self.path} is not valid JSON: {exc}") from exc
        if not isinstance(doc, dict):
            raise JsonFileError(f"{self.path} is not a JSON object.")
        self.doc, self.indent, self.final_newline = doc, _indent(text), text.endswith("\n")

    def save(self) -> None:
        if self.existed and self.doc == self._before:
            return  # untouched: its bytes stay
        text = json.dumps(self.doc, indent=self.indent, ensure_ascii=False)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(self.path, text + ("\n" if self.final_newline else ""))

    def delete(self) -> None:
        self.path.unlink(missing_ok=True)


def _node(doc: dict[str, Any], path: list[str]) -> Any:
    for key in path:
        if not isinstance(doc, dict) or key not in doc:
            return _MISSING
        doc = doc[key]
    return doc


def merge(
    doc: dict[str, Any], fragment: dict[str, Any], record: Record, path: tuple[str, ...] = ()
) -> None:
    """Merge ``fragment`` into ``doc`` (in place), noting every change in ``record``."""
    for key, value in fragment.items():
        here = [*path, key]
        current = doc.get(key, _MISSING)
        if isinstance(value, Whole):
            if current != value:
                _set(doc, here, value, record)
        elif isinstance(value, dict | list):
            _merge_container(doc, here, value, record)
        elif current != value:
            _set(doc, here, value, record)


def _merge_container(
    doc: dict[str, Any], here: list[str], value: dict | list, record: Record
) -> None:
    """Merge a dict or a list into ``doc[here[-1]]``, creating the empty container if missing."""
    key, path = here[-1], tuple(here[:-1])
    kind = type(value)
    if key not in doc:
        doc[key] = kind()
        record["created"].append(here)
    if not isinstance(doc[key], kind):
        _set(doc, here, value, record)
    elif isinstance(value, dict):
        merge(doc[key], value, record, (*path, key))
    else:
        _merge_list(doc[key], value, here, record)


def _merge_list(current: list, items: list, path: list[str], record: Record) -> None:
    for item in items:
        if item not in current:
            current.append(item)
            record["added"].append({"path": path, "item": item})


def _set(doc: dict, path: list[str], value: Any, record: Record) -> None:
    """Set ``doc[path[-1]]``, noting the value it replaces (if any)."""
    entry: dict[str, Any] = {"path": path, "value": value}
    if (previous := doc.get(path[-1], _MISSING)) is not _MISSING:
        entry["previous"] = previous
    doc[path[-1]] = value
    record["set"].append(entry)


def unmerge(doc: dict[str, Any], record: Record) -> None:
    """Reverse ``record`` on ``doc`` (in place): remove the items it added and restore or
    delete the scalars it set."""
    for entry in reversed(record["added"]):
        items = _node(doc, entry["path"])
        if isinstance(items, list) and entry["item"] in items:
            items.remove(entry["item"])
    for entry in record["set"]:
        _unset(doc, entry)


def prune(doc: dict[str, Any], created: list[list[str]]) -> None:
    """Drop the containers that were created (``record["created"]``) once they are empty."""
    for path in reversed(created):
        parent = _node(doc, path[:-1])
        if isinstance(parent, dict) and parent.get(path[-1]) in ({}, []):
            del parent[path[-1]]


def _unset(doc: dict[str, Any], entry: dict[str, Any]) -> None:
    parent = _node(doc, entry["path"][:-1])
    key = entry["path"][-1]
    if not isinstance(parent, dict) or parent.get(key, _MISSING) != entry["value"]:
        return  # the person changed it since: leave it
    if "previous" in entry:
        parent[key] = entry["previous"]
    else:
        del parent[key]
