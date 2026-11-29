"""Deduplicate recordings in bounded, run-owned partitions keyed by MBID."""

from collections.abc import Callable, Iterable, Iterator
from contextlib import ExitStack
from pathlib import Path
from time import monotonic
from typing import IO, NamedTuple

from .normalization import StagedEntity
from .reporting import PROGRESS_INTERVAL_SECONDS, event

REDUCE_BYTES = 96 * 1024 * 1024
# Covers the dictionary slots, winner object and bytes headers in the reducer.
WINNER_OVERHEAD_BYTES = 320


class Winner(NamedTuple):
    artwork_key: bytes
    credits: bytes
    payload: bytes


def _artwork_key(artwork: tuple[bool, str, str] | None) -> bytes:
    if artwork is None:
        return b""
    unofficial, date, release = artwork
    # Hex preserves UTF-8 byte order. The separator sorts before digits, so a date
    # prefix sorts before its more specific forms. The last 36 bytes are the release MBID.
    return b"%d%s/%s" % (unofficial, date.encode().hex().encode(), release.encode("ascii"))


class SongPartitions:
    """Append each occurrence once and finalize one set of winners at a time."""

    def __init__(self, directory: Path, handles: ExitStack):
        directory.mkdir()
        self._directory = directory
        self._handles = handles
        self._streams: dict[int, IO[bytes]] = {}

    def append(
        self, entities: Iterable[StagedEntity], artwork: tuple[bool, str, str] | None
    ) -> None:
        key = _artwork_key(artwork)
        for entity in entities:
            mbid = entity.mbid.encode("ascii")
            # The first seven UUID bits provide 128 ordered partitions. Spill deeper
            # into the UUID if an input concentrates too many winners in one partition.
            bucket = int(mbid[:2], 16) >> 1
            stream = self._streams.get(bucket)
            if stream is None:
                stream = self._handles.enter_context(self._raw_path(bucket).open("wb"))
                self._streams[bucket] = stream
            # The normalized JSON escapes newlines and tabs. The other fields are ASCII.
            stream.write(
                b"%s\t%s\t%s\t%s\n"
                % (
                    mbid,
                    key,
                    ",".join(entity.credited_artists).encode("ascii"),
                    entity.data.encode("ascii"),
                )
            )

    def _raw_path(self, bucket: int) -> Path:
        return self._directory / f"{bucket:03d}.rows"

    def finish(
        self, remember_artists: Callable[[Iterable[str]], None] | None
    ) -> Iterator[tuple[Path, int]]:
        self._handles.close()
        paths = [self._raw_path(bucket) for bucket in sorted(self._streams)]
        self._streams.clear()
        started = last_report = monotonic()
        total_bytes = sum(path.stat().st_size for path in paths)
        event("song_dedup_started", partitions=len(paths), input_bytes=total_bytes)
        emitted = 0
        output_bytes = 0
        for number, path in enumerate(paths, 1):
            for output, count in _reduce(path, 1, remember_artists):
                emitted += count
                output_bytes += output.stat().st_size
                yield output, count
            now = monotonic()
            if now - last_report >= PROGRESS_INTERVAL_SECONDS:
                event("song_dedup_progress", partitions_processed=number, emitted=emitted)
                last_report = now
        event(
            "song_dedup_complete",
            elapsed_seconds=round(monotonic() - started, 2),
            emitted=emitted,
            input_bytes=total_bytes,
            output_bytes=output_bytes,
        )


def _collect_winners(path: Path) -> dict[bytes, Winner] | None:
    winners: dict[bytes, Winner] = {}
    used = 0
    with path.open("rb") as source:
        for line in source:
            mbid, artwork, credits, payload = line[:-1].split(b"\t", 3)
            first = winners.get(mbid)
            if first is None:
                used += len(line) + WINNER_OVERHEAD_BYTES
                winners[mbid] = Winner(artwork, credits, payload)
            elif artwork and (not first.artwork_key or artwork < first.artwork_key):
                used += len(artwork) - len(first.artwork_key)
                winners[mbid] = Winner(artwork, first.credits, first.payload)
            # Keep a single large legal record even if it exceeds the working target.
            if used > REDUCE_BYTES and len(winners) > 1:
                return None
    return winners


def _split(path: Path, digit: int) -> list[Path]:
    streams: dict[bytes, IO[bytes]] = {}
    children = []
    with path.open("rb") as source, ExitStack() as handles:
        for line in source:
            prefix = line[digit : digit + 1]
            stream = streams.get(prefix)
            if stream is None:
                child = path.with_name(f"{path.stem}-{prefix.decode('ascii')}.rows")
                children.append(child)
                stream = handles.enter_context(child.open("wb"))
                streams[prefix] = stream
            stream.write(line)
    path.unlink()
    return sorted(children)


def _reduce(
    path: Path, digit: int, remember_artists: Callable[[Iterable[str]], None] | None
) -> Iterator[tuple[Path, int]]:
    winners = _collect_winners(path)
    if winners is None:
        # UUID punctuation identifies no subpartition. Compare the next hex digit.
        if digit in (8, 13, 18, 23):
            digit += 1
        for child in _split(path, digit):
            yield from _reduce(child, digit + 1, remember_artists)
        return

    output = path.with_suffix(".jsonl")
    with output.open("wb") as destination:
        # Partitions cover ordered MBID ranges. Sort only this bounded set of winners
        # to preserve the insertion order of the database batches.
        for mbid in sorted(winners):
            winner = winners[mbid]
            payload = winner.payload
            if winner.artwork_key:
                release = winner.artwork_key[-36:]
                # Normalization emits a JSON object with no artwork field.
                payload = b'%s,"artwork_release_mbid":"%s"}' % (payload[:-1], release)
            destination.write(payload + b"\n")
    if remember_artists is not None:
        remember_artists(
            artist.decode("ascii")
            for winner in winners.values()
            if winner.credits
            for artist in winner.credits.split(b",")
        )
    path.unlink()
    yield output, len(winners)
