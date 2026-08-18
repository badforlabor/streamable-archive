from pathlib import Path

import pytest

from streamable_archive.errors import MetadataError
from streamable_archive.metadata import read_rawinfo, validate_metadata, write_rawinfo


def valid_metadata() -> dict:
    return {
        "format": "streamable-archive",
        "format_version": 1,
        "chunk_size": 1024 * 1024,
        "compression": {"algorithm": "zlib", "level": 6},
        "checksum": {"algorithm": "sha256", "scope": "compressed_chunk"},
        "total_files": 0,
        "total_directories": 0,
        "total_uncompressed_size": 0,
        "total_compressed_size": 0,
        "files": [],
        "directories": [],
    }


def test_rawinfo_round_trip_preserves_metadata(tmp_path: Path) -> None:
    path = tmp_path / "sample.rawinfo"
    metadata = valid_metadata()

    write_rawinfo(path, metadata)

    assert read_rawinfo(path) == metadata


def test_validate_metadata_rejects_unsupported_format() -> None:
    metadata = valid_metadata()
    metadata["format"] = "zip"

    with pytest.raises(MetadataError, match="format"):
        validate_metadata(metadata)


def test_validate_metadata_rejects_negative_chunk_size() -> None:
    metadata = valid_metadata()
    metadata["chunk_size"] = -1

    with pytest.raises(MetadataError, match="chunk_size"):
        validate_metadata(metadata)


def test_validate_metadata_requires_compressed_chunk_checksum() -> None:
    metadata = valid_metadata()
    metadata["checksum"] = {"algorithm": "sha256", "scope": "file"}

    with pytest.raises(MetadataError, match="checksum"):
        validate_metadata(metadata)
