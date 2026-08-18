from __future__ import annotations

import hashlib
import os
from pathlib import Path

from .disk import check_disk_space, estimate_required_space
from .http_client import derive_raw_url, fetch_range, fetch_url
from .metadata import read_rawinfo
from .progress import ProgressState, load_progress, save_progress
from .restorer import decompress_chunk, prepare_target, validate_metadata_ranges
from .retry import retry_with_backoff


def _progress_path(target_dir: Path) -> Path:
    return target_dir / ".streamable-archive-progress.json"


def fetch_archive(
    rawinfo_url: str,
    target_dir: Path,
    retries: int = 1,
    timeout: float = 30.0,
    resume: bool = True,
) -> None:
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
    try:
        for file_metadata, relative in safe_files:
            destination = target_dir / relative
            with destination.open("r+b") as output_file:
                for chunk in file_metadata["chunks"]:
                    chunk_key = str(chunk["index"])
                    if state.chunk_states.get(chunk_key) == "extracted":
                        continue
                    state.chunk_states[chunk_key] = "downloading"
                    save_progress(progress_path, state)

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
                    state.chunk_states[chunk_key] = "verified"
                    data = decompress_chunk(compressed, chunk)
                    output_file.seek(chunk["file_offset"])
                    output_file.write(data)
                    output_file.flush()
                    os.fsync(output_file.fileno())
                    state.chunk_states[chunk_key] = "extracted"
                    save_progress(progress_path, state)
    except Exception:
        save_progress(progress_path, state)
        raise

    progress_path.unlink(missing_ok=True)
