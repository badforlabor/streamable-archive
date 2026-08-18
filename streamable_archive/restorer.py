from __future__ import annotations

import hashlib
import os
import zlib
from pathlib import Path
from typing import Any

from .metadata import read_rawinfo


def safe_relative_path(path: str) -> Path:
    normalized = path.replace("\\", "/")
    candidate = Path(normalized)
    if candidate.is_absolute() or ".." in candidate.parts or not normalized:
        raise ValueError(f"unsafe archive path: {path}")
    return candidate


def decompress_chunk(compressed: bytes, chunk: dict[str, Any]) -> bytes:
    checksum = hashlib.sha256(compressed).hexdigest()
    if checksum != chunk["checksum"]:
        raise ValueError(f"chunk {chunk['index']} checksum mismatch")
    try:
        data = zlib.decompress(compressed)
    except zlib.error as exc:
        raise ValueError(f"chunk {chunk['index']} cannot be decompressed") from exc
    if len(data) != chunk["uncompressed_size"]:
        raise ValueError(f"chunk {chunk['index']} size mismatch")
    return data


def _read_chunk(raw_file, chunk: dict[str, Any]) -> bytes:
    raw_file.seek(chunk["raw_offset"])
    compressed = raw_file.read(chunk["compressed_size"])
    if len(compressed) != chunk["compressed_size"]:
        raise ValueError(f"chunk {chunk['index']} has incomplete data")
    return decompress_chunk(compressed, chunk)


def validate_metadata_ranges(metadata: dict[str, Any], raw_size: int) -> None:
    all_chunks = []
    for file_metadata in metadata["files"]:
        file_size = file_metadata["size"]
        covered = 0
        for chunk in file_metadata["chunks"]:
            if chunk["file_offset"] != covered:
                raise ValueError(f"file chunks are not contiguous: {file_metadata['path']}")
            if chunk["uncompressed_size"] <= 0:
                raise ValueError(f"invalid uncompressed size in chunk {chunk['index']}")
            covered += chunk["uncompressed_size"]
            raw_end = chunk["raw_offset"] + chunk["compressed_size"]
            if chunk["raw_offset"] < 0 or raw_end > raw_size:
                raise ValueError(f"chunk {chunk['index']} is outside raw file")
            all_chunks.append(chunk)
        if covered != file_size:
            raise ValueError(f"file size mismatch: {file_metadata['path']}")
    all_chunks.sort(key=lambda item: item["raw_offset"])
    expected_offset = 0
    for chunk in all_chunks:
        if chunk["raw_offset"] != expected_offset:
            raise ValueError(f"raw chunks are not contiguous at chunk {chunk['index']}")
        expected_offset += chunk["compressed_size"]
    if expected_offset != raw_size:
        raise ValueError("raw size does not match metadata")


def prepare_target(
    metadata: dict[str, Any],
    target_dir: Path,
    preserve_existing: bool = False,
) -> list[tuple[dict[str, Any], Path]]:
    safe_files = [(item, safe_relative_path(item["path"])) for item in metadata["files"]]
    safe_directories = [safe_relative_path(item["path"]) for item in metadata["directories"]]
    for relative in safe_directories:
        (target_dir / relative).mkdir(parents=True, exist_ok=True)
    for file_metadata, relative in safe_files:
        destination = target_dir / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not preserve_existing or not destination.exists():
            with destination.open("wb") as output_file:
                output_file.truncate(file_metadata["size"])
    return safe_files


def restore_from_local(raw_path: Path, rawinfo_path: Path, target_dir: Path) -> None:
    metadata = read_rawinfo(rawinfo_path)
    raw_path = Path(raw_path)
    target_dir = Path(target_dir)
    if not raw_path.is_file():
        raise ValueError(f"raw file does not exist: {raw_path}")
    validate_metadata_ranges(metadata, raw_path.stat().st_size)
    safe_files = prepare_target(metadata, target_dir)
    try:
        with raw_path.open("rb") as raw_file:
            for file_metadata, relative in safe_files:
                destination = target_dir / relative
                with destination.open("r+b") as output_file:
                    for chunk in file_metadata["chunks"]:
                        data = _read_chunk(raw_file, chunk)
                        output_file.seek(chunk["file_offset"])
                        output_file.write(data)
                    output_file.flush()
                    os.fsync(output_file.fileno())
    except Exception:
        for _, relative in safe_files:
            (target_dir / relative).unlink(missing_ok=True)
        raise
