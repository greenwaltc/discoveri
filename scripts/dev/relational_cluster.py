"""Run the local catalog worker in kind against the development Supabase project."""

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
from urllib.request import Request, urlopen

import psycopg
import yaml
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / ".local/catalog-worker"
CACHE = ROOT / ".local/musicbrainz-core"
IMAGE = "discoveri-catalog-relational-worker:local"
CLUSTER = "discoveri-catalog"
JOB = "catalog-relational-refresh"
EXPIRY = "catalog-relational-expire"
# Supabase 3.2 requires Kong, PostgREST and Auth for the anonymous HTTP fixture checks.
EXCLUDE = "studio,storage-api,realtime,edge-runtime,pg-meta,logflare,vector,mailpit,imgproxy,supavisor"


def output(*command):
    return subprocess.check_output(command, text=True).strip()


def run(*command, data=None):
    subprocess.run(command, input=data, text=True, check=True)


class Local:
    def __init__(self, state=STATE, cache=CACHE, name=CLUSTER, port_base=None):
        self.state = state
        self.cache = cache
        self.name = name
        self.port_base = port_base
        self.supabase_workdir = ROOT if port_base is None else state
        self.supabase = ("supabase", "--workdir", str(self.supabase_workdir))
        self.kube = (
            "kubectl",
            "--kubeconfig",
            str(state / "kubeconfig"),
            "--context",
            f"kind-{name}",
        )

    def has_cluster(self):
        return self.name in output("kind", "get", "clusters").splitlines()

    def database_project(self):
        config = self.supabase_workdir / "supabase/config.toml"
        return tomllib.loads(config.read_text())["project_id"]

    def database(self):
        if self.port_base is not None:
            self.start_disposable_database()
        return json.loads(output(*self.supabase, "status", "-o", "json"))

    def start_disposable_database(self):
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

    def capacity(self, *, recovery, adoption=False):
        # Provisional floors for the local Colima rehearsal. The database and scratch
        # share the Docker VM's disk. Refine these from a completed full rehearsal.
        container = f"supabase_db_{self.database_project()}"
        meminfo = output("docker", "exec", container, "cat", "/proc/meminfo")
        memory = re.search(r"(?m)^MemAvailable:\s+(\d+)", meminfo)
        if memory is None:
            raise ValueError("Could not read available Colima VM memory.")
        available = int(memory.group(1))
        filesystem = output(
            "docker",
            "exec",
            container,
            "df",
            "-Pk",
            "/var/lib/postgresql/data",
        )
        free = int(filesystem.splitlines()[-1].split()[3])
        # Adoption runs the destination checks without starting scratch PostgreSQL.
        required_memory = (2 if adoption else 3) * 1024**2
        required_disk = (24 if recovery else 40) * 1024**2
        print(
            f"Docker host capacity (provisional): available memory {available / 1024**2:.1f}/"
            f"{required_memory / 1024**2:.0f} GiB required, Docker disk {free / 1024**2:.1f}/"
            f"{required_disk / 1024**2:.0f} GiB required",
            flush=True,
        )
        if available < required_memory or free < required_disk:
            raise ValueError(
                "Insufficient Docker host headroom. Free memory or disk before retrying."
            )

    def status(self):
        try:
            settings = json.loads(output(*self.supabase, "status", "-o", "json"))
        except subprocess.CalledProcessError:
            print("Local Supabase database unavailable")
            return None
        with psycopg.connect(
            settings["DB_URL"],
            options="-c default_transaction_read_only=on",
            connect_timeout=5,
            row_factory=dict_row,
        ) as db:
            row = db.execute("""
                SELECT a.generation_id AS active_generation, r.id AS candidate, r.snapshot,
                    r.status, r.report, to_jsonb(p) AS preparation,
                    (SELECT v.revision FROM catalog.ranking_revisions AS v
                     WHERE v.generation_id = a.generation_id AND v.selected) AS active_ranking_revision,
                    (SELECT to_jsonb(v) FROM catalog.ranking_revisions AS v
                     WHERE v.generation_id = r.id ORDER BY v.revision DESC LIMIT 1) AS ranking_progress,
                    (SELECT to_jsonb(c) || jsonb_build_object(
                        'groups', (SELECT jsonb_object_agg(g.group_name, to_jsonb(g) - 'generation_id')
                                   FROM ingestion.release_context_groups AS g
                                   WHERE g.generation_id = c.generation_id)
                    ) FROM catalog.release_contexts AS c
                     WHERE c.generation_id = a.generation_id AND c.backfill) AS active_release_context,
                    (SELECT jsonb_object_agg(g.group_name, jsonb_build_object(
                        'next_source_id', g.next_id, 'last_source_id', g.last_id,
                        'committed_rows', g.emitted, 'updated_at', g.updated_at
                    )) FROM ingestion.relational_load_groups AS g
                     WHERE g.generation_id = r.id) AS load_progress,
                    (SELECT jsonb_build_object(
                        'phase', 'legacy_adoption',
                        'elapsed_seconds', floor(extract(epoch FROM clock_timestamp() - s.query_start)),
                        'wait_type', s.wait_event_type, 'wait_event', s.wait_event
                    ) FROM pg_stat_activity AS s
                    WHERE s.application_name = 'catalog-relational-worker'
                      AND s.datname = current_database() AND s.state = 'active'
                      AND s.query LIKE 'SELECT ingestion.adopt_relational_load(%'
                    ORDER BY s.query_start LIMIT 1) AS adoption_activity, EXISTS (
                        SELECT FROM pg_locks WHERE locktype = 'advisory' AND classid = 1835102825
                            AND objid = 1 AND objsubid = 2 AND granted
                    ) AS import_locked
                FROM (SELECT 1) AS singleton
                LEFT JOIN catalog.active_generation a ON a.singleton
                LEFT JOIN LATERAL (SELECT * FROM ingestion.runs ORDER BY id DESC LIMIT 1) r ON true
                LEFT JOIN ingestion.relational_preparation p ON p.generation_id = r.id
                """).fetchone()
        if (
            row is not None
            and row["status"] in ("loading", "ready")
            and not row["import_locked"]
        ):
            row["interrupted"] = True
        print(
            json.dumps(
                {
                    "project": self.database_project(),
                    "cluster": self.name,
                    "api": settings["API_URL"],
                    "catalog": row,
                },
                default=str,
            )
        )
        return settings

    def verify_release_context(self, settings, target, snapshot):
        with psycopg.connect(
            settings["DB_URL"],
            options="-c default_transaction_read_only=on",
            connect_timeout=5,
        ) as db:
            active = db.execute(
                """
                SELECT a.generation_id
                FROM catalog.active_generation AS a
                JOIN ingestion.runs AS r ON r.id = a.generation_id
                JOIN catalog.release_contexts AS c USING (generation_id)
                JOIN catalog.ranking_revisions AS v USING (generation_id)
                WHERE a.generation_id = %s AND r.snapshot = %s AND r.status = 'published'
                  AND c.selected AND v.revision = 1 AND v.selected
                """,
                (target, snapshot),
            ).fetchone()
        if active is None:
            raise ValueError(
                f"Ranking revision 1 is not active for generation {target}, snapshot {snapshot}"
            )
        print(f"Verified ranking revision 1 for active generation {target}, snapshot {snapshot}")

    def verify_publication(self, ref, settings):
        # The terminal worker event identifies this Job, independently of other ledger entries.
        logs = output(*self.kube, "logs", "--tail=30", ref)
        terminal = [
            event
            for line in logs.splitlines()
            if line.startswith("{")
            and (event := json.loads(line)).get("event_name")
            in ("catalog.published", "catalog.already_published")
        ]
        if not terminal:
            raise ValueError(f"{ref} completed without a publication result")
        result = terminal[-1]["attributes"]
        replay = terminal[-1]["event_name"] == "catalog.already_published"
        with psycopg.connect(
            settings["DB_URL"],
            options="-c default_transaction_read_only=on",
            connect_timeout=5,
        ) as db:
            published, active = db.execute(
                """
                SELECT status = 'published', (SELECT generation_id FROM catalog.active_generation)
                FROM ingestion.runs WHERE id = %s
                """,
                (result["generation"],),
            ).fetchone()
            if not published:
                raise ValueError(
                    "Worker publication is missing from the destination ledger"
                )
            if (
                replay and active != result["generation"]
            ):
                print(
                    f"Published replay generation {result['generation']}, active generation {active}"
                )
                return
            if active != result["generation"]:
                raise ValueError(
                    f"Publication committed for {result['generation']}, active is {active}"
                )
            candidates = db.execute(
                """
                SELECT g.kind, e.display_name, coalesce(r.recording_mbid, e.mbid)::text
                FROM (VALUES ('artists', 'artist'), ('albums', 'album'), ('songs', 'song'))
                     AS g(group_name, kind)
                CROSS JOIN LATERAL (
                    SELECT display_name, mbid FROM catalog.entities
                    WHERE generation_id = %s AND group_name = g.group_name
                      AND char_length(btrim(display_name)) BETWEEN 2 AND 128
                    ORDER BY mbid LIMIT 12
                ) AS e
                LEFT JOIN catalog.published_canonical AS c ON c.generation_id = %s
                LEFT JOIN catalog.canonical_recordings AS r
                  ON r.revision_id = c.revision_id AND r.source_mbid = e.mbid AND g.kind = 'song'
                """,
                (active, active),
            ).fetchall()
        if not replay:
            self.verify_release_context(settings, active, result["snapshot"])
        remaining = {"artist", "album", "song"}
        for kind, name, mbid in candidates:
            if kind not in remaining:
                continue
            request = Request(
                settings["API_URL"] + "/rest/v1/rpc/search_catalog_v1",
                data=json.dumps({"query_text": name, "result_limit": 20}).encode(),
                headers={
                    "apikey": settings["PUBLISHABLE_KEY"],
                    "Content-Type": "application/json",
                },
            )
            with urlopen(request, timeout=10) as response:
                if any(
                    hit["mbid"] == mbid and hit["type"] == kind
                    for hit in json.load(response)["results"]
                ):
                    remaining.remove(kind)
        if remaining:
            raise ValueError(
                f"Generation {active} published but search did not verify {', '.join(sorted(remaining))}"
            )
        print(
            f"Verified active generation {active} through anonymous search for all three groups"
        )

    def setup(self, *, check_capacity=False, recovery=False, adoption=False):
        status = self.database()
        if check_capacity:
            self.capacity(recovery=recovery, adoption=adoption)
        self.state.mkdir(parents=True, exist_ok=True)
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
                        ROOT / "services/catalog-relational-worker/artists.yaml"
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
        # Keep each scoped database login's password in kind only.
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
        if self.port_base is not None and (self.state / "supabase/config.toml").is_file():
            run(*self.supabase, "stop")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=[
            "full",
            "subset",
            "status",
            "logs",
            "stop",
            "shutdown",
            "expire",
            "recover",
            "adopt",
            "inspect",
            "backfill-release-context",
        ],
    )
    parser.add_argument("job", nargs="?")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--snapshot")
    source.add_argument("--offline")
    parser.add_argument("--generation", type=int)
    parser.add_argument("--canonical-archive", help="canonical archive filename under the local worker cache")
    parser.add_argument("--canonical-sha256")
    parser.add_argument(
        "--counts", type=int, nargs=3, metavar=("ARTISTS", "ALBUMS", "SONGS")
    )
    args = parser.parse_args()
    if bool(args.canonical_archive) != bool(args.canonical_sha256) or (
        args.canonical_archive and (
            args.action not in ("full", "subset", "recover")
            or not re.fullmatch(r"[a-zA-Z0-9._-]+\.tar\.zst", args.canonical_archive)
            or not re.fullmatch(r"[a-f0-9]{64}", args.canonical_sha256)
        )
    ):
        parser.error("Supply a canonical archive filename and its SHA-256 with a refresh")
    backfill_context = args.action == "backfill-release-context"
    recovery = args.action in ("inspect", "recover", "adopt")
    if args.action == "adopt":
        if not args.counts or any(count < 1 for count in args.counts):
            parser.error(
                "adopt requires --counts ARTISTS ALBUMS SONGS with positive totals"
            )
    elif args.counts is not None:
        parser.error("--counts applies only to adopt")
    if (recovery or backfill_context) and (not args.generation or args.generation < 1 or not args.offline):
        parser.error(f"{args.action} requires --generation and --offline")
    if not (recovery or backfill_context) and args.generation is not None:
        parser.error("--generation applies to recovery or release-context backfill")
    if args.action in ("stop", "logs") and not args.job:
        parser.error("pass a relational refresh Job name")
    if args.action not in ("stop", "logs") and args.job:
        parser.error("a Job name applies only to stop and logs")
    date = args.snapshot or args.offline
    if date and (
        args.action not in ("full", "subset", "inspect", "recover", "adopt", "backfill-release-context")
        or not re.fullmatch(r"[0-9]{8}-[0-9]{6}", date)
    ):
        parser.error("use a YYYYMMDD-HHMMSS snapshot with full or subset")
    os.environ["KIND_EXPERIMENTAL_PROVIDER"] = "docker"
    local = Local()
    if args.action == "shutdown":
        local.shutdown()
    elif args.action == "status":
        local.status()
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
        local.setup(
            check_capacity=backfill_context or args.action in ("full", "recover", "adopt"),
            recovery=recovery,
            adoption=args.action == "adopt",
        )
        worker = [
            "--mode",
            "full" if recovery or backfill_context else args.action,
            "--cache-dir",
            "/cache",
        ]
        if backfill_context or args.action in ("full", "recover", "adopt"):
            worker += ["--minimum-available-memory-mib", "768"]
        if backfill_context:
            worker += ["--backfill-release-context", str(args.generation)]
        if recovery:
            worker += ["--generation", str(args.generation)]
            if args.action == "inspect":
                worker += ["--inspect"]
            if args.action == "adopt":
                worker += ["--adopt-counts", *map(str, args.counts)]
        if args.action == "subset":
            worker += ["--allowlist", "/allowlist/artists.yaml"]
        if date:
            worker += ["--offline" if args.offline else "--snapshot", date]
        if args.canonical_archive:
            worker += ["--canonical-archive", f"/cache/{args.canonical_archive}",
                       "--canonical-sha256", args.canonical_sha256]
        ref = local.create_job(worker)
        local.wait(ref)
        if args.action != "inspect":
            settings = local.status()
            if settings is None:
                raise ValueError(
                    "Could not verify publication because the database is unavailable"
                )
            if backfill_context:
                local.verify_release_context(settings, args.generation, args.offline)
            else:
                local.verify_publication(ref, settings)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, psycopg.Error, subprocess.CalledProcessError) as error:
        sys.exit(error)
