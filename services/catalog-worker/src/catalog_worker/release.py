"""Parse and normalize release batches in parallel while preserving source order."""

from collections import deque
from collections.abc import Generator, Iterator
from concurrent.futures import Future, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from contextlib import closing
from multiprocessing import get_context

from .normalization import NormalizedRecord, normalize
from .reporting import event
from .source import SourceLine

DEFAULT_RELEASE_WORKERS = 2
MAX_RELEASE_WORKERS = 4
RELEASE_BATCH_BYTES = 2 * 1024 * 1024
RELEASE_BATCH_LINES = 256


def _batches(lines: Iterator[SourceLine]) -> Generator[list[SourceLine]]:
    batch: list[SourceLine] = []
    size = 0
    try:
        for row in lines:
            length = len(row[1])
            if batch and (size + length > RELEASE_BATCH_BYTES or len(batch) == RELEASE_BATCH_LINES):
                yield batch
                batch = []
                size = 0
            if length > RELEASE_BATCH_BYTES:
                yield [row]
                continue
            batch.append(row)
            size += length
    except Exception:
        # Report an earlier record error before a later read or decoder error.
        if batch:
            yield batch
        raise
    if batch:
        yield batch


def _normalize_batch(batch: list[SourceLine], listed: set[str] | None) -> list[NormalizedRecord]:
    output = []
    for line in batch:
        record = normalize("release", line, listed)
        output.append(record)
        if record.failure is not None:
            break
    return output


def _drain(pending: deque[Future[list[NormalizedRecord]]]) -> Iterator[NormalizedRecord]:
    while pending:
        yield from pending.popleft().result()


def release_records(
    lines: Iterator[SourceLine], listed: set[str] | None, workers: int
) -> Generator[NormalizedRecord]:
    """Send only bounded source batches to subprocesses and yield results in input order."""
    event("release_normalization", archive="release.tar.xz", workers=workers)
    if workers == 1:
        for line in lines:
            yield normalize("release", line, listed)
        return

    pending: deque[Future[list[NormalizedRecord]]] = deque()
    # Spawn fresh interpreters so children never inherit the coordinator's database sessions.
    with (
        ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool,
        closing(_batches(lines)) as batches,
    ):
        try:
            while True:
                try:
                    batch = next(batches, None)
                except Exception:
                    yield from _drain(pending)
                    raise
                if batch is None:
                    break
                if len(batch[0][1]) > RELEASE_BATCH_BYTES:
                    # A valid large line can go through the serial path without enlarging the queue.
                    yield from _drain(pending)
                    yield from _normalize_batch(batch, listed)
                    continue
                pending.append(pool.submit(_normalize_batch, batch, listed))
                if len(pending) == workers + 1:
                    yield from pending.popleft().result()
            yield from _drain(pending)
        except BrokenProcessPool as error:
            raise OSError("release.tar.xz: a normalization process exited unexpectedly") from error
        finally:
            for future in pending:
                future.cancel()
