"""Exercise the CI and local overlays on a disposable kind cluster and Supabase database."""

import base64
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import psycopg
from worker_cluster import IMAGE, ROOT, LocalCluster


def exercise(work: Path, project: Path, url: str) -> None:
    cluster = LocalCluster(
        work.name.replace("_", "0"), work / "state", work / "musicbrainz"
    )
    fixtures = ROOT / "tests/fixtures/musicbrainz"
    date = "20260101-000000"
    archives = cluster.cache / date
    subprocess.run(
        [sys.executable, fixtures / "pack.py", fixtures / date, archives], check=True
    )
    try:
        cluster.setup(project, "ci")
        tests = ROOT / "services/catalog-worker/tests"
        subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "--entrypoint",
                "/worker/.venv/bin/python",
                "-v",
                f"{tests}:/tests:ro",
                "-w",
                "/tests",
                IMAGE,
                "-m",
                "unittest",
                "test_archives.ArchiveTests.test_upstream_signature_and_tampering",
            ],
            check=True,
        )
        # Validate cloud object schemas against an API server without scheduling cloud workloads.
        for environment in ("staging", "production"):
            cluster.apply(
                {
                    "apiVersion": "v1",
                    "kind": "Namespace",
                    "metadata": {"name": "discoveri-" + environment},
                }
            )
            rendered = subprocess.check_output(
                [
                    "kustomize",
                    "build",
                    ROOT / "deploy/kubernetes/overlays" / environment,
                ]
            )
            subprocess.run(
                [
                    *cluster.kubectl,
                    "apply",
                    "--dry-run=server",
                    "--validate=strict",
                    "-f",
                    "-",
                ],
                input=rendered,
                check=True,
            )
        cluster.apply(
            {
                "apiVersion": "v1",
                "kind": "ConfigMap",
                "metadata": {"name": "catalog-fixture"},
                "data": {"artists.yaml": (fixtures / "artists.yaml").read_text()},
                "binaryData": {
                    p.name: base64.b64encode(p.read_bytes()).decode()
                    for p in archives.iterdir()
                },
            }
        )
        cluster.run_job("catalog-refresh")
        # A fresh kind node must see the same host archives after the old cluster disappears.
        subprocess.run(
            [
                "kind",
                "delete",
                "cluster",
                "--name",
                cluster.name,
                "--kubeconfig",
                cluster.kubeconfig,
            ],
            check=True,
        )
        cluster.setup(project, "local")
        args = [
            "--mode",
            "full",
            "--load-method",
            "copy",
            "--release-workers",
            "1",
            "--cache-dir",
            "/cache",
            "--directory",
            "/cache/" + date,
        ]
        cluster.run_job("catalog-refresh", args)
        # A published replay must succeed even when an archive is absent.
        (archives / "release.tar.xz").rename(archives / "release.saved")
        cluster.run_job("catalog-refresh", args)
        cluster.run_job("catalog-expire")
        with psycopg.connect(url) as db:
            assert db.execute(
                "SELECT mode FROM ingestion.runs WHERE status='published' ORDER BY id"
            ).fetchall() == [("subset",), ("full",)]
            assert db.execute(
                """SELECT public.search_catalog_v1('"Visitor Solo"')->'results'->0->>'display_name'"""
            ).fetchone() == ("Visitor Solo",)
        # Rebuild a cleared database entirely from the surviving local files.
        (archives / "release.saved").rename(archives / "release.tar.xz")
        subprocess.run(
            ["supabase", "--workdir", str(project), "db", "reset", "--no-seed"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        cluster.setup(project, "local")
        cluster.run_job("catalog-refresh", args)
        with psycopg.connect(url) as db:
            assert db.execute(
                "SELECT count(*) FROM ingestion.runs WHERE status='published' AND mode='full'"
            ).fetchone() == (1,)
    finally:
        subprocess.run(
            [
                "kind",
                "delete",
                "cluster",
                "--name",
                cluster.name,
                "--kubeconfig",
                cluster.kubeconfig,
            ],
            check=True,
        )


if __name__ == "__main__":
    os.environ["KIND_EXPERIMENTAL_PROVIDER"] = "docker"
    (ROOT / ".local").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="discoveri-verify-", dir=ROOT / ".local"
    ) as tmp:
        exercise(Path(tmp), Path(sys.argv[1]), os.environ["CATALOG_DATABASE_URL"])
