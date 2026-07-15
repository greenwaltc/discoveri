# discoveri

A music discovery project. The end goal is an API that takes artists as input and returns *undiscovered* artists — similar artists you likely haven't heard of — with a mobile UI on top of it eventually.

The project builds on [ListenBrainz](https://listenbrainz.org/) and [MusicBrainz](https://musicbrainz.org/) open data. The core of the repo today is a crawler that constructs a local artist similarity graph from the ListenBrainz labs API and stores it in PostgreSQL. The recommendation API endpoint and mobile frontend are future work (see `objectives.md`).

## Repository layout

| Path | Description |
|------|-------------|
| `listenbrainz_graph/` | **The main application.** A restart-safe Python worker that crawls the ListenBrainz artist similarity API and maintains a graph of artists and similarity edges in PostgreSQL. Has its own [README](listenbrainz_graph/README.md) with full setup, configuration, and usage docs. |
| `musicbrainz-docker/` | Git submodule of the official [MusicBrainz Docker](https://github.com/metabrainz/musicbrainz-docker) stack, configured here as a database-only mirror. |
| `discoveri/` | Supporting infrastructure: a standalone Postgres container for MusicBrainz dumps (`docker-compose.yml`), an `mbslave` config, and a Jupyter notebook (`guide.ipynb`) for processing ListenBrainz listen dumps with PySpark and Google Cloud Storage. |
| `listenbrainz/` | Task/Makefile helpers for cloning and running the upstream [listenbrainz-server](https://github.com/metabrainz/listenbrainz-server) and its Spark stack locally. |
| `objectives.md` | High-level project goals. |
| `requirements.txt` | Python dependencies for the notebook / Spark experiments (PySpark, mbdata, GCS, Jupyter). |

## Quick start: the graph crawler

The crawler is the piece you most likely want to run. It requires Python 3 and a PostgreSQL database, and uses [Task](https://taskfile.dev/) as its command runner.

```bash
cd listenbrainz_graph

# Install dependencies into a local virtualenv
python3 -m venv .venv
task install

# Configure (database credentials, ListenBrainz API settings, etc.)
cp .env.example .env
# edit .env

# Create the database schema
psql -d discoveri_listenbrainz_graph -f sql/001_init.sql
psql -d discoveri_listenbrainz_graph -f sql/002_artist_metadata.sql

# Run the worker
task run-worker        # continuous crawl loop
task run-worker-once   # process a single job, then exit
```

Useful helpers:

```bash
task search-artist -- radiohead   # look up an artist MBID by name
task fetch-once -- <mbid>         # fetch similar artists for one MBID
./.venv/bin/python scripts/inspect_metrics.py   # crawl/graph metrics
```

Tests run offline (in-memory SQLite, no Postgres needed):

```bash
task test      # full unittest suite
task verify    # compile check + tests
task coverage  # coverage report
```

See [`listenbrainz_graph/README.md`](listenbrainz_graph/README.md) for the full list of configuration variables and tasks.

## Supporting infrastructure

These pieces are optional and support data experiments; the crawler above talks directly to the public ListenBrainz labs API and does not depend on them.

**MusicBrainz mirror** (submodule):

```bash
git submodule update --init musicbrainz-docker
cd musicbrainz-docker
docker compose build
docker compose run --rm musicbrainz createdb.sh -fetch
docker compose up -d
```

**Local ListenBrainz server + Spark** (clones the upstream repo):

```bash
cd listenbrainz
task clone-listenbrainz-server
task copy-server-configs
task copy-spark-configs
task cold-start
```

**Notebook environment** (PySpark / GCS dump processing, from the repo root):

```bash
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
```

Then open `discoveri/guide.ipynb`.

## Roadmap

1. ~~Build a local artist similarity graph from ListenBrainz data~~ (the `listenbrainz_graph` crawler)
2. An API endpoint: artists in, undiscovered artists out
3. A mobile UI that consumes that API

Design notes and progress live in `listenbrainz_graph/Roadmap.md` and related docs.
