"""``StartupError``, apart from ``errors`` so raising it never imports ``mcp`` (D11)."""

from __future__ import annotations


class StartupError(Exception):
    """The server cannot start; the message is printed to stderr."""
