"""Resolve one core snapshot and own its on-disk cache lifecycle."""

import fcntl
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.request import urlopen

from .reporting import event
from .transfer import download, matches, verify_signature

DATE_PATTERN = r"[0-9]{8}-[0-9]{6}"
BASE = "https://data.metabrainz.org/pub/musicbrainz/data/fullexport"
ARCHIVE = "mbdump.tar.bz2"
MANIFEST = "SHA256SUMS"
SIGNATURE = "SHA256SUMS.asc"
MARKER = ".discoveri-relational-cache"
SCHEMA_SEQUENCE = 31


@dataclass(frozen=True)
class Snapshot:
    date: str
    url: str
    digest: str
    manifest: bytes
    signature: bytes | None
    directory: Path | None

    def provenance(self) -> dict:
        return {
            "format": "musicbrainz-core",
            "schema_sequence": SCHEMA_SEQUENCE,
            "archive": {"url": self.url, "sha256": self.digest},
            "manifest_url": self.url.rsplit("/", 1)[0] + "/" + MANIFEST,
            "manifest": self.manifest.decode("ascii"),
            "signature": self.signature.decode("ascii") if self.signature else None,
        }


def fetch(url: str) -> bytes:
    with urlopen(url, timeout=20) as response:
        contents = response.read(65537)
    if len(contents) > 65536:
        raise ValueError("Upstream metadata exceeds 64 KiB")
    return contents


def resolve(
    date: str | None, directory: Path | None, *, fixture: bool = False, base: str = BASE
) -> Snapshot:
    if directory is not None:
        date = directory.name
    if date is None:
        date = fetch(f"{base}/LATEST").decode("ascii").strip()
    if not re.fullmatch(DATE_PATTERN, date):
        raise ValueError("Expected a MusicBrainz snapshot ID in YYYYMMDD-HHMMSS format")
    location = directory.resolve().as_uri() if directory else f"{base}/{date}"
    signature: bytes | None
    if directory is None:
        manifest, signature = (fetch(f"{location}/{name}") for name in (MANIFEST, SIGNATURE))
    else:
        manifest = (directory / MANIFEST).read_bytes()
        signature = None if fixture else (directory / SIGNATURE).read_bytes()
    if signature is not None:
        verify_signature(manifest, signature)
    entries = re.findall(
        rf"^([0-9a-f]{{64}})[ \t]+\*?{re.escape(ARCHIVE)}[ \t]*$",
        manifest.decode("ascii"),
        re.MULTILINE,
    )
    if len(entries) != 1:
        raise ValueError(f"{date}: expected one SHA-256 entry for {ARCHIVE}")
    origin = location if fixture else f"{base}/{date}"
    return Snapshot(date, f"{origin}/{ARCHIVE}", entries[0], manifest, signature, directory)


def checked_local(snapshot: Snapshot, directory: Path) -> Path:
    path = directory / ARCHIVE
    event("archive_verifying", archive=ARCHIVE, compressed_bytes=path.stat().st_size)
    if not matches(path, snapshot.digest):
        raise ValueError(f"{snapshot.date}: SHA-256 mismatch for {ARCHIVE}")
    event("cache_hit", archive=ARCHIVE, compressed_bytes=path.stat().st_size)
    return path


def rotate(cache: Path) -> None:
    managed = [
        path
        for path in cache.iterdir()
        if re.fullmatch(DATE_PATTERN, path.name)
        and not path.is_symlink()
        and (path / MARKER).is_file()
    ]
    newest = max(path.name for path in managed if (path / MANIFEST).is_file())
    for old in managed:
        if old.name >= newest:
            continue
        for name in (ARCHIVE, MANIFEST, SIGNATURE, MARKER, MANIFEST + ".tmp", SIGNATURE + ".tmp"):
            (old / name).unlink(missing_ok=True)
        for partial in old.glob(ARCHIVE + ".*.part"):
            partial.unlink()
        if not any(old.iterdir()):
            old.rmdir()


@contextmanager
def acquire(snapshot: Snapshot, scratch: Path, cache: Path | None) -> Iterator[Path]:
    if cache is None:
        if snapshot.directory is not None:
            yield checked_local(snapshot, snapshot.directory)
        else:
            path = scratch / ARCHIVE
            event("downloading", archive=ARCHIVE, snapshot=snapshot.date)
            download(snapshot.url, path, snapshot.digest)
            yield path
        return
    cache.mkdir(parents=True, exist_ok=True)
    # Hold the cache lock for the read as well as rotation so parallel destinations can share it.
    with (cache / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if snapshot.directory is not None:
            yield checked_local(snapshot, snapshot.directory)
            return
        target = cache / snapshot.date
        if target.is_symlink():
            raise ValueError("Snapshot cache entry must be a real directory")
        target.mkdir(exist_ok=True)
        (target / MARKER).touch()
        path = target / ARCHIVE
        if path.is_file() and matches(path, snapshot.digest):
            event("cache_hit", archive=ARCHIVE, compressed_bytes=path.stat().st_size)
        else:
            event("downloading", archive=ARCHIVE, snapshot=snapshot.date)
            download(snapshot.url, path, snapshot.digest)
        assert snapshot.signature is not None
        for name, data in ((SIGNATURE, snapshot.signature), (MANIFEST, snapshot.manifest)):
            temp = target / (name + ".tmp")
            temp.write_bytes(data)
            temp.replace(target / name)
        yield path
        rotate(cache)
