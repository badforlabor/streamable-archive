from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ProgressState:
    rawinfo_url: str
    raw_url: str
    metadata_checksum: str
    format_version: int
    target_dir: str
    chunk_states: dict[str, str]


def save_progress(path: Path, state: ProgressState) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f"{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as temporary:
            json.dump(asdict(state), temporary, ensure_ascii=False, indent=2)
            temporary.write("\n")
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_name, path)
    except Exception:
        Path(temporary_name).unlink(missing_ok=True)
        raise


def load_progress(path: Path) -> ProgressState | None:
    path = Path(path)
    if not path.exists():
        return None
    try:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return ProgressState(
            rawinfo_url=data["rawinfo_url"],
            raw_url=data["raw_url"],
            metadata_checksum=data["metadata_checksum"],
            format_version=data["format_version"],
            target_dir=data["target_dir"],
            chunk_states={str(key): value for key, value in data["chunk_states"].items()},
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise ValueError(f"invalid progress file: {path}") from exc
