from __future__ import annotations

import unittest
from unittest import mock
from uuid import UUID

import requests

from app.api import (
    DEFAULT_SIMILAR_ARTIST_ALGORITHM,
    ListenBrainzAPIClient,
    ListenBrainzAPIError,
    fingerprint_response,
    serialize_similar_artists_response,
)
from app.config import Settings


class FakeResponse:
    def __init__(self, payload: dict, status_code: int = 200) -> None:
        self.payload = payload
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self) -> dict:
        return self.payload


class FakeSession:
    def __init__(self, responses: list[FakeResponse | Exception]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, dict, dict, float]] = []

    def get(
        self,
        url: str,
        *,
        params: dict,
        headers: dict,
        timeout: float,
    ) -> FakeResponse:
        self.calls.append((url, params, headers, timeout))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def make_settings() -> Settings:
    return Settings(
        app_env="test",
        log_level="DEBUG",
        database_backend="sqlite_memory",
        listenbrainz_base_url="https://labs.api.listenbrainz.org",
        request_timeout_seconds=5.0,
        request_max_retries=3,
        request_backoff_seconds=0.0,
        request_min_interval_seconds=0.0,
        worker_id="test-worker",
        poll_interval_seconds=1.0,
        queue_claim_timeout_seconds=300.0,
        refresh_interval_seconds=86400.0,
        refresh_job_priority=0.5,
        crawl_queue_pending_limit=10000,
        db_host="localhost",
        db_port=5432,
        db_name="listenbrainz_graph",
        db_user="postgres",
        db_password="",
        db_sslmode="disable",
    )


