# Codebase Class Diagram

This document captures the current Python codebase shape for the non-test runtime code under `app/` and `scripts/`.

Scope notes:

- Included: Python modules in `app/` and CLI entry points in `scripts/`
- Excluded: `tests/`, `sql/001_init.sql`, `Taskfile.yml`, and other non-Python assets
- Underscore-prefixed helpers are included in the method inventory for completeness

## Mermaid Class Diagram

```mermaid
classDiagram
    class ConfigModule {
        +load_settings(env_file)
        +get_settings()
        -_as_bool(value, default)
        -_as_int(value, default)
        -_as_float(value, default)
    }

    class Settings {
        +app_env: str
        +log_level: str
        +listenbrainz_base_url: str
        +request_timeout_seconds: float
        +request_max_retries: int
        +request_backoff_seconds: float
        +request_min_interval_seconds: float
        +worker_id: str
        +poll_interval_seconds: float
        +db_host: str
        +db_port: int
        +db_name: str
        +db_user: str
        +db_password: str
        +db_sslmode: str
        +database_dsn()
    }

    class DbModule {
        +connect(settings)
        +create_in_memory_connection(schema_path)
        +open_cursor(connection)
        +get_connection(settings)
        +transaction(connection)
        +ping(settings)
        +apply_sql_file(path, settings)
        +apply_sql_file_to_connection(connection, path)
        +is_sqlite_connection(connection)
        +translate_postgres_sql_to_sqlite(sql)
    }

    class SimilarArtist {
        +artist_mbid: UUID
        +score: float
        +rank: int
        +artist_name: str
        +raw_payload: dict
    }

    class SimilarArtistsResponse {
        +artist_mbid: UUID
        +similar_artists: list
        +fetched_at: datetime
        +algorithm: str
        +raw_payload: dict
    }

    class FetchRunRecord {
        +id: int
        +artist_mbid: UUID
        +status: str
        +started_at: datetime
        +finished_at: datetime
    }

    class ListenBrainzAPIError

    class ListenBrainzAPIClient {
        +__init__(settings, session)
        +fetch_similar_artists(artist_mbid, algorithm)
        -_respect_rate_limit()
        -_get_similar_artists(artist_mbid, algorithm)
        -_normalize_response(artist_mbid, payload, algorithm)
        +_extract_neighbors(payload)$
        +_coerce_float(value)$
        +_coerce_int(value)$
    }

    class ApiModule {
        +fingerprint_response(payload)
        +serialize_similar_artists_response(response)
    }

    class MusicBrainzArtistSearchResult {
        +mbid: str
        +name: str
        +score: int
        +disambiguation: str
        +country: str
        +artist_type: str
        +raw_payload: dict
    }

    class MusicBrainzClient {
        +__init__(session, base_url, user_agent, timeout_seconds)
        +search_artists(search_text, limit)
    }

    class MusicBrainzModule {
        +build_artist_search_query(search_text)
        +escape_lucene_term(value)
        +normalize_artist_search_result(payload)
        +format_artist_search_results(results)
        -_coerce_int(value)
    }

    class ArtistRepository {
        +__init__(connection)
        +upsert_artist(artist_mbid, discovery_depth, crawl_status, priority_score)
        +upsert_artists(artist_mbids, discovery_depth, crawl_status, priority_score)
        +list_existing_artist_mbids(artist_mbids)
        +get_artist(artist_mbid)
        +mark_fetch_succeeded(artist_mbid, changed)
    }

    class SimilarityEdgeRepository {
        +__init__(connection)
        +upsert_edges(source_artist_mbid, neighbors)
        +list_edges_for_source(source_artist_mbid)
        +list_active_edges_for_source(source_artist_mbid)
        +mark_edges_missing(source_artist_mbid, target_artist_mbids, retire_after_misses)
    }

    class CrawlQueueRepository {
        +__init__(connection)
        +enqueue_artist(artist_mbid, job_type, priority, payload)
        +list_jobs_for_artist(artist_mbid)
    }

    class FetchRunRepository {
        +__init__(connection)
        +start_run(artist_mbid)
        +finish_run(run_id, status, neighbor_count, error_message, http_status, response_fingerprint)
        +get_run(run_id)
    }

    class EdgeClassification {
        +new_edge_mbids: tuple
        +unchanged_edge_mbids: tuple
        +changed_edge_mbids: tuple
        +missing_edge_mbids: tuple
    }

    class ReconciliationResult {
        +artist_mbid: UUID
        +fetch_run_id: int
        +neighbor_count: int
        +source_artist_changed: bool
        +discovered_artist_mbids: tuple
        +enqueued_artist_mbids: tuple
        +new_edge_mbids: tuple
        +unchanged_edge_mbids: tuple
        +changed_edge_mbids: tuple
        +missing_edge_mbids: tuple
        +retired_edge_mbids: tuple
    }

    class ReconcileModule {
        +prepare_neighbors_for_reconciliation(source_artist_mbid, neighbors)
        +classify_similarity_edges(existing_active_edges, fetched_neighbors)
        +reconcile_similar_artists_response(connection, response, source_discovery_depth, enqueue_discovered_artists, discovery_job_type, discovery_priority, retire_after_misses, fetch_run_id)
        -_edge_matches(existing_edge, fetched_neighbor)
        -_resolve_source_depth(source_artist, source_discovery_depth)
        -_resolve_retired_edges(connection, source_artist_mbid, missing_edge_mbids)
        -_is_edge_active(edge)
    }

    class FetchOnceModule {
        +limit_similar_artists_response(response, max_neighbors)
        +fetch_once_payload(client, artist_mbid, max_neighbors)
        +fetch_once_json(client, artist_mbid, max_neighbors)
        +fetch_once_with_in_memory_persistence(client, artist_mbid, max_neighbors)
        +fetch_once_with_in_memory_persistence_json(client, artist_mbid, max_neighbors)
        -_fetch_one_row(connection, sql, parameters)
        -_fetch_all_rows(connection, sql, parameters)
    }

    class FetchArtistOnceScript {
        +parse_args()
        +main()
    }

    class SearchArtistMBIDsScript {
        +parse_args()
        +main()
    }

    ConfigModule --> Settings : builds
    DbModule ..> Settings : uses
    ListenBrainzAPIClient --> Settings : uses
    ListenBrainzAPIClient --> SimilarArtistsResponse : returns
    SimilarArtistsResponse --> SimilarArtist : contains
    ApiModule ..> SimilarArtistsResponse : serializes
    MusicBrainzClient --> MusicBrainzArtistSearchResult : returns
    MusicBrainzModule --> MusicBrainzArtistSearchResult : builds
    ArtistRepository ..> DbModule : uses
    SimilarityEdgeRepository ..> DbModule : uses
    CrawlQueueRepository ..> DbModule : uses
    FetchRunRepository ..> DbModule : uses
    ReconcileModule --> EdgeClassification : returns
    ReconcileModule --> ReconciliationResult : returns
    ReconcileModule ..> SimilarArtistsResponse : reconciles
    ReconcileModule ..> ArtistRepository : uses
    ReconcileModule ..> SimilarityEdgeRepository : uses
    ReconcileModule ..> CrawlQueueRepository : uses
    ReconcileModule ..> FetchRunRepository : uses
    ReconcileModule ..> ApiModule : fingerprints
    FetchOnceModule ..> ListenBrainzAPIClient : uses
    FetchOnceModule ..> ReconcileModule : uses
    FetchOnceModule ..> DbModule : uses
    FetchArtistOnceScript ..> ListenBrainzAPIClient : creates
    FetchArtistOnceScript ..> FetchOnceModule : uses
    SearchArtistMBIDsScript ..> MusicBrainzClient : creates
    SearchArtistMBIDsScript ..> MusicBrainzModule : formats
```

