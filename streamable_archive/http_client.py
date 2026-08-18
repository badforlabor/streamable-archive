from __future__ import annotations

import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import urlsplit, urlunsplit


class RangeRequestError(ValueError):
    """Raised when a server does not return the requested byte range."""


def derive_raw_url(rawinfo_url: str) -> str:
    parsed = urlsplit(rawinfo_url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("rawinfo URL must use http or https")
    if not parsed.path.endswith(".rawinfo"):
        raise ValueError("rawinfo URL must end with .rawinfo")
    path = parsed.path[: -len(".rawinfo")] + ".raw"
    return urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, parsed.fragment))


def fetch_url(url: str, timeout: float) -> bytes:
    request = Request(url, headers={"Accept": "application/json"})
    with urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_range(url: str, start: int, length: int, timeout: float) -> bytes:
    if start < 0 or length <= 0:
        raise ValueError("range start must be non-negative and length must be positive")
    end = start + length - 1
    request = Request(url, headers={"Range": f"bytes={start}-{end}"})
    try:
        with urlopen(request, timeout=timeout) as response:
            status = getattr(response, "status", response.getcode())
            body = response.read()
            content_range = response.headers.get("Content-Range", "")
    except (HTTPError, URLError) as exc:
        raise RangeRequestError(f"range request failed: {url}: {exc}") from exc

    if status != 206:
        raise RangeRequestError(f"server did not return 206 Partial Content: {status}")
    match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+|\*)", content_range)
    if not match:
        raise RangeRequestError("response has invalid Content-Range")
    response_start, response_end = int(match.group(1)), int(match.group(2))
    if response_start != start or response_end != end or len(body) != length:
        raise RangeRequestError("response range or length does not match request")
    return body
