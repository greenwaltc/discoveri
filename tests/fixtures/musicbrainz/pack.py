"""Pack editable JSON lines into the MusicBrainz tar layout for offline CLI runs."""

import argparse
import hashlib
import tarfile
from pathlib import Path


def pack(source: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    checksums = []
    for path in sorted(source.glob("*.jsonl")):
        archive = destination / f"{path.stem}.tar.xz"
        with tarfile.open(archive, "w:xz") as tar, path.open("rb") as data:
            member = tarfile.TarInfo(f"mbdump/{path.stem}")
            member.size = path.stat().st_size
            tar.addfile(member, data)
        with archive.open("rb") as data:
            checksums.append(
                f"{hashlib.file_digest(data, 'sha256').hexdigest()}  {archive.name}"
            )
    (destination / "SHA256SUMS").write_text(
        "\n".join(checksums) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    pack(args.source, args.destination)
