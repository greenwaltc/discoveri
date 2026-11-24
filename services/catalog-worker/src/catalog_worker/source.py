"""Resolve one dated MusicBrainz dump and read its four entity archives."""

import hashlib
import json
import lzma
import re
import shutil
import tarfile
from collections.abc import Iterator
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any
from urllib.request import urlopen

DEFAULT_DUMP_BASE_URL = "https://data.metabrainz.org/pub/musicbrainz/data/json-dumps"
# Collect track credits before scanning artists, so subset imports include collaborators.
ENTITIES = ("recording", "release", "release-group", "artist")
MANIFEST_TIMEOUT_SECONDS = 30
ARCHIVE_TIMEOUT_SECONDS = 90
COPY_BUFFER_BYTES = 1024 * 1024
MAX_LINE = 64 * 1024 * 1024


class InvalidRecord(ValueError):
    """A JSON line in an otherwise readable dump is invalid."""


@dataclass(frozen=True)
class Snapshot:
    date: str
    files: dict[str, dict[str, str]]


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
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}", date):
        raise ValueError("Expected a dated snapshot directory (YYYYMMDD-HHMMSS)")
    with urlopen(f"{base}/SHA256SUMS", timeout=MANIFEST_TIMEOUT_SECONDS) as response:
        sums = response.read(64 * 1024).decode()
    files = {}
    for kind in ENTITIES:
        name = f"{kind}.tar.xz"
        matches = re.findall(rf"^([a-fA-F0-9]{{64}})\s+\*?{re.escape(name)}$", sums, re.MULTILINE)
        if len(matches) != 1:
            raise ValueError(f"{date}/SHA256SUMS: expected one entry for {name}")
        files[kind] = {"url": f"{base}/{name}", "sha256": matches[0].lower()}
    return Snapshot(date, files)


def records(snapshot: Snapshot, kind: str, scratch: Path) -> Iterator[tuple[int, dict[str, Any]]]:
    """Yield one-based line numbers and records from the verified archive in run-owned scratch."""
    source = snapshot.files[kind]
    archive = scratch / f"{kind}.tar.xz"
    with (
        urlopen(source["url"], timeout=ARCHIVE_TIMEOUT_SECONDS) as response,
        archive.open("wb") as dest,
    ):
        shutil.copyfileobj(response, dest, length=COPY_BUFFER_BYTES)
    with archive.open("rb") as data:
        if hashlib.file_digest(data, "sha256").hexdigest() != source["sha256"]:
            raise OSError(f"{kind}: SHA-256 mismatch")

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
                        raise InvalidRecord(f"{kind}:{number}: record exceeds {MAX_LINE} bytes")
                    try:
                        row = json.loads(line)
                    except ValueError as error:
                        raise InvalidRecord(f"{kind}:{number}: invalid JSON") from error
                    if not isinstance(row, dict):
                        raise InvalidRecord(f"{kind}:{number}: expected a JSON object")
                    yield number, row
        # Reading the xz footer also detects a truncated but checksum-matched local fixture.
        while xz.read(COPY_BUFFER_BYTES):
            pass
    if not found:
        raise OSError(f"{kind}: missing mbdump/{kind}")
    archive.unlink()
