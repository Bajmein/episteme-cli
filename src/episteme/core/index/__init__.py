"""SQLite index: FTS5, links, tags, properties and incremental reindexing by mtime."""

from __future__ import annotations

from episteme.core.index.store import (
    ALL_ZONES,
    DEFAULT_DB,
    NO_DOCS,
    NOTE_MAX_BYTES,
    ONLY_DOCS,
    Hit,
    Index,
    serves,
)
from episteme.core.index.text import STOPWORDS_ES, locate, normalize_tag, query_terms
from episteme.core.index.text import _term_regex as _term_regex
from episteme.core.index.values import as_date, as_int, is_past, jsonable, to_json

__all__ = [
    "ALL_ZONES",
    "DEFAULT_DB",
    "NOTE_MAX_BYTES",
    "NO_DOCS",
    "ONLY_DOCS",
    "STOPWORDS_ES",
    "Hit",
    "Index",
    "_term_regex",
    "as_date",
    "as_int",
    "is_past",
    "jsonable",
    "locate",
    "normalize_tag",
    "query_terms",
    "serves",
    "to_json",
]
