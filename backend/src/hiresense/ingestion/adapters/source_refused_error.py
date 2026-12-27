from __future__ import annotations


class SourceRefusedError(Exception):
    """A job board turned our requests away, so asking again soon is pointless."""
