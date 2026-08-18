from __future__ import annotations

import json
from pathlib import Path

import pytest

from streamable_archive.packer import pack_directory
from streamable_archive.restorer import restore_from_local


def make_source(root: Path) -> dict[str, bytes]:
    files = {
        "nested/data.bin": (b"0123456789" * 1_100),
        "empty.txt": b"",
        "unicode/文件.txt": "跨平台内容".encode("utf-8"),
    }
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return files


def test_restore_from_local_rebuilds_directory_byte_for_byte(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    expected = make_source(source)
    prefix = tmp_path / "archive"
    pack_directory(source, prefix, chunk_size=128)

    target = tmp_path / "restored"
    restore_from_local(prefix.with_suffix(".raw"), prefix.with_suffix(".rawinfo"), target)

    for relative, content in expected.items():
        assert (target / relative).read_bytes() == content


def test_restore_rejects_corrupted_chunk_before_writing(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "data.bin").write_bytes(b"important data" * 100)
    prefix = tmp_path / "archive"
    pack_directory(source, prefix, chunk_size=32)

    metadata_path = prefix.with_suffix(".rawinfo")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["files"][0]["chunks"][0]["checksum"] = "0" * 64
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

    with pytest.raises(ValueError, match="checksum"):
        restore_from_local(prefix.with_suffix(".raw"), metadata_path, tmp_path / "restored")

    assert not (tmp_path / "restored" / "data.bin").exists()
