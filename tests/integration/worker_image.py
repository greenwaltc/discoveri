"""Run packed fixtures through the production Dockerfile on the test database's network."""

import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from psycopg.conninfo import make_conninfo


@contextmanager
def worker_image(context: Path, project: str) -> Iterator[str]:
    """Build and release a tag owned by this disposable Supabase project."""
    tag = f"discoveri-catalog-worker:{project}"
    subprocess.run(
        ["docker", "build", "--quiet", "--tag", tag, context], check=True, timeout=600
    )
    try:
        yield tag
    finally:
        subprocess.run(
            ["docker", "image", "rm", tag], check=True, stdout=subprocess.DEVNULL
        )


def import_in_container(
    image: str, project: str, db_url: str, snapshot: Path, *options: str
) -> subprocess.CompletedProcess[str]:
    """Run a full import and return the worker's output, including validation failures."""
    # The host URL uses a published port. Inside the project network PostgreSQL listens on 5432.
    dsn = make_conninfo(db_url, host=f"supabase_db_{project}", port=5432)
    destination = f"/tmp/{snapshot.name}"
    container = subprocess.check_output(
        [
            "docker",
            "create",
            "--network",
            f"supabase_network_{project}",
            "--env",
            "CATALOG_DATABASE_URL",
            image,
            "--mode",
            "full",
            "--directory",
            destination,
            *options,
        ],
        env={**os.environ, "CATALOG_DATABASE_URL": dsn},
        text=True,
    ).strip()
    try:
        # docker cp works with Colima even when the host temp directory is outside its shared mounts.
        # The copied fixture belongs to root. Give the image's non-root user read access.
        snapshot.chmod(0o755)
        for file in snapshot.iterdir():
            file.chmod(0o644)
        subprocess.run(
            ["docker", "cp", snapshot, f"{container}:{destination}"], check=True
        )
        return subprocess.run(
            ["docker", "start", "--attach", container],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    finally:
        subprocess.run(
            ["docker", "rm", "--force", container],
            check=True,
            stdout=subprocess.DEVNULL,
        )
