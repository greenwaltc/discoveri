"""Resolve one dated MusicBrainz dump and read its four entity archives."""

import json
import lzma
import re
import tarfile
from collections.abc import Iterator
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any
from urllib.request import urlopen

from .archives import CHUNK, DATE_PATTERN, ENTITIES, MARKER, archive_path, verify_signature

DEFAULT_DUMP_BASE_URL = "https://data.metabrainz.org/pub/musicbrainz/data/json-dumps"
MANIFEST_TIMEOUT_SECONDS = 30
MAX_LINE = 64 * 1024 * 1024


class InvalidRecord(ValueError):
    """A JSON line in an otherwise readable dump is invalid."""

    def __init__(self, kind: str, line: int, reason: str, record_id: Any = None):
        self.archive = f"{kind}.tar.xz"
        self.line = line
        self.record_mbid = (
            record_id
            if isinstance(record_id, str) and re.fullmatch(r"[0-9a-fA-F-]{36}", record_id)
            else None
        )
        super().__init__(f"{kind}:{line}: {reason}")


@dataclass(frozen=True)
class Snapshot:
    date: str
    files: dict[str, dict[str, str]]
    manifest: bytes
    signature: bytes | None
    directory: Path | None


def resolve(
    date: str | None, directory: Path | None, base_url: str = DEFAULT_DUMP_BASE_URL
) -> Snapshot:
    """Pin the four archive URLs and digests from a single dated checksum manifest."""
    if directory:
        base = directory.resolve().as_uri()
        date = directory.name
    else:
        if date is None:
            with urlopen(f"{base_url}/LATEST", timeout=MANIFEST_TIMEOUT_SECONDS) as response:
                date = response.read(64).decode().strip()
        base = f"{base_url}/{date}"
    if not re.fullmatch(DATE_PATTERN, date):
        raise ValueError("Expected a dated snapshot directory (YYYYMMDD-HHMMSS)")
    with urlopen(f"{base}/SHA256SUMS", timeout=MANIFEST_TIMEOUT_SECONDS) as response:
        manifest = response.read(64 * 1024)
    signature = None
    if (
        directory is None
        or (directory / MARKER).exists()
        or (directory / "SHA256SUMS.asc").exists()
    ):
        with urlopen(f"{base}/SHA256SUMS.asc", timeout=MANIFEST_TIMEOUT_SECONDS) as response:
            signature = response.read(64 * 1024)
        verify_signature(manifest, signature)
    sums = manifest.decode()
    files = {}
    for kind in ENTITIES:
        name = f"{kind}.tar.xz"
        matches = re.findall(rf"^([a-fA-F0-9]{{64}})\s+\*?{re.escape(name)}$", sums, re.MULTILINE)
        if len(matches) != 1:
            raise ValueError(f"{date}/SHA256SUMS: expected one entry for {name}")
        files[kind] = {"url": f"{base}/{name}", "sha256": matches[0].lower()}
    return Snapshot(date, files, manifest, signature, directory)


def records(
    snapshot: Snapshot, kind: str, scratch: Path, cache: Path | None = None
) -> Iterator[tuple[int, dict[str, Any]]]:
    """Verify bytes before exposing any record to the transformation."""
    with archive_path(kind, snapshot.files[kind], snapshot.directory, scratch, cache) as archive:
        yield from read_archive(archive, kind)


def read_archive(archive: Path, kind: str) -> Iterator[tuple[int, dict[str, Any]]]:
    found = False
    with lzma.open(archive, "rb") as xz, tarfile.open(fileobj=xz, mode="r|") as tar:
        for member in tar:
            if member.name.removeprefix("./") != f"mbdump/{kind}":
                continue
            if found or not member.isfile():
                raise OSError(f"{kind}: expected exactly one regular mbdump/{kind} member")
            found = True
            stream = tar.extractfile(member)
            assert stream is not None
            with stream:
                for number, line in enumerate(iter(partial(stream.readline, MAX_LINE + 1), b""), 1):
                    if len(line) > MAX_LINE:
                        raise InvalidRecord(kind, number, f"record exceeds {MAX_LINE} bytes")
                    try:
                        row = json.loads(line)
                    except ValueError as error:
                        raise InvalidRecord(kind, number, "invalid JSON") from error
                    if not isinstance(row, dict):
                        raise InvalidRecord(kind, number, "expected a JSON object")
                    yield number, row
        # Reading the xz footer also detects a truncated but checksum-matched local fixture.
        while xz.read(CHUNK):
            pass
    if not found:
        raise OSError(f"{kind}: missing mbdump/{kind}")
