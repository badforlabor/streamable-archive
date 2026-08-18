from __future__ import annotations

import argparse
from pathlib import Path

from .downloader import fetch_archive
from .packer import pack_directory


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
            fetch_archive(
                args.rawinfo_url,
                args.target_dir,
                retries=args.retries,
                timeout=args.timeout,
                resume=args.resume,
            )
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        print(f"restored: {args.target_dir}")
        return 0
    parser.error(f"unknown command: {args.command}")
    return 2
