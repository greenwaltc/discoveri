"""Resolve one dated MusicBrainz dump and read its four entity archives."""

import json
import lzma
import re
import shutil
import subprocess
import tarfile
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import IO, Any
from urllib.request import urlopen

from .archives import CHUNK, DATE_PATTERN, ENTITIES, MARKER, archive_path, verify_signature
from .reporting import event

DEFAULT_DUMP_BASE_URL = "https://data.metabrainz.org/pub/musicbrainz/data/json-dumps"
MANIFEST_TIMEOUT_SECONDS = 30
MAX_LINE = 64 * 1024 * 1024
RELEASE_XZ_THREADS = 4
RELEASE_XZ_MEMORY_MIB = 256
type SourceLine = tuple[int, bytes]


class InvalidRecord(ValueError):
    """A JSON line in an otherwise readable dump is invalid."""

    def __init__(self, kind: str, line: int, reason: str, record_id: Any = None):
        self.archive = f"{kind}.tar.xz"
        self.line = line
        self.reason = reason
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


def snapshot_lines(
    snapshot: Snapshot, kind: str, scratch: Path, cache: Path | None = None
) -> Generator[SourceLine]:
    """Verify bytes before exposing any source lines to the transformation."""
    with archive_path(kind, snapshot.files[kind], snapshot.directory, scratch, cache) as archive:
        yield from archive_lines(archive, kind)


def decode_line(kind: str, number: int, line: bytes) -> dict[str, Any]:
    if len(line) > MAX_LINE:
        raise InvalidRecord(kind, number, f"record exceeds {MAX_LINE} bytes")
    try:
        row = json.loads(line)
    except ValueError as error:
        raise InvalidRecord(kind, number, "invalid JSON") from error
    if not isinstance(row, dict):
        raise InvalidRecord(kind, number, "expected a JSON object")
    return row


@contextmanager
def _open_archive(archive: Path, kind: str) -> Iterator[IO[bytes] | lzma.LZMAFile]:
    """Stream the release tar through xz and check its exit status after reading to EOF."""
    xz = shutil.which("xz") if kind == "release" else None
    if xz is None:
        if kind == "release":
            event("archive_decoder", archive=archive.name, decoder="python-lzma")
        with lzma.open(archive, "rb") as stream:
            yield stream
        return

    event(
        "archive_decoder",
        archive=archive.name,
        decoder="xz",
        max_threads=RELEASE_XZ_THREADS,
        memory_limit_mib=RELEASE_XZ_MEMORY_MIB,
    )
    with subprocess.Popen(
        [
            xz,
            "--decompress",
            "--stdout",
            f"--threads={RELEASE_XZ_THREADS}",
            f"--memlimit={RELEASE_XZ_MEMORY_MIB}MiB",
            "--",
            archive,
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        # Ignore ambient XZ options and keep credentials out of the decoder environment.
        env={"LC_ALL": "C"},
    ) as decoder:
        assert decoder.stdout is not None
        try:
            yield decoder.stdout
            status = decoder.wait()
        finally:
            # On a parser error or early close, the decoder may be blocked writing to the pipe.
            if decoder.poll() is None:
                decoder.kill()
        if status != 0:
            raise OSError(f"{archive.name}: xz decompression failed (exit status {status})")


def archive_lines(archive: Path, kind: str) -> Generator[SourceLine]:
    found = False
    with _open_archive(archive, kind) as decoded, tarfile.open(fileobj=decoded, mode="r|") as tar:
        for member in tar:
            if member.name.removeprefix("./") != f"mbdump/{kind}":
                continue
            if found or not member.isfile():
                raise OSError(f"{kind}: expected exactly one regular mbdump/{kind} member")
            found = True
            stream = tar.extractfile(member)
            assert stream is not None
            with stream:
                yield from enumerate(iter(partial(stream.readline, MAX_LINE + 1), b""), 1)
        # Reading the xz footer also detects a truncated but checksum-matched local fixture.
        while decoded.read(CHUNK):
            pass
    if not found:
        raise OSError(f"{kind}: missing mbdump/{kind}")
