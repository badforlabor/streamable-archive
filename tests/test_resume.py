from __future__ import annotations

import json
from pathlib import Path

import pytest

from streamable_archive.downloader import fetch_archive
from streamable_archive.http_client import fetch_url
from streamable_archive.packer import pack_directory


def test_fetch_archive_resumes_after_failed_chunk(monkeypatch, tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "data.bin").write_bytes(b"resume-me-" * 100)
    prefix = tmp_path / "archive"
    pack_directory(source, prefix, chunk_size=32)

    rawinfo_bytes = prefix.with_suffix(".rawinfo").read_bytes()
    raw_bytes = prefix.with_suffix(".raw").read_bytes()
    chunks = json.loads(rawinfo_bytes)["files"][0]["chunks"]
    first_chunk_start = chunks[0]["raw_offset"]
    second_chunk_start = chunks[1]["raw_offset"]
    calls: list[int] = []
    failed_once = False

    def fake_fetch_url(url: str, timeout: float) -> bytes:
        assert url.endswith("archive.rawinfo")
        return rawinfo_bytes

    def fake_fetch_range(url: str, start: int, length: int, timeout: float) -> bytes:
        nonlocal failed_once
        calls.append(start)
        if start == second_chunk_start and not failed_once:
            failed_once = True
            raise OSError("simulated network failure")
        return raw_bytes[start : start + length]

    monkeypatch.setattr("streamable_archive.downloader.fetch_url", fake_fetch_url)
    monkeypatch.setattr("streamable_archive.downloader.fetch_range", fake_fetch_range)

    target = tmp_path / "target"
    with pytest.raises(OSError, match="simulated"):
        fetch_archive("http://host/archive.rawinfo", target, retries=0, timeout=1)

    first_run_calls = len(calls)
    fetch_archive("http://host/archive.rawinfo", target, retries=0, timeout=1)

    assert (target / "data.bin").read_bytes() == (source / "data.bin").read_bytes()
    assert len(calls) > first_run_calls
    assert calls[first_run_calls] != first_chunk_start
    assert first_chunk_start in calls[:first_run_calls]
    assert not (target / ".streamable-archive-progress.json").exists()