## Method And Function Inventory

### `app/__init__.py`

No runtime classes or functions. This file is currently only a package marker.

### `app/config.py`

#### Class: `Settings`

- `database_dsn(self) -> str`

#### Functions

- `_as_bool(value: str | None, default: bool) -> bool`
- `_as_int(value: str | None, default: int) -> int`
- `_as_float(value: str | None, default: float) -> float`
- `load_settings(env_file: str | Path | None = None) -> Settings`
- `get_settings() -> Settings`

### `app/db.py`

#### Functions

- `connect(settings: Settings | None = None) -> psycopg.Connection`
- `create_in_memory_connection(schema_path: str | Path | None = None) -> sqlite3.Connection`
- `open_cursor(connection: psycopg.Connection | sqlite3.Connection) -> Iterator[psycopg.Cursor | sqlite3.Cursor]`
- `get_connection(settings: Settings | None = None) -> Iterator[psycopg.Connection]`
- `transaction(connection: psycopg.Connection | sqlite3.Connection) -> Iterator[psycopg.Connection | sqlite3.Connection]`
- `ping(settings: Settings | None = None) -> None`
- `apply_sql_file(path: str, settings: Settings | None = None) -> None`
- `apply_sql_file_to_connection(connection: psycopg.Connection | sqlite3.Connection, path: str) -> None`
- `is_sqlite_connection(connection: psycopg.Connection | sqlite3.Connection) -> bool`
- `translate_postgres_sql_to_sqlite(sql: str) -> str`

