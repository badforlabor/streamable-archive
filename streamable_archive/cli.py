from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from .downloader import fetch_archive
from .packer import pack_directory


def _target_has_content(target_dir: Path) -> bool:
    if not target_dir.exists():
        return False
    if not target_dir.is_dir():
        raise ValueError(f"target path is not a directory: {target_dir}")
    return any(target_dir.iterdir())


def _confirm_delete_target(target_dir: Path, delete_existing: bool) -> bool:
    if not _target_has_content(target_dir):
        return False
    if delete_existing:
        confirmed = True
    else:
        try:
            answer = input(
                f"Target directory '{target_dir}' is not empty. "
                "Delete all existing contents? [y/N]: "
            )
        except EOFError:
            answer = ""
        confirmed = answer.strip().lower() in {"y", "yes"}
    if not confirmed:
        return False
    if not target_dir.is_dir():
        raise ValueError(f"target path is not a directory: {target_dir}")
    for child in target_dir.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()
    return True


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="streamable-archive",
        description="Streamable chunked compression and HTTP range downloader.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    pack_parser = subparsers.add_parser("pack", help="pack a source directory")
    pack_parser.add_argument("source_dir", type=Path)
    pack_parser.add_argument(
        "-o",
        "--output-prefix",
        dest="output_prefix",
        metavar="output_prefix",
        type=Path,
        required=True,
    )
    pack_parser.add_argument("--chunk-size", type=int, default=1024 * 1024)
    pack_parser.add_argument("--compression-level", type=int, default=6)

    fetch_parser = subparsers.add_parser("fetch", help="download and restore an archive")
    fetch_parser.add_argument("rawinfo_url")
    fetch_parser.add_argument("-o", "--target-dir", type=Path, required=True)
    fetch_parser.add_argument("--retries", type=int, default=5)
    fetch_parser.add_argument("--timeout", type=float, default=30.0)
    fetch_parser.add_argument("--resume", action=argparse.BooleanOptionalAction, default=True)
    fetch_parser.add_argument(
        "--delete-existing",
        action="store_true",
        help="delete all existing target contents without prompting",
    )
    fetch_parser.add_argument(
        "--download-workers",
        type=int,
        default=4,
        help="number of concurrent download/decompression workers",
    )
    fetch_parser.add_argument(
        "--max-in-flight",
        type=int,
        default=None,
        help="maximum downloaded/decompressed chunks held before writing",
    )
    fetch_parser.add_argument(
        "--sync-every",
        type=int,
        default=32,
        help="fsync after this many written chunks",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "pack":
        try:
            metadata = pack_directory(
                args.source_dir,
                args.output_prefix,
                chunk_size=args.chunk_size,
                compression_level=args.compression_level,
            )
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        raw_path = args.output_prefix.with_suffix(".raw")
        rawinfo_path = args.output_prefix.with_suffix(".rawinfo")
        print(f"raw: {raw_path}")
        print(f"rawinfo: {rawinfo_path}")
        print(f"files: {metadata['total_files']}")
        print(f"directories: {metadata['total_directories']}")
        print(f"uncompressed_bytes: {metadata['total_uncompressed_size']}")
        print(f"compressed_bytes: {metadata['total_compressed_size']}")
        return 0
    if args.command == "fetch":
        try:
            deleted_existing = _confirm_delete_target(args.target_dir, args.delete_existing)
            fetch_archive(
                args.rawinfo_url,
                args.target_dir,
                retries=args.retries,
                timeout=args.timeout,
                resume=args.resume and not deleted_existing,
                download_workers=args.download_workers,
                max_in_flight=args.max_in_flight,
                sync_every=args.sync_every,
            )
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        print(f"restored: {args.target_dir}")
        return 0
    parser.error(f"unknown command: {args.command}")
    return 2
