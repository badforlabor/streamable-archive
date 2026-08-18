from __future__ import annotations

from pathlib import Path

import pytest

from streamable_archive.progress import ProgressState, load_progress, save_progress
from streamable_archive.retry import retry_with_backoff


def test_retry_with_backoff_retries_until_success() -> None:
    attempts = 0

    def operation() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise OSError("temporary")
        return "ok"

    assert retry_with_backoff(operation, retries=3, base_delay=0) == "ok"
    assert attempts == 3


def test_retry_with_backoff_raises_after_max_attempts() -> None:
    attempts = 0

    def operation() -> None:
        nonlocal attempts
        attempts += 1
        raise OSError("permanent")

    with pytest.raises(OSError, match="permanent"):
        retry_with_backoff(operation, retries=2, base_delay=0)
    assert attempts == 3


def test_progress_round_trip_is_atomic(tmp_path: Path) -> None:
    path = tmp_path / "progress.json"
    state = ProgressState(
        rawinfo_url="http://host/archive.rawinfo",
        raw_url="http://host/archive.raw",
        metadata_checksum="abc",
        format_version=1,
        target_dir=str(tmp_path / "target"),
        chunk_states={"0": "extracted", "1": "pending"},
    )

    save_progress(path, state)

    assert load_progress(path) == state
    assert not list(tmp_path.glob("progress.json.*.tmp"))


def test_progress_rejects_malformed_json(tmp_path: Path) -> None:
    path = tmp_path / "progress.json"
    path.write_text("not-json", encoding="utf-8")

    with pytest.raises(ValueError, match="progress"):
        load_progress(path)
