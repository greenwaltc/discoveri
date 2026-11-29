"""Run the worker on a project-owned kind cluster and the adjacent local Supabase stack."""

import argparse
import base64
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import yaml
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from catalog_worker.config import LOAD_METHODS, MAX_BATCH_SIZE
from catalog_worker.release import MAX_RELEASE_WORKERS

ROOT = Path(__file__).resolve().parents[2]
IMAGE = "discoveri-catalog-worker:local"
REFRESH = "catalog-refresh"


def output(*args: str) -> str:
    return subprocess.check_output(args, text=True).strip()


class LocalCluster:
    def __init__(self, name: str, state: Path, cache: Path):
        self.name = name
        self.state = state
        self.cache = cache.resolve()
        self.kubeconfig = str(state / "kubeconfig")
        self.kubectl = [
            "kubectl",
            "--kubeconfig",
            self.kubeconfig,
            "--context",
            f"kind-{name}",
        ]

    def apply(self, obj: dict) -> None:
        # Create/update Secrets via stdin. Avoid storing their contents in apply annotations.
        subprocess.run(
            [
                *self.kubectl,
                "apply",
                "--server-side",
                "--field-manager=discoveri-local",
                "-f",
                "-",
            ],
            input=json.dumps(obj),
            text=True,
            check=True,
        )

    def setup(self, db_project: Path, overlay: str = "local") -> None:
        self.cache.mkdir(parents=True, exist_ok=True)
        self.state.mkdir(parents=True, exist_ok=True)
        status = json.loads(
            output("supabase", "--workdir", str(db_project), "status", "-o", "json")
        )
        dsn = status["DB_URL"]
        if urlsplit(dsn).hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("Expected the loopback database URL from local Supabase")
        print(
            f"Docker context: {output('docker', 'context', 'show')}; kind cluster: {self.name}",
            flush=True,
        )
        if self.name not in output("kind", "get", "clusters").splitlines():
            config = yaml.safe_load((ROOT / "infrastructure/local/kind-worker.yaml").read_text())
            config["nodes"][0]["extraMounts"][0]["hostPath"] = str(self.cache)
            subprocess.run(
                [
                    "kind",
                    "create",
                    "cluster",
                    "--name",
                    self.name,
                    "--kubeconfig",
                    self.kubeconfig,
                    "--config",
                    "-",
                    "--wait",
                    "180s",
                ],
                input=yaml.safe_dump(config),
                text=True,
                check=True,
            )
        else:
            subprocess.run(
                [
                    "kind",
                    "export",
                    "kubeconfig",
                    "--name",
                    self.name,
                    "--kubeconfig",
                    self.kubeconfig,
                ],
                check=True,
            )
        node = self.name + "-control-plane"
        mounts = json.loads(output("docker", "inspect", "-f", "{{json .Mounts}}", node))
        if not any(
            m["Destination"] == "/discoveri/musicbrainz"
            and m["Source"] == str(self.cache)
            and m["RW"]
            for m in mounts
        ):
            raise ValueError(f"{node} needs the writable cache mount from {self.cache}")
        subprocess.run(
            ["docker", "build", "-t", IMAGE, str(ROOT / "services/catalog-worker")],
            check=True,
        )
        subprocess.run(["kind", "load", "docker-image", "--name", self.name, IMAGE], check=True)
        network = json.loads(output("docker", "network", "inspect", "kind"))[0]
        gateway = next(
            n["Gateway"] for n in network["IPAM"]["Config"] if "." in n.get("Gateway", "")
        )
        self.configure_logins(dsn, gateway)
        manifests = output("kustomize", "build", str(ROOT / "deploy/kubernetes/overlays" / overlay))
        for obj in yaml.safe_load_all(manifests):
            if overlay == "local" and obj["metadata"]["name"] == "catalog-refresh":
                # Linux bind mounts retain host IDs. Colima virtiofs can report the calling
                # process as the owner, so probe as the worker rather than inspecting as root.
                uid, gid = os.getuid() or 65532, os.getgid() or 65532
                subprocess.run(
                    [
                        "docker",
                        "exec",
                        "--user",
                        f"{uid}:{gid}",
                        node,
                        "test",
                        "-w",
                        "/discoveri/musicbrainz",
                    ],
                    check=True,
                )
                security = obj["spec"]["jobTemplate"]["spec"]["template"]["spec"]["securityContext"]
                security.update(runAsUser=uid, runAsGroup=gid)
            self.apply(obj)

    def configure_logins(self, dsn: str, gateway: str) -> None:
        """Only limited local logins enter kind. Reuse their secrets when repeating setup."""
        with psycopg.connect(dsn) as db:
            for role in ("catalog_worker", "catalog_maintenance"):
                secret = role.replace("_", "-") + "-db"
                login = "discoveri_local_" + role
                result = output(
                    *self.kubectl,
                    "get",
                    "secret",
                    secret,
                    "--ignore-not-found",
                    "-o",
                    "json",
                )
                if result:
                    previous = base64.b64decode(json.loads(result)["data"]["url"]).decode()
                    password = conninfo_to_dict(previous)["password"]
                else:
                    password = secrets.token_urlsafe(32)
                exists = db.execute(
                    "SELECT 1 FROM pg_roles WHERE rolname = %s", (login,)
                ).fetchone()
                stmt = (
                    "ALTER ROLE {} LOGIN NOINHERIT PASSWORD {}"
                    if exists
                    else "CREATE ROLE {} LOGIN NOINHERIT PASSWORD {}"
                )
                db.execute(sql.SQL(stmt).format(sql.Identifier(login), sql.Literal(password)))
                db.execute(
                    sql.SQL("GRANT {} TO {}").format(sql.Identifier(role), sql.Identifier(login))
                )
                pod_dsn = make_conninfo(dsn, user=login, password=password, host=gateway)
                self.apply(
                    {
                        "apiVersion": "v1",
                        "kind": "Secret",
                        "metadata": {"name": secret},
                        "data": {"url": base64.b64encode(pod_dsn.encode()).decode()},
                    }
                )

    def run_job(self, cron: str, args: list[str] | None = None) -> None:
        job = json.loads(
            output(
                *self.kubectl,
                "create",
                "job",
                "--from=cronjob/" + cron,
                cron,
                "--dry-run=client",
                "-o",
                "json",
            )
        )
        job["metadata"] = {"generateName": cron + "-"}
        if args is not None:
            job["spec"]["template"]["spec"]["containers"][0]["args"] = args
        result = subprocess.run(
            [*self.kubectl, "create", "-f", "-", "-o", "name"],
            input=json.dumps(job),
            capture_output=True,
            check=False,
            text=True,
        )
        if result.returncode:
            raise ValueError(result.stderr.strip())
        ref = result.stdout.strip()
        follow = shlex.join(
            [
                "mise",
                "exec",
                "--",
                *self.kubectl,
                "logs",
                "-f",
                "--pod-running-timeout=10m",
                ref,
            ]
        )
        print(
            f"Created {ref}. Follow progress in another terminal with\n{follow}",
            flush=True,
        )
        if cron == REFRESH:
            print(f"Stop this refresh with task worker:stop -- {ref}", flush=True)
        started = time.monotonic()
        deadline = started + job["spec"]["activeDeadlineSeconds"] + 120
        while time.monotonic() < deadline:
            job_state = output(*self.kubectl, "get", ref, "--ignore-not-found", "-o", "json")
            if not job_state:
                raise ValueError(f"{ref} was removed before reporting completion")
            status = json.loads(job_state).get("status", {})
            for condition in status.get("conditions", []):
                if condition["status"] == "True" and condition["type"] in {
                    "Complete",
                    "Failed",
                }:
                    self.report_job(ref, failed=condition["type"] == "Failed")
                    if condition["type"] == "Failed":
                        raise ValueError(f"{ref} failed: {condition.get('message', '')}")
                    return
            time.sleep(2 if time.monotonic() - started < 60 else 15)
        self.report_job(ref, failed=True)
        raise TimeoutError(f"Timed out waiting for {ref}")

    def report_job(self, ref: str, *, failed: bool) -> None:
        if failed:
            name = ref.split("/", 1)[1]
            columns = (
                "NAME:.metadata.name,PHASE:.status.phase,POD_REASON:.status.reason,"
                "WAITING:.status.containerStatuses[*].state.waiting.reason,"
                "TERMINATED:.status.containerStatuses[*].state.terminated.reason,"
                "EXIT_CODE:.status.containerStatuses[*].state.terminated.exitCode"
            )
            subprocess.run(
                [
                    *self.kubectl,
                    "--request-timeout=10s",
                    "get",
                    "pods",
                    "-l",
                    f"batch.kubernetes.io/job-name={name}",
                    "-o",
                    f"custom-columns={columns}",
                ],
                check=False,
            )
        subprocess.run(
            [*self.kubectl, "--request-timeout=15s", "logs", "--tail=30", ref],
            check=False,
        )

    def stop_refresh(self, requested: str | None) -> None:
        jobs = json.loads(output(*self.kubectl, "get", "jobs", "-o", "json"))["items"]
        active = []
        for job in jobs:
            name = job["metadata"]["name"]
            labels = job["spec"]["template"].get("metadata", {}).get("labels", {})
            finished = any(
                condition["type"] in {"Complete", "Failed"} and condition["status"] == "True"
                for condition in job.get("status", {}).get("conditions", [])
            )
            if (
                name.startswith(REFRESH + "-")
                and labels.get("app.kubernetes.io/name") == REFRESH
                and not finished
            ):
                active.append(name)
        if requested:
            name = requested.removeprefix("job.batch/").removeprefix("job/")
            if name not in active:
                raise ValueError(f"No active local catalog refresh named {name}")
        elif not active:
            print("No active local catalog refresh.")
            return
        elif len(active) > 1:
            raise ValueError(
                "Multiple local refresh Jobs. Pass one to task worker:stop -- JOB: "
                + ", ".join(sorted(active))
            )
        else:
            (name,) = active
        subprocess.run(
            [
                *self.kubectl,
                "delete",
                f"job/{name}",
                "--cascade=foreground",
                "--ignore-not-found",
                "--timeout=90s",
            ],
            check=True,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["setup", "subset", "full", "stop"])
    parser.add_argument("job", nargs="?", help="local refresh Job name for stop")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--snapshot", help="pin an upstream YYYYMMDD-HHMMSS")
    source.add_argument("--offline", help="read this dated subdirectory of the cache")
    parser.add_argument(
        "--release-workers",
        type=int,
        choices=range(1, MAX_RELEASE_WORKERS + 1),
        help="override release normalization processes for this refresh",
    )
    parser.add_argument("--load-method", choices=LOAD_METHODS, help="override the batch transport")
    parser.add_argument("--batch-size", type=int, help="override the entities per database batch")
    args = parser.parse_args()
    date = args.snapshot if args.snapshot is not None else args.offline
    if date is not None and not re.fullmatch(r"[0-9]{8}-[0-9]{6}", date):
        parser.error("expected YYYYMMDD-HHMMSS")
    if args.batch_size is not None and not 1 <= args.batch_size <= MAX_BATCH_SIZE:
        parser.error(f"--batch-size must be between 1 and {MAX_BATCH_SIZE}")
    overrides = [
        (flag, str(value))
        for flag, value in (
            ("--release-workers", args.release_workers),
            ("--load-method", args.load_method),
            ("--batch-size", args.batch_size),
        )
        if value is not None
    ]
    if overrides and args.action not in {"subset", "full"}:
        parser.error(f"{overrides[0][0]} applies to a refresh Job")
    os.environ["KIND_EXPERIMENTAL_PROVIDER"] = "docker"
    cluster = LocalCluster(
        "discoveri-worker", ROOT / ".local/worker-kind", ROOT / ".local/musicbrainz"
    )
    if args.action == "setup":
        cluster.setup(ROOT)
        return
    if args.action == "stop":
        cluster.stop_refresh(args.job)
        return
    if args.job:
        parser.error("a Job name is only used with stop")
    worker_args = ["--mode", args.action, "--cache-dir", "/cache"]
    if args.action == "subset":
        worker_args.extend(["--allowlist", "/worker/artists.yaml"])
    if args.offline:
        worker_args.extend(["--directory", "/cache/" + args.offline])
    elif args.snapshot:
        worker_args.extend(["--snapshot", args.snapshot])
    for flag, value in overrides:
        worker_args.extend([flag, value])
    cluster.run_job(REFRESH, worker_args)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, psycopg.Error, subprocess.CalledProcessError) as error:
        sys.exit(error)
