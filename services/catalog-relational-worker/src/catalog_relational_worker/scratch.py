"""Own one disposable PostgreSQL server and load verified core dump members."""

import bz2
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from time import monotonic
from typing import IO

import psycopg
from psycopg import sql

from .reporting import event
from .source import SCHEMA_SEQUENCE

SCHEMA = Path(__file__).with_name("source_schema.sql").read_text()
COLUMNS = {
    table: [line.strip().split()[0] for line in fields.splitlines()]
    for table, fields in re.findall(
        r"CREATE UNLOGGED TABLE mb\.(\w+) \(\n(.*?)\n\);", SCHEMA, re.DOTALL
    )
}
CHUNK = 1024 * 1024
DECODER_THREADS = 2
TRACK_FIELDS = SCHEMA.split("-- track COPY order: ", 1)[1].splitlines()[0].split()
TRACK_WIDTH = len(TRACK_FIELDS)
TRACK_RECORDING = TRACK_FIELDS.index("recording")
TRACK_MEDIUM = TRACK_FIELDS.index("medium")
# PostgreSQL COPY itself uses a StringInfo buffer, whose maximum allocation is 1 GiB.
MAX_TRACK_ROW_BYTES = (1 << 30) - 1


@contextmanager
def decoded_archive(archive: Path, threads: int = DECODER_THREADS) -> Iterator[IO[bytes] | bz2.BZ2File]:
    """Stream ordered tar bytes and check the decoder after the caller drains the pipe."""
    lbzip2 = shutil.which("lbzip2") if threads else None
    if lbzip2 is None:
        event("archive_decoder", archive=archive.name, decoder="python-bz2", threads=1)
        with bz2.open(archive, "rb") as decoded:
            yield decoded
        return

    event("archive_decoder", archive=archive.name, decoder="lbzip2", threads=threads)
    with (
        archive.open("rb") as compressed,
        tempfile.TemporaryFile() as diagnostics,
        subprocess.Popen(
            [lbzip2, "-d", "-c", "-n", str(threads)],
            stdin=compressed,
            stdout=subprocess.PIPE,
            stderr=diagnostics,
            env={"LC_ALL": "C"},
        ) as decoder,
    ):
        assert decoder.stdout is not None
        try:
            try:
                yield decoder.stdout
            except tarfile.ReadError:
                # A corrupt concatenated stream can make lbzip2 exit before tar sees a header.
                try:
                    status = decoder.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    status = None
                if not status:
                    raise
            if status := decoder.wait():
                diagnostics.seek(0)
                detail = diagnostics.read(4096).decode(errors="replace").strip()
                raise RuntimeError(
                    f"{archive.name}: bzip2 decompression failed (exit status {status}): {detail}"
                )
        finally:
            # On cancellation or a COPY failure the pipe may still be full.
            if decoder.poll() is None:
                decoder.kill()


def narrow_tracks(stream: IO[bytes]) -> Iterator[bytes]:
    """Project the recording and medium fields from canonical PostgreSQL COPY TO text."""
    pending = b""
    line_number = 0
    while data := stream.read(CHUNK):
        complete, newline, pending = (pending + data).rpartition(b"\n")
        if len(pending) > MAX_TRACK_ROW_BYTES:
            raise ValueError(f"track:{line_number + 1}: COPY row exceeds PostgreSQL's size limit")
        if newline:
            output = bytearray()
            for row in complete.split(b"\n"):
                line_number += 1
                output.extend(track_pair(row, line_number))
            yield bytes(output)
    if pending:
        yield track_pair(pending, line_number + 1)


def track_pair(row: bytes, line_number: int) -> bytes:
    # COPY TO emits escaped control characters as \t, \n and \r, leaving literal
    # TAB and LF as separators. Pass typed fields through so COPY decodes them.
    fields = row.split(b"\t")
    if len(fields) != TRACK_WIDTH:
        raise ValueError(f"track:{line_number}: expected {TRACK_WIDTH} COPY fields, got {len(fields)}")
    return fields[TRACK_RECORDING] + b"\t" + fields[TRACK_MEDIUM] + b"\n"


