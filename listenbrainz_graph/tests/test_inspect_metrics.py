from __future__ import annotations

import unittest
from uuid import UUID

from app import db
from app.inspect_metrics import collect_metrics, enrich_with_runtime_counters, format_text
from app.repositories import ArtistRepository, SimilarityEdgeRepository


class InspectMetricsTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = db.create_in_memory_connection()
        self.artist_repo = ArtistRepository(self.connection)
        self.edge_repo = SimilarityEdgeRepository(self.connection)

    def tearDown(self) -> None:
        self.connection.close()

    def test_collect_metrics_returns_totals_and_sections(self) -> None:
        a = UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9")
        b = UUID("2c3e3f1c-b0f3-4f21-a816-bfc5d84e0af0")
        self.artist_repo.upsert_artist(a)
        self.artist_repo.upsert_artist(b)
        self.edge_repo.upsert_edges(
            a,
            [{"artist_mbid": b, "score": 0.9, "rank": 1}],
        )
        self.connection.commit()

        report = collect_metrics(self.connection)
        self.assertEqual(report["backend"], "sqlite")
        self.assertEqual(report["totals"]["artists"], 2)
        self.assertEqual(report["totals"]["active_edges"], 1)
        self.assertIsInstance(report["crawl_queue_by_status"], list)

        text = format_text(enrich_with_runtime_counters(report))
        self.assertIn("backend=sqlite", text)
        self.assertIn("in_process_counters", text)
