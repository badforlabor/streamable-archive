from __future__ import annotations

import hashlib
import os
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any

from .disk import check_disk_space, estimate_required_space
from .http_client import derive_raw_url, fetch_range, fetch_url
from .metadata import read_rawinfo
from .progress import ProgressState, load_progress, save_progress
from .restorer import decompress_chunk, prepare_target, validate_metadata_ranges
from .retry import retry_with_backoff


def _progress_path(target_dir: Path) -> Path:
    return target_dir / ".streamable-archive-progress.json"


def _download_and_decompress(
    raw_url: str,
    chunk: dict[str, Any],
    retries: int,
    timeout: float,
) -> bytes:
    compressed = retry_with_backoff(
        lambda: fetch_range(
            raw_url,
            chunk["raw_offset"],
            chunk["compressed_size"],
            timeout,
        ),
        retries=retries,
        base_delay=1.0,
    )
    return decompress_chunk(compressed, chunk)


def _write_chunk(
    output_file,
    chunk: dict[str, Any],
    data: bytes,
    sync: bool,
) -> None:
    output_file.seek(chunk["file_offset"])
    output_file.write(data)
    output_file.flush()
    if sync:
        os.fsync(output_file.fileno())


def fetch_archive(
    rawinfo_url: str,
    target_dir: Path,
    retries: int = 1,
    timeout: float = 30.0,
    resume: bool = True,
    download_workers: int = 4,
    max_in_flight: int | None = None,
    sync_every: int = 32,
) -> None:
    if download_workers <= 0:
        raise ValueError("download_workers must be positive")
    if max_in_flight is None:
        max_in_flight = download_workers * 2
    if max_in_flight <= 0:
        raise ValueError("max_in_flight must be positive")
    if sync_every <= 0:
        raise ValueError("sync_every must be positive")

    target_dir = Path(target_dir)
    rawinfo_bytes = fetch_url(rawinfo_url, timeout)
    rawinfo_checksum = hashlib.sha256(rawinfo_bytes).hexdigest()
    raw_url = derive_raw_url(rawinfo_url)
    rawinfo_path = target_dir / ".streamable_archive.rawinfo.tmp"
    target_dir.mkdir(parents=True, exist_ok=True)
    rawinfo_path.write_bytes(rawinfo_bytes)
    try:
        metadata = read_rawinfo(rawinfo_path)
    finally:
        rawinfo_path.unlink(missing_ok=True)

    progress_path = _progress_path(target_dir)
    state = load_progress(progress_path) if resume else None
    if state is not None:
        if (
            state.rawinfo_url != rawinfo_url
            or state.raw_url != raw_url
            or state.metadata_checksum != rawinfo_checksum
            or state.format_version != metadata["format_version"]
            or Path(state.target_dir).resolve() != target_dir.resolve()
        ):
            raise ValueError("progress file does not match this download task")
    else:
        state = ProgressState(
            rawinfo_url=rawinfo_url,
            raw_url=raw_url,
            metadata_checksum=rawinfo_checksum,
            format_version=metadata["format_version"],
            target_dir=str(target_dir.resolve()),
            chunk_states={},
        )

    raw_size = sum(
        chunk["compressed_size"]
        for file_metadata in metadata["files"]
        for chunk in file_metadata["chunks"]
    )
    validate_metadata_ranges(metadata, raw_size)
    check_disk_space(
        target_dir,
        estimate_required_space(metadata, safety_margin=0),
    )
    safe_files = prepare_target(metadata, target_dir, preserve_existing=resume)
    pending: list[tuple[Path, dict[str, Any]]] = []
    for file_metadata, relative in safe_files:
        destination = target_dir / relative
        for chunk in file_metadata["chunks"]:
            if state.chunk_states.get(str(chunk["index"])) != "extracted":
                pending.append((destination, chunk))

    futures: dict[int, Future[bytes]] = {}
    next_to_submit = 0
    next_to_write = 0
    chunks_since_sync = 0
    executor = ThreadPoolExecutor(max_workers=download_workers)
    try:
        while next_to_write < len(pending):
            while (
                next_to_submit < len(pending)
                and len(futures) < max_in_flight
            ):
                _, chunk = pending[next_to_submit]
                chunk_key = str(chunk["index"])
                state.chunk_states[chunk_key] = "downloading"
                future = executor.submit(
                    _download_and_decompress,
                    raw_url,
                    chunk,
                    retries,
                    timeout,
                )
                futures[next_to_submit] = future
                next_to_submit += 1
            destination, chunk = pending[next_to_write]
            data = futures.pop(next_to_write).result()
            chunk_key = str(chunk["index"])
            state.chunk_states[chunk_key] = "verified"
            chunks_since_sync += 1
            should_sync = chunks_since_sync >= sync_every
            with destination.open("r+b") as output_file:
                _write_chunk(output_file, chunk, data, sync=should_sync)
            if should_sync:
                chunks_since_sync = 0
            state.chunk_states[chunk_key] = "extracted"
            save_progress(progress_path, state)
            next_to_write += 1
    except Exception:
        for future in futures.values():
            future.cancel()
        save_progress(progress_path, state)
        raise
    finally:
        executor.shutdown(wait=True, cancel_futures=True)

    progress_path.unlink(missing_ok=True)