### `app/models.py`

#### Dataclass: `SimilarArtist`

Fields:

- `artist_mbid: UUID`
- `score: float | None`
- `rank: int | None`
- `artist_name: str | None`
- `raw_payload: dict[str, Any]`

#### Dataclass: `SimilarArtistsResponse`

Fields:

- `artist_mbid: UUID`
- `similar_artists: list[SimilarArtist]`
- `fetched_at: datetime`
- `algorithm: str | None`
- `raw_payload: dict[str, Any]`

#### Dataclass: `FetchRunRecord`

Fields:

- `id: int`
- `artist_mbid: UUID`
- `status: str`
- `started_at: datetime | None`
- `finished_at: datetime | None`

### `app/api.py`

#### Class: `ListenBrainzAPIError`

- Custom exception type with no custom methods beyond inheritance.

#### Class: `ListenBrainzAPIClient`

- `__init__(settings: Settings | None = None, session: requests.Session | None = None) -> None`
- `fetch_similar_artists(artist_mbid: UUID, *, algorithm: str = DEFAULT_SIMILAR_ARTIST_ALGORITHM) -> SimilarArtistsResponse`
- `_respect_rate_limit(self) -> None`
- `_get_similar_artists(self, artist_mbid: UUID, *, algorithm: str) -> dict[str, Any] | list[Any]`
- `_normalize_response(self, artist_mbid: UUID, payload: dict[str, Any] | list[Any], *, algorithm: str) -> SimilarArtistsResponse`
- `_extract_neighbors(payload: dict[str, Any] | list[Any]) -> list[Any]`
- `_coerce_float(value: Any) -> float | None`
- `_coerce_int(value: Any) -> int | None`

#### Functions

- `fingerprint_response(payload: Any) -> str`
- `serialize_similar_artists_response(response: SimilarArtistsResponse) -> list[dict[str, Any]]`

### `app/musicbrainz.py`

#### Dataclass: `MusicBrainzArtistSearchResult`

Fields:

- `mbid: str`
- `name: str`
- `score: int | None`
- `disambiguation: str | None`
- `country: str | None`
- `artist_type: str | None`
- `raw_payload: dict[str, Any]`

#### Class: `MusicBrainzClient`

- `__init__(session: requests.Session | None = None, base_url: str = MUSICBRAINZ_BASE_URL, user_agent: str = DEFAULT_USER_AGENT, timeout_seconds: float = 10.0) -> None`
- `search_artists(search_text: str, *, limit: int = 10) -> list[MusicBrainzArtistSearchResult]`

#### Functions

- `build_artist_search_query(search_text: str) -> str`
- `escape_lucene_term(value: str) -> str`
- `normalize_artist_search_result(payload: dict[str, Any]) -> MusicBrainzArtistSearchResult`
- `format_artist_search_results(results: list[MusicBrainzArtistSearchResult]) -> str`
- `_coerce_int(value: Any) -> int | None`

### `app/repositories.py`

#### Class: `ArtistRepository`

- `__init__(connection: psycopg.Connection) -> None`
- `upsert_artist(artist_mbid: UUID, *, discovery_depth: int | None = None, crawl_status: str = "discovered", priority_score: float = 0.0) -> None`
- `upsert_artists(artist_mbids: Sequence[UUID], *, discovery_depth: int | None = None, crawl_status: str = "discovered", priority_score: float = 0.0) -> None`
- `list_existing_artist_mbids(artist_mbids: Sequence[UUID]) -> set[UUID]`
- `get_artist(artist_mbid: UUID) -> dict[str, Any] | None`
- `mark_fetch_succeeded(artist_mbid: UUID, *, changed: bool) -> None`

#### Class: `SimilarityEdgeRepository`

- `__init__(connection: psycopg.Connection) -> None`
- `upsert_edges(source_artist_mbid: UUID, neighbors: Sequence[dict[str, Any]]) -> None`
- `list_edges_for_source(source_artist_mbid: UUID) -> list[dict[str, Any]]`
- `list_active_edges_for_source(source_artist_mbid: UUID) -> list[dict[str, Any]]`
- `mark_edges_missing(source_artist_mbid: UUID, target_artist_mbids: Sequence[UUID], *, retire_after_misses: int) -> None`

#### Class: `CrawlQueueRepository`

