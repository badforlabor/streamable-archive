from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any


def estimate_required_space(metadata: dict[str, Any], safety_margin: int = 0) -> int:
    total = metadata["total_uncompressed_size"]
    chunk_size = metadata["chunk_size"]
    if total < 0 or chunk_size <= 0 or safety_margin < 0:
        raise ValueError("metadata sizes and safety margin must be non-negative")
    return total + chunk_size + safety_margin


def check_disk_space(target_dir: Path, required_bytes: int) -> None:
    if required_bytes < 0:
        raise ValueError("required_bytes must be non-negative")
    target_dir = Path(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    available = shutil.disk_usage(target_dir)[2]
    if available < required_bytes:
        raise OSError(
            f"insufficient disk space: required={required_bytes} bytes, available={available} bytes"
        )
