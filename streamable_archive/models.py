from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ChunkRecord:
    index: int
    file_path: str
    file_offset: int
    uncompressed_size: int
    raw_offset: int
    compressed_size: int
    checksum: str