class APIClientTestCase(unittest.TestCase):
    def test_fetch_similar_artists_normalizes_payload(self) -> None:
        artist_mbid = UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9")
        neighbor_mbid = UUID("2c3e3f1c-b0f3-4f21-a816-bfc5d84e0af0")
        session = FakeSession(
            [
                FakeResponse(
                    [
                        {
                            "artist_mbid": str(neighbor_mbid),
                            "name": "Similar Artist",
                            "score": "0.87",
                        }
                    ]
                )
            ]
        )
        client = ListenBrainzAPIClient(settings=make_settings(), session=session)

        response = client.fetch_similar_artists(artist_mbid)

        self.assertEqual(len(response.similar_artists), 1)
        self.assertEqual(response.algorithm, DEFAULT_SIMILAR_ARTIST_ALGORITHM)
        self.assertEqual(response.similar_artists[0].artist_mbid, neighbor_mbid)
        self.assertEqual(response.similar_artists[0].artist_name, "Similar Artist")
        self.assertEqual(response.similar_artists[0].score, 0.87)
        self.assertEqual(response.similar_artists[0].rank, 1)
        self.assertEqual(
            session.calls[0][0],
            "https://labs.api.listenbrainz.org/similar-artists/json",
        )
        self.assertEqual(
            session.calls[0][1],
            {
                "artist_mbids": str(artist_mbid),
                "algorithm": DEFAULT_SIMILAR_ARTIST_ALGORITHM,
            },
        )

    def test_fetch_similar_artists_retries_then_raises(self) -> None:
        artist_mbid = UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9")
        session = FakeSession(
            [
                requests.Timeout("timeout 1"),
                requests.Timeout("timeout 2"),
                requests.Timeout("timeout 3"),
            ]
        )
        client = ListenBrainzAPIClient(settings=make_settings(), session=session)

        with self.assertRaises(ListenBrainzAPIError) as exc:
            client.fetch_similar_artists(artist_mbid)

        self.assertIn(str(artist_mbid), str(exc.exception))
        self.assertEqual(len(session.calls), 3)

    def test_fetch_similar_artists_with_zero_retries_fails_immediately(self) -> None:
        artist_mbid = UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9")
        base = make_settings()
        settings = Settings(
            app_env=base.app_env,
            log_level=base.log_level,
            database_backend=base.database_backend,
            listenbrainz_base_url=base.listenbrainz_base_url,
            request_timeout_seconds=base.request_timeout_seconds,
            request_max_retries=0,
            request_backoff_seconds=base.request_backoff_seconds,
            request_min_interval_seconds=base.request_min_interval_seconds,
            worker_id=base.worker_id,
            poll_interval_seconds=base.poll_interval_seconds,
            queue_claim_timeout_seconds=base.queue_claim_timeout_seconds,
            refresh_interval_seconds=base.refresh_interval_seconds,
            refresh_job_priority=base.refresh_job_priority,
            crawl_queue_pending_limit=base.crawl_queue_pending_limit,
            db_host=base.db_host,
            db_port=base.db_port,
            db_name=base.db_name,
            db_user=base.db_user,
            db_password=base.db_password,
            db_sslmode=base.db_sslmode,
        )
        client = ListenBrainzAPIClient(settings=settings, session=FakeSession([]))

        with self.assertRaises(ListenBrainzAPIError) as exc:
            client.fetch_similar_artists(artist_mbid)

        self.assertIn(str(artist_mbid), str(exc.exception))

    def test_fetch_similar_artists_raises_for_invalid_payload_type(self) -> None:
        artist_mbid = UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9")
        base = make_settings()
        settings = Settings(
            app_env=base.app_env,
            log_level=base.log_level,
            database_backend=base.database_backend,
            listenbrainz_base_url=base.listenbrainz_base_url,
            request_timeout_seconds=base.request_timeout_seconds,
            request_max_retries=1,
            request_backoff_seconds=base.request_backoff_seconds,
            request_min_interval_seconds=base.request_min_interval_seconds,
            worker_id=base.worker_id,
            poll_interval_seconds=base.poll_interval_seconds,
            queue_claim_timeout_seconds=base.queue_claim_timeout_seconds,
            refresh_interval_seconds=base.refresh_interval_seconds,
            refresh_job_priority=base.refresh_job_priority,
            crawl_queue_pending_limit=base.crawl_queue_pending_limit,
            db_host=base.db_host,
            db_port=base.db_port,
            db_name=base.db_name,
            db_user=base.db_user,
            db_password=base.db_password,
            db_sslmode=base.db_sslmode,
        )
        session = FakeSession([FakeResponse("unexpected")])
        client = ListenBrainzAPIClient(settings=settings, session=session)

        with self.assertRaises(ListenBrainzAPIError):
            client.fetch_similar_artists(artist_mbid)

    def test_fetch_similar_artists_respects_minimum_request_interval(self) -> None:
        artist_mbid = UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9")
        neighbor_mbid = UUID("2c3e3f1c-b0f3-4f21-a816-bfc5d84e0af0")
        settings = make_settings()
        settings = Settings(
            app_env=settings.app_env,
            log_level=settings.log_level,
            database_backend=settings.database_backend,
            listenbrainz_base_url=settings.listenbrainz_base_url,
            request_timeout_seconds=settings.request_timeout_seconds,
            request_max_retries=settings.request_max_retries,
            request_backoff_seconds=settings.request_backoff_seconds,
            request_min_interval_seconds=1.5,
            worker_id=settings.worker_id,
            poll_interval_seconds=settings.poll_interval_seconds,
            queue_claim_timeout_seconds=settings.queue_claim_timeout_seconds,
            refresh_interval_seconds=settings.refresh_interval_seconds,
            refresh_job_priority=settings.refresh_job_priority,
            crawl_queue_pending_limit=settings.crawl_queue_pending_limit,
            db_host=settings.db_host,
            db_port=settings.db_port,
            db_name=settings.db_name,
            db_user=settings.db_user,
            db_password=settings.db_password,
            db_sslmode=settings.db_sslmode,
        )
        session = FakeSession(
            [
                FakeResponse(
                    [{"artist_mbid": str(neighbor_mbid), "name": "Neighbor 1", "score": 1}]
                ),
                FakeResponse(
                    [{"artist_mbid": str(neighbor_mbid), "name": "Neighbor 2", "score": 1}]
                ),
            ]
        )
        client = ListenBrainzAPIClient(settings=settings, session=session)

        with mock.patch("app.api.time.monotonic", side_effect=[10.0, 10.0, 10.2, 11.7]):
            with mock.patch("app.api.time.sleep") as sleep_mock:
                client.fetch_similar_artists(artist_mbid)
                client.fetch_similar_artists(artist_mbid)

        sleep_mock.assert_called_once_with(1.5)
        self.assertEqual(len(session.calls), 2)

    def test_normalize_response_skips_invalid_neighbor_rows(self) -> None:
        artist_mbid = UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9")
        fallback_mbid = UUID("2c3e3f1c-b0f3-4f21-a816-bfc5d84e0af0")
        client = ListenBrainzAPIClient(settings=make_settings(), session=FakeSession([]))

        response = client._normalize_response(
            artist_mbid,
            [
                "skip me",
                {"name": "missing id"},
                {"similar_artist_mbid": str(fallback_mbid), "artist_name": "Fallback", "rank": ""},
            ],
            algorithm="demo",
        )

        self.assertEqual(len(response.similar_artists), 1)
        self.assertEqual(response.similar_artists[0].artist_mbid, fallback_mbid)
        self.assertEqual(response.similar_artists[0].rank, 3)

    def test_extract_neighbors_supports_all_known_shapes(self) -> None:
        nested_payload = {"payload": {"similar_artists": [{"artist_mbid": "1"}]}}
        nested_similar = {"similar_artists": {"similar_artists": [{"artist_mbid": "2"}]}}
        flat_similar = {"similar_artists": [{"artist_mbid": "3"}]}
        artists_payload = {"artists": [{"artist_mbid": "4"}]}

        self.assertEqual(ListenBrainzAPIClient._extract_neighbors(nested_payload), [{"artist_mbid": "1"}])
        self.assertEqual(ListenBrainzAPIClient._extract_neighbors(nested_similar), [{"artist_mbid": "2"}])
        self.assertEqual(ListenBrainzAPIClient._extract_neighbors(flat_similar), [{"artist_mbid": "3"}])
        self.assertEqual(ListenBrainzAPIClient._extract_neighbors(artists_payload), [{"artist_mbid": "4"}])
        self.assertEqual(ListenBrainzAPIClient._extract_neighbors({"unknown": []}), [])

    def test_extract_neighbors_falls_through_non_list_nested_shapes(self) -> None:
        payload = {
            "payload": {"similar_artists": {}},
            "similar_artists": {"similar_artists": {}},
            "artists": [{"artist_mbid": "4"}],
        }

        self.assertEqual(ListenBrainzAPIClient._extract_neighbors(payload), [{"artist_mbid": "4"}])

    def test_coercion_helpers_return_none_for_empty_values(self) -> None:
        self.assertIsNone(ListenBrainzAPIClient._coerce_float(None))
        self.assertIsNone(ListenBrainzAPIClient._coerce_float(""))
        self.assertIsNone(ListenBrainzAPIClient._coerce_int(None))
        self.assertIsNone(ListenBrainzAPIClient._coerce_int(""))

    def test_fingerprint_response_is_stable(self) -> None:
        payload = {"b": 2, "a": 1}

        self.assertEqual(
            fingerprint_response(payload),
            fingerprint_response({"a": 1, "b": 2}),
        )

    def test_serialize_similar_artists_response_returns_cli_shape(self) -> None:
        artist_mbid = UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9")
        neighbor_mbid = UUID("2c3e3f1c-b0f3-4f21-a816-bfc5d84e0af0")
        session = FakeSession(
            [
                FakeResponse(
                    {
                        "similar_artists": [
                            {
                                "artist_mbid": str(neighbor_mbid),
                                "artist_name": "Similar Artist",
                                "score": 0.5,
                                "rank": 2,
                            }
                        ]
                    }
                )
            ]
        )
        client = ListenBrainzAPIClient(settings=make_settings(), session=session)

        response = client.fetch_similar_artists(artist_mbid)
        serialized = serialize_similar_artists_response(response)

        self.assertEqual(
            serialized,
            [
                {
                    "artist_mbid": str(neighbor_mbid),
                    "artist_name": "Similar Artist",
                    "score": 0.5,
                    "rank": 2,
                }
            ],
        )
