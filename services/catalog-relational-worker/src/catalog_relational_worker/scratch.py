"""Own one disposable PostgreSQL server and load verified core dump members."""

import bz2
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from time import monotonic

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


def load(db: psycopg.Connection, archive: Path, root: Path) -> dict[str, int]:
    seen: set[str] = set()
    counts = {}
    sequence = None
    with bz2.open(archive, "rb") as decoded:
        with tarfile.open(fileobj=decoded, mode="r|") as tar:
            for member in tar:
                name = member.name.removeprefix("./")
                table = name.removeprefix("mbdump/")
                if name != "SCHEMA_SEQUENCE" and (name == table or table not in COLUMNS):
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
                                while block := stream.read(CHUNK):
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
    missing = {f"mbdump/{table}" for table in COLUMNS} - seen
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
