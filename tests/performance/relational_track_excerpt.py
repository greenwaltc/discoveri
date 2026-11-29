"""Make a checksum-only benchmark fixture from the verified core track member."""

import argparse
import hashlib
import io
import tarfile
from itertools import islice
from pathlib import Path
from tempfile import TemporaryFile

from catalog_relational_worker import scratch
from catalog_relational_worker.source import ARCHIVE, checked_local, resolve


def excerpt(directory: Path, result: Path, rows: int) -> None:
    archive = checked_local(resolve(None, directory), directory)
    with TemporaryFile() as tracks:
        with scratch.decoded_archive(archive, 4) as decoded:
            with tarfile.open(fileobj=decoded, mode="r|") as tar:
                for member in tar:
                    if member.name.removeprefix("./") == "mbdump/track":
                        with tar.extractfile(member) as source:
                            for line in islice(source, rows):
                                tracks.write(line)
                        break
                else:
                    raise ValueError("Missing track member")
            while decoded.read(scratch.CHUNK):
                pass
        size = tracks.tell()
        if not size:
            raise ValueError("Empty track excerpt")
        result.mkdir(parents=True)
        target = result / ARCHIVE
        with tarfile.open(target, "w:bz2") as tar:
            version = f"{scratch.SCHEMA_SEQUENCE}\n".encode()
            metadata = tarfile.TarInfo("SCHEMA_SEQUENCE")
            metadata.size = len(version)
            tar.addfile(metadata, io.BytesIO(version))
            for table in scratch.COLUMNS:
                member = tarfile.TarInfo(f"mbdump/{table}")
                if table == "track":
                    tracks.seek(0)
                    member.size = size
                    tar.addfile(member, tracks)
                else:
                    tar.addfile(member)
        with target.open("rb") as data:
            digest = hashlib.file_digest(data, "sha256").hexdigest()
        (result / "SHA256SUMS").write_text(f"{digest}  {ARCHIVE}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("result", type=Path)
    parser.add_argument("--rows", type=int, default=1_000_000)
    args = parser.parse_args()
    excerpt(args.directory, args.result, args.rows)
