"""Verify manifests and transfer a digest-bound archive with resumable retries."""

import hashlib
import re
import subprocess
from http.client import HTTPResponse, IncompleteRead
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .reporting import event

CHUNK = 1024 * 1024
ARCHIVE_TIMEOUT_SECONDS = 90
DOWNLOAD_ATTEMPTS = 3
DOWNLOAD_REPORT_INTERVAL_SECONDS = 10


def verify_signature(manifest: bytes, signature: bytes) -> None:
    """Trust only the packaged MusicBrainz dump key, independent of the user's keyring."""
    key = Path(__file__).with_name("musicbrainz-dump-key.gpg").resolve()
    with TemporaryDirectory() as temp:
        asc = Path(temp, "SHA256SUMS.asc")
        asc.write_bytes(signature)
        proc = subprocess.run(
            ["gpgv", "--homedir", temp, "--keyring", str(key), str(asc), "-"],
            check=False,
            input=manifest,
            capture_output=True,
            timeout=30,
        )
    if proc.returncode:
        raise ValueError("Invalid MusicBrainz signature on SHA256SUMS")


def matches(path: Path, expected: str) -> bool:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest() == expected


class RestartDownload(OSError):
    """The saved prefix cannot be used with this response."""


def transient_http_error(error: BaseException) -> bool:
    if isinstance(error, HTTPError):
        return error.code == 429 or 500 <= error.code < 600
    return isinstance(error, (TimeoutError, ConnectionError, IncompleteRead, URLError))


def response_size(source: HTTPResponse, offset: int) -> int | None:
    if source.status == 200:
        return source.length
    span = re.fullmatch(r"bytes ([0-9]+)-([0-9]+)/([0-9]+)", source.getheader("Content-Range", ""))
    if source.status == 206 and offset and span:
        start, end, total = map(int, span.groups())
        if start == offset <= end == total - 1 and source.length in (None, total - offset):
            return total
    raise RestartDownload("Unexpected archive range response")


def download_attempt(url: str, path: Path, partial: Path, expected: str) -> int:
    digest = hashlib.sha256()
    offset = 0
    if partial.exists():
        offset = partial.stat().st_size
        with partial.open("rb") as saved:
            digest = hashlib.file_digest(saved, "sha256")
        # The previous process may have exited after the last write and before the rename.
        if digest.hexdigest() == expected:
            return offset

    headers = {"Range": f"bytes={offset}-"} if offset else {}
    with urlopen(Request(url, headers=headers), timeout=ARCHIVE_TIMEOUT_SECONDS) as source:
        total_bytes = response_size(source, offset)
        if source.status == 200:
            if offset:
                event(
                    "download_restart", archive=path.name, reason="server returned a full response"
                )
            offset = 0
            digest = hashlib.sha256()
        else:
            event(
                "download_resumed",
                archive=path.name,
                downloaded_bytes=offset,
                total_bytes=total_bytes,
            )
        downloaded_bytes = offset
        started = last_report = monotonic()
        # Each returned chunk reaches disk before the next read, even if the pod is terminated.
        with partial.open("ab" if offset else "wb", buffering=0) as dest:
            while chunk := source.read1(CHUNK):
                # FileIO may perform a short write. Keep the saved prefix contiguous.
                pending = memoryview(chunk)
                while pending:
                    pending = pending[dest.write(pending) :]
                digest.update(chunk)
                downloaded_bytes += len(chunk)
                now = monotonic()
                if now - last_report >= DOWNLOAD_REPORT_INTERVAL_SECONDS:
                    event(
                        "download_progress",
                        archive=path.name,
                        downloaded_bytes=downloaded_bytes,
                        total_bytes=total_bytes,
                        percent=downloaded_bytes * 100 // total_bytes if total_bytes else None,
                        mib_per_second=round(
                            (downloaded_bytes - offset) / (1024**2) / (now - started), 2
                        ),
                    )
                    last_report = now
    if total_bytes is not None and downloaded_bytes != total_bytes:
        if downloaded_bytes > total_bytes:
            raise RestartDownload("Archive exceeds the advertised size")
        raise ConnectionError("Connection closed before the archive reached the advertised size")
    if digest.hexdigest() != expected:
        if offset:
            raise RestartDownload("SHA-256 mismatch after resuming")
        partial.unlink(missing_ok=True)
        raise OSError(f"{path.name}: SHA-256 mismatch")
    return downloaded_bytes


def download(url: str, path: Path, expected: str) -> None:
    # The signed digest binds the partial file to the exact archive, even if a date is reissued.
    partial = path.with_name(f"{path.name}.{expected}.part")
    for stale in path.parent.glob(f"{path.name}.*.part"):
        if stale != partial:
            stale.unlink()
    for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
        try:
            downloaded_bytes = download_attempt(url, path, partial, expected)
        except (OSError, IncompleteRead) as error:
            range_rejected = isinstance(error, HTTPError) and error.code == 416 and partial.exists()
            if isinstance(error, RestartDownload) or range_rejected:
                partial.unlink(missing_ok=True)
                event("download_restart", archive=path.name, reason=str(error))
            elif not transient_http_error(error):
                raise
            if isinstance(error, HTTPError):
                error.close()
            if attempt == DOWNLOAD_ATTEMPTS:
                raise OSError(
                    f"{path.name}: download failed after {attempt} attempts: {error}"
                ) from error
            event("download_retry", archive=path.name, attempt=attempt + 1, reason=str(error))
            sleep(2 ** (attempt - 1))
        else:
            partial.replace(path)
            event("download_complete", archive=path.name, downloaded_bytes=downloaded_bytes)
            return
