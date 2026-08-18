from __future__ import annotations

import hashlib
import json
import zlib
from pathlib import Path

from streamable_archive.packer import pack_directory


def read_chunk(raw_path: Path, chunk: dict) -> bytes:
    with raw_path.open("rb") as raw_file:
        raw_file.seek(chunk["raw_offset"])
        compressed = raw_file.read(chunk["compressed_size"])
    assert hashlib.sha256(compressed).hexdigest() == chunk["checksum"]
    return zlib.decompress(compressed)


def test_pack_directory_creates_independent_chunks_and_metadata(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    original = (b"chunk-data-" * 300_000) + b"tail"
    (source / "nested").mkdir()
    (source / "nested" / "data.bin").write_bytes(original)
    (source / "empty.txt").write_bytes(b"")

    output_prefix = tmp_path / "artifacts" / "sample"
    result = pack_directory(source, output_prefix, chunk_size=1024)

    raw_path = output_prefix.with_suffix(".raw")
    rawinfo_path = output_prefix.with_suffix(".rawinfo")
    assert raw_path.exists()
    assert rawinfo_path.exists()
    assert result["total_uncompressed_size"] == len(original)

    metadata = json.loads(rawinfo_path.read_text(encoding="utf-8"))
    data_file = next(item for item in metadata["files"] if item["path"] == "nested/data.bin")
    chunks = data_file["chunks"]

    assert len(chunks) == (len(original) + 1023) // 1024
    restored = b"".join(read_chunk(raw_path, chunk) for chunk in chunks)
    assert restored == original
    assert all(chunk["uncompressed_size"] <= 1024 for chunk in chunks)
    assert metadata["total_compressed_size"] == raw_path.stat().st_size


def test_pack_directory_handles_exact_and_remainder_chunk_sizes(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "exact.bin").write_bytes(b"a" * 2048)
    (source / "remainder.bin").write_bytes(b"b" * 2049)

    output_prefix = tmp_path / "sample"
    pack_directory(source, output_prefix, chunk_size=1024)
    metadata = json.loads(output_prefix.with_suffix(".rawinfo").read_text(encoding="utf-8"))

    files = {item["path"]: item for item in metadata["files"]}
    assert [chunk["uncompressed_size"] for chunk in files["exact.bin"]["chunks"]] == [1024, 1024]
    assert [chunk["uncompressed_size"] for chunk in files["remainder.bin"]["chunks"]] == [1024, 1024, 1]


def test_pack_directory_does_not_modify_source_files(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    file_path = source / "file.txt"
    file_path.write_text("unchanged", encoding="utf-8")
    before = file_path.stat().st_mtime_ns

    pack_directory(source, tmp_path / "sample")

    assert file_path.read_text(encoding="utf-8") == "unchanged"
    assert file_path.stat().st_mtime_ns == before