@contextmanager
def server(root: Path) -> Iterator[psycopg.Connection]:
    # A short external socket path keeps this inside PostgreSQL's Unix socket path limit.
    data = root / "pg"
    log = root / "postgres.log"
    env = os.environ.copy()
    uid = os.getuid()
    if Path("/usr/local/lib/discoveri/libnss_wrapper.so").exists():
        # kind uses the host UID for cache writes. Give that UID a local account in the image.
        passwd = root / "passwd"
        entries = Path("/etc/passwd").read_text()
        if not any(entry.split(":")[2] == str(uid) for entry in entries.splitlines()):
            entries += f"discoveri:x:{uid}:{os.getgid()}:Worker:/tmp:/bin/false\n"
        passwd.write_text(entries)
        env.update(
            LD_PRELOAD="/usr/local/lib/discoveri/libnss_wrapper.so",
            NSS_WRAPPER_PASSWD=str(passwd),
            NSS_WRAPPER_GROUP="/etc/group",
        )
    with tempfile.TemporaryDirectory(prefix="dri-", dir="/tmp") as socket:
        opts = (
            f"-k {socket} -c listen_addresses='' -c fsync=off "
            "-c work_mem=32MB -c max_parallel_workers_per_gather=0"
        )
        # All durability guarantees apply to the destination. A lost scratch server is rebuilt.
        try:
            subprocess.run(
                ["initdb", "-D", str(data), "-A", "trust", "-U", "scratch", "--locale=C.UTF-8"],
                check=True,
                capture_output=True,
                text=True,
                timeout=120,
                env=env,
            )
            subprocess.run(
                ["pg_ctl", "-D", str(data), "-l", str(log), "-o", opts, "-w", "-t", "60", "start"],
                check=True,
                capture_output=True,
                text=True,
                timeout=70,
                env=env,
            )
            with psycopg.connect(
                host=socket, user="scratch", dbname="postgres", autocommit=True, connect_timeout=10
            ) as db:
                db.execute(SCHEMA)
                event("scratch_ready", server_version=db.info.server_version)
                yield db
        except subprocess.CalledProcessError as error:
            raise RuntimeError(
                f"Scratch PostgreSQL {error.cmd[0]} exited {error.returncode}: {error.stderr.strip()}"
            ) from error
        finally:
            if (data / "postmaster.pid").exists():
                subprocess.run(
                    ["pg_ctl", "-D", str(data), "-m", "immediate", "-w", "-t", "30", "stop"],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=35,
                    env=env,
                )


def load(
    db: psycopg.Connection, archive: Path, root: Path, *,
    decoder_threads: int = DECODER_THREADS, required_tables: Collection[str] = COLUMNS,
) -> dict[str, int]:
    seen: set[str] = set()
    counts = {}
    sequence = None
    with decoded_archive(archive, decoder_threads) as decoded:
        with tarfile.open(fileobj=decoded, mode="r|") as tar:
            for member in tar:
                name = member.name.removeprefix("./")
                table = name.removeprefix("mbdump/")
                if name != "SCHEMA_SEQUENCE" and (name == table or table not in required_tables):
                    continue
                if not member.isfile() or name in seen:
                    raise ValueError(f"Unexpected or repeated core archive member: {name}")
                seen.add(name)
                stream = tar.extractfile(member)
                assert stream is not None
                with stream:
                    if name == "SCHEMA_SEQUENCE":
                        sequence = stream.read(128).decode("ascii").strip()
                        if sequence != str(SCHEMA_SEQUENCE):
                            raise ValueError(
                                f"Unsupported MusicBrainz schema sequence: {sequence!r}"
                            )
                        continue
                    start = monotonic()
                    event("table_loading", table=table, input_bytes=member.size)
                    statement = sql.SQL("COPY mb.{} ({}) FROM STDIN").format(
                        sql.Identifier(table),
                        sql.SQL(", ").join(map(sql.Identifier, COLUMNS[table])),
                    )
                    try:
                        with db.cursor() as cursor:
                            with cursor.copy(statement) as copy:
                                blocks = narrow_tracks(stream) if table == "track" else iter(
                                    partial(stream.read, CHUNK), b""
                                )
                                for block in blocks:
                                    copy.write(block)
                            loaded = cursor.rowcount
                    except psycopg.Error as error:
                        context = error.diag.context or ""
                        line = re.search(r"line (\d+)", context)
                        event(
                            "table_load_failed",
                            table=table,
                            line=line[1] if line else None,
                            sqlstate=error.sqlstate,
                        )
                        raise
                    counts[table] = loaded
                    event(
                        "table_loaded",
                        table=table,
                        rows=loaded,
                        input_bytes=member.size,
                        elapsed_seconds=round(monotonic() - start, 3),
                        free_bytes=shutil.disk_usage(root).free,
                    )
        # A tar end marker can arrive before the bzip2 decoder validates its trailer.
        while decoded.read(CHUNK):
            pass
    missing = {f"mbdump/{table}" for table in required_tables} - seen
    if sequence is None or missing:
        raise ValueError(
            f"Incomplete core archive. Schema sequence={sequence!r}, missing={sorted(missing)}"
        )
    started = monotonic()
    event("scratch_indexing")
    db.execute(Path(__file__).with_name("source_indexes.sql").read_text())
    db.execute("ANALYZE")
    (size,) = db.execute("SELECT pg_database_size(current_database())").fetchone() or (0,)
    event(
        "scratch_loaded",
        database_bytes=size,
        free_bytes=shutil.disk_usage(root).free,
        index_seconds=round(monotonic() - started, 3),
    )
    return counts
