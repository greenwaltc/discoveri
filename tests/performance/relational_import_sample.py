"""Build equivalent small JSON and relational inputs from cached MusicBrainz releases."""

import argparse
import json
import sys
import tarfile
from itertools import islice
from pathlib import Path
from subprocess import run

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/fixtures/musicbrainz-relational"))
from pack import pack  # Fixture packer preserves source order for duplicate recordings.


def rows(cache, kind, limit):
    with tarfile.open(cache / f"{kind}.tar.xz", "r|xz") as archive:
        stream = archive.extractfile(
            next(
                member
                for member in archive
                if member.name.removeprefix("./") == f"mbdump/{kind}"
            )
        )
        yield from (json.loads(line) for line in islice(stream, limit))


def prepare(cache, work, date, n_releases, n_recordings):
    source = work / "paired" / date
    source.mkdir(parents=True)
    artists = {}
    groups = {}

    def remember(credits):
        for credit in credits:
            artist = credit["artist"]
            artists.setdefault(
                artist["id"],
                {
                    "id": artist["id"],
                    "name": artist.get("name") or credit["name"],
                    "type": artist.get("type") or "Unknown",
                    "aliases": artist.get("aliases", []),
                },
            )

    def write(kind, data):
        with (source / f"{kind}.jsonl").open("w") as file:
            for row in data:
                file.write(json.dumps(row, ensure_ascii=False) + "\n")

    def recordings():
        for row in rows(cache, "recording", n_recordings):
            remember(row["artist-credit"])
            yield row

    def releases():
        for row in rows(cache, "release", n_releases):
            group = row["release-group"]
            if (
                group.get("primary-type") in ("Album", "EP")
                and group["id"] not in groups
            ):
                credits = group.get("artist-credit") or row["artist-credit"]
                remember(credits)
                groups[group["id"]] = {
                    "id": group["id"],
                    "title": group["title"],
                    "primary-type": group["primary-type"],
                    "artist-credit": credits,
                    "aliases": group.get("aliases", []),
                }
            for medium in row["media"]:
                track_list = medium.get("tracks", []) + medium.get("data-tracks", [])
                if medium.get("pregap"):
                    track_list.append(medium["pregap"])
                for track in track_list:
                    remember(track["recording"]["artist-credit"])
            yield row

    write("recording", recordings())
    write("release", releases())
    write("release-group", groups.values())
    write("artist", artists.values())
    (work / "core").mkdir()
    # The JSON toolkit already selected the release date. Use that same date in the paired core sample.
    pack(source, work / "core" / date, include_release_events=False)
    run(
        [
            sys.executable,
            ROOT / "tests/fixtures/musicbrainz/pack.py",
            source,
            work / "json" / date,
        ],
        check=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("--releases", type=int, default=3500)
    parser.add_argument("--recordings", type=int, default=16000)
    args = parser.parse_args()
    prepare(args.cache, args.work, args.cache.name, args.releases, args.recordings)
