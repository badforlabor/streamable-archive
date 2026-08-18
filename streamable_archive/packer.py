from __future__ import annotations

import hashlib
import os
import tempfile
import zlib
from pathlib import Path
from typing import Any

from .metadata import write_rawinfo


def _relative_path(path: Path, source_dir: Path) -> str:
    return path.relative_to(source_dir).as_posix()


def _metadata_template(chunk_size: int, compression_level: int) -> dict[str, Any]:
    return {
        "format": "streamable-archive",
        "format_version": 1,
        "chunk_size": chunk_size,
        "compression": {"algorithm": "zlib", "level": compression_level},
        "checksum": {"algorithm": "sha256", "scope": "compressed_chunk"},
        "total_files": 0,
        "total_directories": 0,
        "total_uncompressed_size": 0,
        "total_compressed_size": 0,
        "files": [],
        "directories": [],
    }


def _iter_entries(source_dir: Path) -> tuple[list[Path], list[Path]]:
    directories: list[Path] = []
    files: list[Path] = []
    for path in sorted(source_dir.rglob("*"), key=lambda item: item.relative_to(source_dir).as_posix()):
        if path.is_symlink():
            raise ValueError(f"symbolic links are not supported: {path}")
        if path.is_dir():
            directories.append(path)
        elif path.is_file():
            files.append(path)
        else:
            raise ValueError(f"unsupported filesystem entry: {path}")
    return directories, files


def _atomic_replace(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    os.replace(source, destination)


def pack_directory(
    source_dir: Path,
    output_prefix: Path,
    chunk_size: int = 1024 * 1024,
    compression_level: int = 6,
) -> dict[str, Any]:
    source_dir = source_dir.resolve()
    output_prefix = Path(output_prefix)
    if not source_dir.is_dir():
        raise ValueError(f"source directory does not exist: {source_dir}")
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if not 0 <= compression_level <= 9:
        raise ValueError("compression_level must be between 0 and 9")

    directories, files = _iter_entries(source_dir)
    metadata = _metadata_template(chunk_size, compression_level)
    metadata["total_files"] = len(files)
    metadata["total_directories"] = len(directories)
    metadata["directories"] = [{"path": _relative_path(path, source_dir)} for path in directories]

    output_prefix.parent.mkdir(parents=True, exist_ok=True)
    raw_path = output_prefix.with_suffix(".raw")
    rawinfo_path = output_prefix.with_suffix(".rawinfo")
    raw_fd, raw_temp_name = tempfile.mkstemp(
        prefix=f"{raw_path.name}.", suffix=".tmp", dir=raw_path.parent
    )
    rawinfo_fd, rawinfo_temp_name = tempfile.mkstemp(
        prefix=f"{rawinfo_path.name}.", suffix=".tmp", dir=rawinfo_path.parent
    )
    os.close(raw_fd)
    os.close(rawinfo_fd)
    raw_temp = Path(raw_temp_name)
    rawinfo_temp = Path(rawinfo_temp_name)

    try:
        chunk_index = 0
        with raw_temp.open("wb") as raw_file:
            for file_path in files:
                relative_path = _relative_path(file_path, source_dir)
                file_stat = file_path.stat()
                file_metadata: dict[str, Any] = {
                    "path": relative_path,
                    "type": "file",
                    "size": file_stat.st_size,
                    "modified_time": file_stat.st_mtime,
                    "chunks": [],
                }
                file_offset = 0
                with file_path.open("rb") as source_file:
                    while True:
                        data = source_file.read(chunk_size)
                        if not data:
                            break
                        compressed = zlib.compress(data, compression_level)
                        raw_offset = raw_file.tell()
                        raw_file.write(compressed)
                        chunk = {
                            "index": chunk_index,
                            "file_offset": file_offset,
                            "uncompressed_size": len(data),
                            "raw_offset": raw_offset,
                            "compressed_size": len(compressed),
                            "checksum": hashlib.sha256(compressed).hexdigest(),
                        }
                        file_metadata["chunks"].append(chunk)
                        chunk_index += 1
                        file_offset += len(data)
                        metadata["total_uncompressed_size"] += len(data)
                        metadata["total_compressed_size"] += len(compressed)
                metadata["files"].append(file_metadata)

        write_rawinfo(rawinfo_temp, metadata)
        _atomic_replace(raw_temp, raw_path)
        _atomic_replace(rawinfo_temp, rawinfo_path)
    except Exception:
        raw_temp.unlink(missing_ok=True)
        rawinfo_temp.unlink(missing_ok=True)
        raise

    return metadata
