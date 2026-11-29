"""Pack paired synthetic JSON facts in the MusicBrainz core archive format."""

import argparse
import hashlib
import io
import json
import re
import tarfile
from collections import defaultdict
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

HERE = Path(__file__).resolve().parent
SCHEMA = (
    HERE.parents[2] / "services/catalog-relational-worker/src/catalog_relational_worker"
)
SCHEMA /= "source_schema.sql"


def copy_value(value):
    if value is None:
        return r"\N"
    return (
        str(value).replace("\\", r"\\").replace("\t", r"\t")
        .replace("\n", r"\n").replace("\r", r"\r")
    )


def paired_json(source, target):
    target.mkdir()
    for path in source.glob("*.jsonl"):
        with path.open(encoding="utf-8") as lines:
            rows = [json.loads(line) for line in lines]
        if path.stem == "release":
            for row in rows:
                row.update(status="Official", date="2020-01")
            rows[0]["release-events"] = [
                {"date": "2020-01", "country": "GB"},
                {"date": "2020"},
            ]
            if source.name == "20260108-000000":
                rows[1]["date"] = "2020"
            regular = rows[0]["media"][0]
            original = regular["tracks"][0]["recording"]
            regular["pregap"] = {
                "recording": {
                    **original,
                    "id": "10000000-0000-4000-8000-000000000055",
                    "title": "Hidden Pregap",
                }
            }
            regular["data-tracks"] = [
                {
                    "recording": {
                        **original,
                        "id": "10000000-0000-4000-8000-000000000056",
                        "title": "Data Session",
                    }
                }
            ]
            rows[0]["media"].append({"track-count": 0})
        (target / path.name).write_text("".join(json.dumps(row) + "\n" for row in rows))


def table_rows(source, *, include_release_events):
    def rows(kind):
        # A JSON string can contain U+2028 or U+2029. Only file newlines delimit records.
        with (source / f"{kind}.jsonl").open(encoding="utf-8") as lines:
            yield from (json.loads(line) for line in lines)

    tables = defaultdict(list)
    artists = list(rows("artist"))
    artist_ids = {row["id"]: i for i, row in enumerate(artists, 1)}
    credit_ids = {}
    recording_ids = {}

    def credit_id(credit):
        parts = tuple(
            (artist_ids[p["artist"]["id"]], p["name"], p["joinphrase"]) for p in credit
        )
        if parts not in credit_ids:
            key = credit_ids[parts] = len(credit_ids) + 1
            for pos, (artist, name, join) in enumerate(parts):
                tables["artist_credit_name"].append(
                    {
                        "artist_credit": key,
                        "position": pos,
                        "artist": artist,
                        "name": name,
                        "join_phrase": join,
                    }
                )
        return credit_ids[parts]

    def aliases(table, key, row):
        for alias in row.get("aliases", []):
            tables[table + "_alias"].append(
                dict(
                    id=len(tables[table + "_alias"]) + 1,
                    name=alias["name"],
                    **{table: key},
                )
            )

    def recording(row):
        if row["id"] not in recording_ids:
            key = recording_ids[row["id"]] = len(recording_ids) + 1
            tables["recording"].append(
                {
                    "id": key,
                    "gid": row["id"],
                    "name": row["title"],
                    "artist_credit": credit_id(row["artist-credit"]),
                }
            )
            aliases("recording", key, row)
        return recording_ids[row["id"]]

    def lookup(table, name):
        if name is None:
            return None
        rows = tables[table]
        for row in rows:
            if row["name"] == name:
                return row["id"]
        key = len(rows) + 1
        rows.append({"id": key, "name": name})
        return key

    for row in artists:
        key = artist_ids[row["id"]]
        tables["artist"].append(
            {
                "id": key,
                "gid": row["id"],
                "name": row["name"],
                "comment": "\t\\\n",
                "type": lookup("artist_type", row.get("type")),
            }
        )
        aliases("artist", key, row)
    for i, row in enumerate(rows("release-group"), 1):
        tables["release_group"].append(
            {
                "id": i,
                "gid": row["id"],
                "name": row["title"],
                "artist_credit": credit_id(row["artist-credit"]),
                "type": lookup("release_group_primary_type", row.get("primary-type")),
            }
        )
        aliases("release_group", i, row)
    for row in rows("recording"):
        recording(row)
    for i, row in enumerate(rows("release"), 1):
        tables["release"].append(
            {
                "id": i,
                "gid": row["id"],
                "status": lookup("release_status", row.get("status")),
                "name": "Synthetic",
            }
        )
        events = row.get("release-events") if include_release_events else None
        events = events or [{"date": row.get("date")}]
        for event in events:
            if not event.get("date"):
                continue
            parts = dict(
                zip(
                    ("date_year", "date_month", "date_day"),
                    map(int, event["date"].split("-")),
                    strict=False,
                )
            )
            if event.get("country"):
                tables["release_country"].append({"release": i, "country": 1, **parts})
            else:
                tables["release_unknown_country"].append({"release": i, **parts})
        for medium in row["media"]:
            key = len(tables["medium"]) + 1
            tables["medium"].append({"id": key, "release": i, "name": ""})
            occurrences = [(-1, track) for track in medium.get("data-tracks", [])]
            occurrences += list(enumerate(medium.get("tracks", []), 1))
            if "pregap" in medium:
                occurrences.append((0, medium["pregap"]))
            for pos, track in occurrences:
                track_id = len(tables["track"]) + 1
                tables["track"].append(
                    {
                        "id": track_id,
                        "gid": uuid5(NAMESPACE_URL, str(track_id)),
                        "medium": key,
                        "recording": recording(track["recording"]),
                        "position": max(pos, 0),
                        "is_data_track": "t" if pos < 0 else "f",
                    }
                )
    return tables


def pack(source, destination, *, include_release_events=True):
    destination.mkdir()
    tables = table_rows(source, include_release_events=include_release_events)
    archive = destination / "mbdump.tar.bz2"
    with tarfile.open(archive, "w:bz2") as tar:

        def add(name, data):
            encoded = data.encode()
            member = tarfile.TarInfo(name)
            member.size = len(encoded)
            tar.addfile(member, io.BytesIO(encoded))

        add("TIMESTAMP", source.name + "\n")
        add("SCHEMA_SEQUENCE", "31\n")
        source_schema = SCHEMA.read_text()
        for table, ddl in re.findall(
            r"CREATE UNLOGGED TABLE mb\.(\w+) \(\n(.*?)\n\);",
            source_schema,
            re.DOTALL,
        ):
            columns = [line.strip().split()[0] for line in ddl.splitlines()]
            if table == "track" and "-- track COPY order: " in source_schema:
                columns = source_schema.split("-- track COPY order: ", 1)[1].splitlines()[0].split()
            add(
                f"mbdump/{table}",
                "".join(
                    "\t".join(copy_value(row.get(column)) for column in columns) + "\n"
                    for row in tables[table]
                ),
            )
    (destination / "SHA256SUMS").write_text(
        f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    root = parser.parse_args().target
    for source in sorted((HERE.parent / "musicbrainz").glob("20*")):
        paired = root / "json" / source.name
        paired.parent.mkdir(parents=True, exist_ok=True)
        paired_json(source, paired)
        (root / "core").mkdir(exist_ok=True)
        pack(paired, root / "core" / source.name)
