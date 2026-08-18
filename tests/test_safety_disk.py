from __future__ import annotations

from pathlib import Path

import pytest

from streamable_archive.disk import check_disk_space, estimate_required_space
from streamable_archive.restorer import safe_relative_path, validate_metadata_ranges


def test_safe_relative_path_rejects_traversal_and_absolute_paths() -> None:
    with pytest.raises(ValueError, match="unsafe"):
        safe_relative_path("../outside.txt")
    with pytest.raises(ValueError, match="unsafe"):
        safe_relative_path("C:/outside.txt")


def test_validate_metadata_ranges_rejects_overlapping_raw_chunks() -> None:
    metadata = {
        "files": [
            {
                "path": "data.bin",
                "size": 2,
                "chunks": [
                    {
                        "index": 0,
                        "file_offset": 0,
                        "uncompressed_size": 1,
                        "raw_offset": 0,
                        "compressed_size": 2,
                        "checksum": "x",
                    },
                    {
                        "index": 1,
                        "file_offset": 1,
                        "uncompressed_size": 1,
                        "raw_offset": 1,
                        "compressed_size": 2,
                        "checksum": "y",
                    },
                ],
            }
        ]
    }

    with pytest.raises(ValueError, match="contiguous"):
        validate_metadata_ranges(metadata, raw_size=3)


def test_estimate_required_space_includes_output_and_buffer() -> None:
    metadata = {
        "total_uncompressed_size": 100,
        "chunk_size": 16,
    }

    assert estimate_required_space(metadata, safety_margin=50) == 166


def test_check_disk_space_rejects_insufficient_space(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("streamable_archive.disk.shutil.disk_usage", lambda _: (0, 10, 90))

    with pytest.raises(OSError, match="insufficient disk space"):
        check_disk_space(tmp_path, required_bytes=100)
