"""Verified compressed input and the optional, host-owned development cache."""

import fcntl
import hashlib
import re
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.request import urlopen

from .reporting import event

ENTITIES = ("recording", "release", "release-group", "artist")
DATE_PATTERN = r"[0-9]{8}-[0-9]{6}"
CHUNK = 1024 * 1024
ARCHIVE_TIMEOUT_SECONDS = 90
DOWNLOAD_REPORT_INTERVAL_SECONDS = 10
MARKER = ".discoveri-cache"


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


def download(url: str, path: Path, expected: str) -> None:
    # A repeat under the cache lock safely replaces even a partial left by SIGKILL.
    partial = path.with_suffix(".xz.part")
    digest = hashlib.sha256()
    try:
        with urlopen(url, timeout=ARCHIVE_TIMEOUT_SECONDS) as source, partial.open("wb") as dest:
            # HTTPResponse.length counts down on each read and is None for chunked transfers.
            total_bytes = getattr(source, "length", None)
            downloaded_bytes = 0
            started = last_report = monotonic()
            while chunk := source.read(CHUNK):
                dest.write(chunk)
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
                        mib_per_second=round(downloaded_bytes / (1024**2) / (now - started), 2),
                    )
                    last_report = now
        if digest.hexdigest() != expected:
            raise OSError(f"{path.name}: SHA-256 mismatch")
        partial.replace(path)
        event("download_complete", archive=path.name, downloaded_bytes=downloaded_bytes)
    finally:
        partial.unlink(missing_ok=True)


@contextmanager
def archive_path(
    kind: str,
    source: dict[str, str],
    directory: Path | None,
    scratch: Path,
    cache: Path | None,
) -> Iterator[Path]:
    filename = f"{kind}.tar.xz"
    if directory is not None:
        path = directory / filename
        if not matches(path, source["sha256"]):
            raise OSError(f"{kind}: SHA-256 mismatch")
        yield path
        return
    path = (cache or scratch) / filename
    if cache and path.exists() and matches(path, source["sha256"]):
        event("cache_hit", archive=filename)
    else:
        event("downloading", archive=filename)
        download(source["url"], path, source["sha256"])
    try:
        yield path
    finally:
        if cache is None:
            path.unlink(missing_ok=True)


def prune(directory: Path) -> None:
    """Remove only worker-managed files. Other dated inputs may belong to the developer."""
    for kind in ENTITIES:
        for suffix in (".tar.xz", ".tar.xz.part"):
            (directory / (kind + suffix)).unlink(missing_ok=True)
    for name in ("SHA256SUMS", "SHA256SUMS.asc", "SHA256SUMS.tmp", "SHA256SUMS.asc.tmp", MARKER):
        (directory / name).unlink(missing_ok=True)
    if not any(directory.iterdir()):
        directory.rmdir()


@contextmanager
def snapshot_cache(
    root: Path | None, date: str, manifest: bytes, signature: bytes | None, offline: bool
) -> Iterator[Path | None]:
    if root is None:
        yield None
        return
    root.mkdir(parents=True, exist_ok=True)
    # Two different local databases can share this host directory. Their DB locks are independent.
    with (root / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        target = root / date
        if offline:
            # A pinned directory is a caller-owned input. It may be read-only.
            yield None
            return
        if target.is_symlink():
            raise ValueError(f"Cache date must be a directory inside {root}: {date}")
        target.mkdir(exist_ok=True)
        (target / MARKER).touch()
        managed = [
            p
            for p in root.iterdir()
            if re.fullmatch(DATE_PATTERN, p.name) and not p.is_symlink() and (p / MARKER).is_file()
        ]
        for path in managed:
            if path.name < date and not (path / "SHA256SUMS").exists():
                prune(path)
        yield target
        # Publish the signed manifest last, once all four files have passed verification.
        assert signature is not None
        for name, data in (("SHA256SUMS.asc", signature), ("SHA256SUMS", manifest)):
            partial = target / (name + ".tmp")
            partial.write_bytes(data)
            partial.replace(target / name)
        # A second database can pin an older date. Preserve the newest verified set.
        newest = max(p.name for p in managed if (p / "SHA256SUMS").is_file())
        for path in managed:
            if path.name < newest and (path / MARKER).is_file():
                prune(path)
