from __future__ import annotations


class StreamableArchiveError(Exception):
    """Base exception for expected Streamable Archive errors."""


class MetadataError(StreamableArchiveError, ValueError):
    """Raised when rawinfo metadata is invalid."""
