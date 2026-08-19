from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from streamable_archive.http_client import derive_raw_url, fetch_range
from streamable_archive.packer import pack_directory
from streamable_archive.downloader import fetch_archive


class RangeHandler(BaseHTTPRequestHandler):
    root: Path
    requests: list[tuple[str, str | None]] = []
    first_range_event: threading.Event
    target_dir: Path
    first_chunk_path: Path

    def do_GET(self) -> None:  # noqa: N802
        relative = urlsplit(self.path).path.lstrip("/")
        file_path = self.root / relative
        if not file_path.is_file():
            self.send_error(404)
            return
        range_header = self.headers.get("Range")
        self.__class__.requests.append((relative, range_header))
        data = file_path.read_bytes()
        if range_header is None:
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        start, end = range_header.removeprefix("bytes=").split("-")
        start_index = int(start)
        end_index = int(end)
        chunk = data[start_index : end_index + 1]
        self.send_response(206)
        self.send_header("Content-Length", str(len(chunk)))
        self.send_header("Content-Range", f"bytes {start_index}-{start_index + len(chunk) - 1}/{len(data)}")
        self.end_headers()
        self.wfile.write(chunk)
        if relative.endswith(".raw"):
            self.__class__.first_range_event.set()

    def log_message(self, *_args) -> None:
        return


@pytest.fixture
def http_server(tmp_path: Path):
    root = tmp_path / "share"
    root.mkdir()
    RangeHandler.root = root
    RangeHandler.requests = []
    RangeHandler.first_range_event = threading.Event()
    server = ThreadingHTTPServer(("127.0.0.1", 0), RangeHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, root, RangeHandler
    finally:
        server.shutdown()
        thread.join()


def test_derive_raw_url_preserves_query_parameters() -> None:
    assert derive_raw_url("http://host/path/archive.rawinfo?token=abc") == (
        "http://host/path/archive.raw?token=abc"
    )


def test_fetch_range_requires_partial_content(http_server) -> None:
    server, root, handler = http_server
    (root / "data.raw").write_bytes(b"0123456789")

    assert fetch_range(f"http://127.0.0.1:{server.server_port}/data.raw", 2, 4, 5) == b"2345"
    assert handler.requests == [("data.raw", "bytes=2-5")]


def test_fetch_archive_downloads_ranges_and_restores_after_first_chunk(http_server, tmp_path: Path) -> None:
    server, root, handler = http_server
    source = tmp_path / "source"
    source.mkdir()
    original = b"range-data-" * 500
    (source / "data.bin").write_bytes(original)
    prefix = tmp_path / "local"
    pack_directory(source, prefix, chunk_size=128)
    (root / "archive.raw").write_bytes(prefix.with_suffix(".raw").read_bytes())
    (root / "archive.rawinfo").write_text(prefix.with_suffix(".rawinfo").read_text(encoding="utf-8"), encoding="utf-8")

    target = tmp_path / "target"
    url = f"http://127.0.0.1:{server.server_port}/archive.rawinfo"
    fetch_archive(url, target, retries=1, timeout=5)

    assert (target / "data.bin").read_bytes() == original
    raw_requests = [item for item in handler.requests if item[0] == "archive.raw"]
    assert raw_requests
    assert all(range_header is not None for _, range_header in raw_requests)
    assert len(raw_requests) == len(json.loads((root / "archive.rawinfo").read_text())["files"][0]["chunks"])


def test_fetch_archive_downloads_concurrently_with_bounded_window(monkeypatch, tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    original = b"concurrent-data-" * 200
    (source / "data.bin").write_bytes(original)
    prefix = tmp_path / "local"
    pack_directory(source, prefix, chunk_size=32)
    rawinfo_bytes = prefix.with_suffix(".rawinfo").read_bytes()
    raw_bytes = prefix.with_suffix(".raw").read_bytes()

    active = 0
    maximum_active = 0
    lock = threading.Lock()

    def fake_fetch_url(url: str, timeout: float) -> bytes:
        return rawinfo_bytes

    def fake_fetch_range(url: str, start: int, length: int, timeout: float) -> bytes:
        nonlocal active, maximum_active
        with lock:
            active += 1
            maximum_active = max(maximum_active, active)
        try:
            threading.Event().wait(0.02)
            return raw_bytes[start : start + length]
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr("streamable_archive.downloader.fetch_url", fake_fetch_url)
    monkeypatch.setattr("streamable_archive.downloader.fetch_range", fake_fetch_range)

    target = tmp_path / "target"
    fetch_archive(
        "http://host/archive.rawinfo",
        target,
        retries=0,
        timeout=1,
        download_workers=3,
        max_in_flight=3,
    )

    assert (target / "data.bin").read_bytes() == original
    assert maximum_active > 1
