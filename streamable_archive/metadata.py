from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .errors import MetadataError

_REQUIRED_FIELDS = {
    "format",
    "format_version",
    "chunk_size",
    "compression",
    "checksum",
    "total_files",
    "total_directories",
    "total_uncompressed_size",
    "total_compressed_size",
    "files",
    "directories",
}


def validate_metadata(metadata: dict[str, Any]) -> None:
    if not isinstance(metadata, dict):
        raise MetadataError("metadata must be an object")

    missing = _REQUIRED_FIELDS - metadata.keys()
    if missing:
        raise MetadataError(f"missing metadata fields: {', '.join(sorted(missing))}")
    if metadata["format"] != "streamable-archive":
        raise MetadataError("format must be 'streamable-archive'")
    if metadata["format_version"] != 1:
        raise MetadataError("format_version must be 1")

    for field in (
        "chunk_size",
        "total_files",
        "total_directories",
        "total_uncompressed_size",
        "total_compressed_size",
    ):
        value = metadata[field]
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise MetadataError(f"{field} must be a non-negative integer")

    compression = metadata["compression"]
    if not isinstance(compression, dict) or compression.get("algorithm") != "zlib":
        raise MetadataError("compression.algorithm must be 'zlib'")

    checksum = metadata["checksum"]
    if not isinstance(checksum, dict):
        raise MetadataError("checksum must be an object")
    if checksum.get("algorithm") != "sha256":
        raise MetadataError("checksum.algorithm must be 'sha256'")
    if checksum.get("scope") != "compressed_chunk":
        raise MetadataError("checksum.scope must be 'compressed_chunk'")

    if not isinstance(metadata["files"], list):
        raise MetadataError("files must be an array")
    if not isinstance(metadata["directories"], list):
        raise MetadataError("directories must be an array")


def write_rawinfo(path: Path, metadata: dict[str, Any]) -> None:
    validate_metadata(metadata)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def read_rawinfo(path: Path) -> dict[str, Any]:
    try:
        metadata = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MetadataError(f"unable to read rawinfo: {path}") from exc
    validate_metadata(metadata)
    return metadata
