from __future__ import annotations

import unittest

import requests

from app.musicbrainz import (
    MusicBrainzClient,
    build_artist_search_query,
    choose_best_artist_match,
    format_artist_search_results,
    normalize_artist_search_result,
    serialize_artist_mbid_mapping,
)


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
    def __init__(self, response: FakeResponse) -> None:
        self.response = response
        self.calls: list[dict] = []

    def get(
        self,
        url: str,
        *,
        params: dict,
        headers: dict,
        timeout: float,
    ) -> FakeResponse:
        self.calls.append(
            {
                "url": url,
                "params": params,
                "headers": headers,
                "timeout": timeout,
            }
        )
        return self.response


class MusicBrainzClientTestCase(unittest.TestCase):
    def test_build_artist_search_query_escapes_input(self) -> None:
        self.assertEqual(
            build_artist_search_query('radiohead (live)'),
            r'artist:"radiohead \(live\)"',
        )

    def test_search_artists_normalizes_results(self) -> None:
        session = FakeSession(
            FakeResponse(
                {
                    "artists": [
                        {
                            "id": "a74b1b7f-71a5-4011-9441-d0b5e4122711",
                            "name": "Radiohead",
                            "score": "100",
                            "type": "Group",
                            "country": "GB",
                            "disambiguation": "UK alternative rock band",
                        }
                    ]
                }
            )
        )
        client = MusicBrainzClient(session=session)

        results = client.search_artists("radiohead", limit=5)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].mbid, "a74b1b7f-71a5-4011-9441-d0b5e4122711")
        self.assertEqual(results[0].name, "Radiohead")
        self.assertEqual(results[0].score, 100)
        self.assertEqual(session.calls[0]["url"], "https://musicbrainz.org/ws/2/artist")
        self.assertEqual(session.calls[0]["params"]["query"], 'artist:"radiohead"')
        self.assertEqual(session.calls[0]["params"]["fmt"], "json")
        self.assertEqual(session.calls[0]["params"]["limit"], 5)

    def test_search_artists_rejects_non_dict_payload(self) -> None:
        session = FakeSession(FakeResponse("unexpected"))
        client = MusicBrainzClient(session=session)

        with self.assertRaises(ValueError):
            client.search_artists("radiohead")

    def test_search_artists_rejects_non_list_artists_payload(self) -> None:
        session = FakeSession(FakeResponse({"artists": {}}))
        client = MusicBrainzClient(session=session)

        with self.assertRaises(ValueError):
            client.search_artists("radiohead")

    def test_search_artists_rate_limits_back_to_back_requests(self) -> None:
        session = FakeSession(FakeResponse({"artists": []}))
        clock_values = iter([10.0, 10.25, 11.0])
        sleep_calls: list[float] = []
        client = MusicBrainzClient(
            session=session,
            request_min_interval_seconds=1.0,
            clock=lambda: next(clock_values),
            sleep_func=sleep_calls.append,
        )

        client.search_artists("radiohead")
        client.search_artists("muse")

        self.assertEqual(sleep_calls, [0.75])
        self.assertEqual(session.calls[1]["params"]["query"], 'artist:"muse"')

    def test_search_artists_skips_sleep_when_interval_has_elapsed(self) -> None:
        session = FakeSession(FakeResponse({"artists": []}))
        clock_values = iter([10.0, 11.5])
        sleep_calls: list[float] = []
        client = MusicBrainzClient(
            session=session,
            request_min_interval_seconds=1.0,
            clock=lambda: next(clock_values),
            sleep_func=sleep_calls.append,
        )

        client.search_artists("radiohead")
        client.search_artists("muse")

        self.assertEqual(sleep_calls, [])
        self.assertEqual(session.calls[1]["params"]["query"], 'artist:"muse"')

    def test_build_artist_search_query_rejects_empty_input(self) -> None:
        with self.assertRaises(ValueError):
            build_artist_search_query("   ")

    def test_format_artist_search_results_includes_mbid_and_metadata(self) -> None:
        session = FakeSession(
            FakeResponse(
                {
                    "artists": [
                        {
                            "id": "a74b1b7f-71a5-4011-9441-d0b5e4122711",
                            "name": "Radiohead",
                            "score": "100",
                            "type": "Group",
                            "country": "GB",
                            "disambiguation": "UK alternative rock band",
                        }
                    ]
                }
            )
        )
        client = MusicBrainzClient(session=session)
        results = client.search_artists("radiohead")

        output = format_artist_search_results(results)

        self.assertIn("Radiohead", output)
        self.assertIn("a74b1b7f-71a5-4011-9441-d0b5e4122711", output)
        self.assertIn("score=100", output)

    def test_format_artist_search_results_without_metadata_has_no_suffix(self) -> None:
        session = FakeSession(
            FakeResponse(
                {
                    "artists": [
                        {
                            "id": "a74b1b7f-71a5-4011-9441-d0b5e4122711",
                            "name": "Radiohead",
                            "score": "",
                        }
                    ]
                }
            )
        )
        client = MusicBrainzClient(session=session)

        output = format_artist_search_results(client.search_artists("radiohead"))

        self.assertEqual(output, "Radiohead\ta74b1b7f-71a5-4011-9441-d0b5e4122711")

    def test_choose_best_artist_match_prefers_exact_name_match(self) -> None:
        results = [
            normalize_artist_search_result(
                {
                    "id": "11111111-1111-1111-1111-111111111111",
                    "name": "Radiohead Tribute",
                    "score": "100",
                }
            ),
            normalize_artist_search_result(
                {
                    "id": "a74b1b7f-71a5-4011-9441-d0b5e4122711",
                    "name": "Radiohead",
                    "score": "99",
                }
            ),
        ]

        best_match = choose_best_artist_match("radiohead", results)

        self.assertIsNotNone(best_match)
        self.assertEqual(best_match.mbid, "a74b1b7f-71a5-4011-9441-d0b5e4122711")

    def test_serialize_artist_mbid_mapping_handles_unmatched_artist(self) -> None:
        payload = serialize_artist_mbid_mapping("Unknown Artist", None)

        self.assertEqual(
            payload,
            {
                "artist_name": "Unknown Artist",
                "artist_mbid": None,
                "matched_name": None,
                "score": None,
                "artist_type": None,
                "country": None,
                "disambiguation": None,
                "status": "unmatched",
            },
        )

    def test_choose_best_artist_match_returns_none_for_empty_results(self) -> None:
        self.assertIsNone(choose_best_artist_match("radiohead", []))