- `__init__(connection: psycopg.Connection) -> None`
- `enqueue_artist(artist_mbid: UUID, *, job_type: DISCOVERY_JOB_TYPE, priority: float, payload: dict[str, Any] | None = None) -> None`
- `list_jobs_for_artist(artist_mbid: UUID) -> list[dict[str, Any]]`

#### Class: `FetchRunRepository`

- `__init__(connection: psycopg.Connection) -> None`
- `start_run(artist_mbid: UUID) -> int`
- `finish_run(run_id: int, *, status: str, neighbor_count: int | None = None, error_message: str | None = None, http_status: int | None = None, response_fingerprint: str | None = None) -> None`
- `get_run(run_id: int) -> dict[str, Any] | None`

### `app/reconcile.py`

#### Dataclass: `EdgeClassification`

Fields:

- `new_edge_mbids: tuple[UUID, ...]`
- `unchanged_edge_mbids: tuple[UUID, ...]`
- `changed_edge_mbids: tuple[UUID, ...]`
- `missing_edge_mbids: tuple[UUID, ...]`

#### Dataclass: `ReconciliationResult`

Fields:

- `artist_mbid: UUID`
- `fetch_run_id: int`
- `neighbor_count: int`
- `source_artist_changed: bool`
- `discovered_artist_mbids: tuple[UUID, ...]`
- `enqueued_artist_mbids: tuple[UUID, ...]`
- `new_edge_mbids: tuple[UUID, ...]`
- `unchanged_edge_mbids: tuple[UUID, ...]`
- `changed_edge_mbids: tuple[UUID, ...]`
- `missing_edge_mbids: tuple[UUID, ...]`
- `retired_edge_mbids: tuple[UUID, ...]`

#### Functions

- `prepare_neighbors_for_reconciliation(source_artist_mbid: UUID, neighbors: list[SimilarArtist]) -> list[dict[str, Any]]`
- `classify_similarity_edges(existing_active_edges: list[dict[str, Any]], fetched_neighbors: list[dict[str, Any]]) -> EdgeClassification`
- `reconcile_similar_artists_response(connection: psycopg.Connection, response: SimilarArtistsResponse, *, source_discovery_depth: int | None = 0, enqueue_discovered_artists: bool = True, discovery_job_type: str = "exploration", discovery_priority: float = DEFAULT_DISCOVERY_PRIORITY, retire_after_misses: int = DEFAULT_RETIRE_AFTER_MISSES, fetch_run_id: int | None = None) -> ReconciliationResult`
- `_edge_matches(existing_edge: dict[str, Any], fetched_neighbor: dict[str, Any]) -> bool`
- `_resolve_source_depth(source_artist: dict[str, Any] | None, source_discovery_depth: int | None) -> int | None`
- `_resolve_retired_edges(connection: psycopg.Connection, source_artist_mbid: UUID, missing_edge_mbids: tuple[UUID, ...]) -> tuple[UUID, ...]`
- `_is_edge_active(edge: dict[str, Any]) -> bool`

### `app/fetch_once.py`

#### Functions

- `limit_similar_artists_response(response: SimilarArtistsResponse, max_neighbors: int) -> SimilarArtistsResponse`
- `fetch_once_payload(client: ListenBrainzAPIClient, artist_mbid: UUID, *, max_neighbors: int = DEFAULT_FETCH_ONCE_NEIGHBOR_LIMIT) -> list[dict[str, Any]]`
- `fetch_once_json(client: ListenBrainzAPIClient, artist_mbid: UUID, *, max_neighbors: int = DEFAULT_FETCH_ONCE_NEIGHBOR_LIMIT) -> str`
- `fetch_once_with_in_memory_persistence(client: ListenBrainzAPIClient, artist_mbid: UUID, *, max_neighbors: int = DEFAULT_FETCH_ONCE_NEIGHBOR_LIMIT) -> dict[str, Any]`
- `fetch_once_with_in_memory_persistence_json(client: ListenBrainzAPIClient, artist_mbid: UUID, *, max_neighbors: int = DEFAULT_FETCH_ONCE_NEIGHBOR_LIMIT) -> str`
- `_fetch_one_row(connection: Any, sql: str, parameters: tuple[Any, ...]) -> dict[str, Any] | None`
- `_fetch_all_rows(connection: Any, sql: str, parameters: tuple[Any, ...]) -> list[dict[str, Any]]`

### `scripts/__init__.py`

No runtime classes or functions. This file is currently only a package marker.

### `scripts/fetch_artist_once.py`

#### Functions

- `parse_args() -> argparse.Namespace`
- `main() -> int`

### `scripts/search_artist_mbids.py`

#### Functions

- `parse_args() -> argparse.Namespace`
- `main() -> int`
