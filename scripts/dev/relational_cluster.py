"""Own the relational-only local Supabase project, kind cluster and refresh Job."""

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
import tomllib
from pathlib import Path

import psycopg
import yaml
from psycopg import sql
from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / ".local/relational"
CACHE = ROOT / ".local/musicbrainz-core"
IMAGE = "discoveri-catalog-relational-worker:local"
PROJECT = "discoveri-relational"
JOB = "catalog-relational-refresh"
EXPIRY = "catalog-relational-expire"
# Supabase 3.2 requires Kong, PostgREST and Auth for the anonymous HTTP fixture checks.
EXCLUDE = "studio,storage-api,realtime,edge-runtime,pg-meta,logflare,vector,mailpit,imgproxy,supavisor"


def output(*command):
    return subprocess.check_output(command, text=True).strip()


def run(*command, data=None):
    subprocess.run(command, input=data, text=True, check=True)


class Local:
    def __init__(self, state=STATE, cache=CACHE, name=PROJECT, port_base=55320):
        self.state = state
        self.cache = cache
        self.name = name
        self.port_base = port_base
        self.supabase = ("supabase", "--workdir", str(state))
        self.kube = (
            "kubectl",
            "--kubeconfig",
            str(state / "kubeconfig"),
            "--context",
            f"kind-{name}",
        )

    def has_cluster(self):
        return self.name in output("kind", "get", "clusters").splitlines()

    def database(self):
        config = self.state / "supabase/config.toml"
        config.parent.mkdir(parents=True, exist_ok=True)
        migrations = config.parent / "migrations"
        if not migrations.exists():
            migrations.symlink_to(
                ROOT / "supabase/migrations", target_is_directory=True
            )
        postgres_major = tomllib.loads((ROOT / "supabase/config.toml").read_text())[
            "db"
        ]["major_version"]
        config.write_text(
            f'project_id = "{self.name}"\n'
            f"[api]\nport = {self.port_base + 1}\n"
            f"[db]\nport = {self.port_base + 2}\nshadow_port = {self.port_base}\n"
            f"major_version = {postgres_major}\n[db.seed]\nenabled = false\n"
            "[local_smtp]\nenabled = false\n"
        )
        subprocess.run(
            [*self.supabase, "start", "-x", EXCLUDE],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        run(*self.supabase, "migration", "up")
        return json.loads(output(*self.supabase, "status", "-o", "json"))

    def setup(self):
        status = self.database()
        self.cache.mkdir(parents=True, exist_ok=True)
        if not self.has_cluster():
            config = yaml.safe_load(
                (ROOT / "infrastructure/local/kind-worker.yaml").read_text()
            )
            config["nodes"][0]["extraMounts"][0]["hostPath"] = str(self.cache)
            run(
                "kind",
                "create",
                "cluster",
                "--name",
                self.name,
                "--kubeconfig",
                self.kube[2],
                "--config",
                "-",
                "--wait",
                "180s",
                data=yaml.safe_dump(config),
            )
        else:
            run(
                "kind",
                "export",
                "kubeconfig",
                "--name",
                self.name,
                "--kubeconfig",
                self.kube[2],
            )
        uid, gid = os.getuid() or 65532, os.getgid() or 65532
        run(
            "docker",
            "exec",
            "--user",
            f"{uid}:{gid}",
            f"{self.name}-control-plane",
            "test",
            "-w",
            "/discoveri/musicbrainz",
        )
        run(
            "docker",
            "build",
            "-t",
            IMAGE,
            str(ROOT / "services/catalog-relational-worker"),
        )
        run("kind", "load", "docker-image", "--name", self.name, IMAGE)
        network = json.loads(output("docker", "network", "inspect", "kind"))[0]
        gateway = next(
            row["Gateway"]
            for row in network["IPAM"]["Config"]
            if "." in row.get("Gateway", "")
        )
        self.secret(status["DB_URL"], gateway, "worker")
        self.secret(status["DB_URL"], gateway, "maintenance")
        self.apply(
            {
                "apiVersion": "v1",
                "kind": "ConfigMap",
                "metadata": {"name": "relational-artist-allowlist"},
                "data": {
                    "artists.yaml": (
                        ROOT / "services/catalog-worker/artists.yaml"
                    ).read_text()
                },
            }
        )
        overlay = ROOT / "deploy/kubernetes/relational-overlays/local"
        for manifest in yaml.safe_load_all(output("kustomize", "build", str(overlay))):
            if manifest["metadata"]["name"] == JOB:
                spec = manifest["spec"]["jobTemplate"]["spec"]["template"]["spec"]
                spec["securityContext"].update(runAsUser=uid, runAsGroup=gid)
            self.apply(manifest)

    def apply(self, manifest):
        run(
            *self.kube,
            "apply",
            "--server-side",
            "--field-manager=discoveri-local",
            "-f",
            "-",
            data=json.dumps(manifest),
        )

    def secret(self, dsn, gateway, purpose):
        # Login is scoped to the separate local destination. Keep its password in kind only.
        name = f"catalog-relational-{purpose}-db"
        login = f"discoveri_relational_{purpose}"
        role = f"catalog_{purpose}"
        previous = output(
            *self.kube, "get", "secret", name, "--ignore-not-found", "-o", "json"
        )
        with psycopg.connect(dsn) as db:
            exists = db.execute(
                "SELECT FROM pg_roles WHERE rolname = %s", (login,)
            ).fetchone()
            if previous and exists is not None:
                return
            password = secrets.token_urlsafe(32)
            action = (
                sql.SQL("ALTER ROLE") if exists is not None else sql.SQL("CREATE ROLE")
            )
            db.execute(
                sql.SQL("{} {} LOGIN NOINHERIT PASSWORD {}").format(
                    action, sql.Identifier(login), sql.Literal(password)
                )
            )
            db.execute(
                sql.SQL("GRANT {} TO {}").format(
                    sql.Identifier(role), sql.Identifier(login)
                )
            )
        pod_dsn = make_conninfo(dsn, host=gateway, user=login, password=password)
        self.apply(
            {
                "apiVersion": "v1",
                "kind": "Secret",
                "metadata": {"name": name},
                "data": {"url": base64.b64encode(pod_dsn.encode()).decode()},
            }
        )

    def create_job(self, args=None, cron=JOB):
        obj = json.loads(
            output(
                *self.kube,
                "create",
                "job",
                f"--from=cronjob/{cron}",
                cron,
                "--dry-run=client",
                "-o",
                "json",
            )
        )
        obj["metadata"] = {
            "generateName": f"{cron}-",
            "labels": {"app.kubernetes.io/name": cron},
        }
        if args is not None:
            obj["spec"]["template"]["spec"]["containers"][0]["args"] = args
        result = subprocess.run(
            [*self.kube, "create", "-f", "-", "-o", "name"],
            input=json.dumps(obj),
            capture_output=True,
            text=True,
            check=True,
        )
        ref = result.stdout.strip()
        print(f"Created {ref}", flush=True)
        if cron == JOB:
            print(f"Stop with task relational:stop -- {ref}", flush=True)
        print(
            shlex.join(
                [
                    "mise",
                    "exec",
                    "--",
                    *self.kube,
                    "logs",
                    "-f",
                    "--pod-running-timeout=10m",
                    ref,
                ]
            ),
            flush=True,
        )
        return ref

    def wait(self, ref):
        deadline = time.monotonic() + 259320
        while time.monotonic() < deadline:
            result = output(*self.kube, "get", ref, "--ignore-not-found", "-o", "json")
            if not result:
                raise ValueError(f"{ref} was removed before completion")
            conditions = json.loads(result).get("status", {}).get("conditions", [])
            for condition in conditions:
                if condition["status"] != "True" or condition["type"] not in (
                    "Complete",
                    "Failed",
                ):
                    continue
                subprocess.run([*self.kube, "logs", "--tail=30", ref], check=False)
                if condition["type"] == "Complete":
                    return
                subprocess.run(
                    [
                        *self.kube,
                        "get",
                        "pods",
                        "-l",
                        f"batch.kubernetes.io/job-name={ref.split('/')[-1]}",
                        "-o",
                        "wide",
                    ],
                    check=False,
                )
                raise ValueError(f"{ref} failed: {condition.get('message', '')}")
            time.sleep(2)
        raise TimeoutError(f"Timed out waiting for {ref}")

    @staticmethod
    def job_name(ref):
        name = ref.split("/")[-1]
        if not re.fullmatch(f"{JOB}-[a-z0-9]+", name):
            raise ValueError(
                "Pass a relational refresh Job name from relational:status"
            )
        return name

    def stop(self, ref):
        name = self.job_name(ref)
        run(
            *self.kube,
            "delete",
            f"job/{name}",
            "--cascade=foreground",
            "--ignore-not-found",
            "--timeout=90s",
        )

    def shutdown(self):
        if self.has_cluster():
            run(
                "kind",
                "delete",
                "cluster",
                "--name",
                self.name,
                "--kubeconfig",
                self.kube[2],
            )
        if (self.state / "supabase/config.toml").is_file():
            run(*self.supabase, "stop")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=["full", "subset", "status", "logs", "stop", "shutdown", "expire"],
    )
    parser.add_argument("job", nargs="?")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--snapshot")
    source.add_argument("--offline")
    args = parser.parse_args()
    if args.action in ("stop", "logs") and not args.job:
        parser.error("pass a relational refresh Job name")
    if args.action not in ("stop", "logs") and args.job:
        parser.error("a Job name applies only to stop and logs")
    date = args.snapshot or args.offline
    if date and (
        args.action not in ("full", "subset")
        or not re.fullmatch(r"[0-9]{8}-[0-9]{6}", date)
    ):
        parser.error("use a YYYYMMDD-HHMMSS snapshot with full or subset")
    os.environ["KIND_EXPERIMENTAL_PROVIDER"] = "docker"
    local = Local()
    if args.action == "shutdown":
        local.shutdown()
    elif args.action == "status":
        if local.has_cluster():
            run(*local.kube, "get", "jobs", "-l", "app.kubernetes.io/name=" + JOB)
        else:
            print("No local relational kind cluster")
    elif args.action == "logs":
        run(
            *local.kube,
            "logs",
            "-f",
            "--pod-running-timeout=10m",
            f"job/{local.job_name(args.job)}",
        )
    elif args.action == "stop":
        if local.has_cluster():
            local.stop(args.job)
    elif args.action == "expire":
        local.setup()
        local.wait(local.create_job(cron=EXPIRY))
    else:
        local.setup()
        worker = ["--mode", args.action, "--cache-dir", "/cache"]
        if args.action == "subset":
            worker += ["--allowlist", "/allowlist/artists.yaml"]
        if date:
            worker += ["--offline" if args.offline else "--snapshot", date]
        local.wait(local.create_job(worker))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, psycopg.Error, subprocess.CalledProcessError) as error:
        sys.exit(error)
