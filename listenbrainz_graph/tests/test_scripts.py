from __future__ import annotations

import importlib
import json
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import requests

from app.api import ListenBrainzAPIError
from app.musicbrainz import normalize_artist_search_result
from scripts import fetch_artist_once, map_artist_seed_names_to_mbids, search_artist_mbids


class FetchArtistOnceScriptTestCase(unittest.TestCase):
    def test_import_shim_adds_project_root_when_missing(self) -> None:
        root = str(Path(fetch_artist_once.__file__).resolve().parents[1])
        filtered_path = [entry for entry in sys.path if entry != root]

        with patch.object(sys, "path", filtered_path):
            importlib.reload(fetch_artist_once)
            self.assertIn(root, sys.path)

    def test_parse_args_defaults(self) -> None:
        with patch(
            "sys.argv",
            ["fetch_artist_once.py", "a74b1b7f-71a5-4011-9441-d0b5e4122711"],
        ):
            args = fetch_artist_once.parse_args()

        self.assertEqual(args.artist_mbid, "a74b1b7f-71a5-4011-9441-d0b5e4122711")
        self.assertFalse(args.persist_in_memory)
        self.assertEqual(args.max_neighbors, 25)

    def test_main_prints_fetch_once_json_output(self) -> None:
        with patch(
            "sys.argv",
            ["fetch_artist_once.py", "a74b1b7f-71a5-4011-9441-d0b5e4122711"],
        ):
            with patch("scripts.fetch_artist_once.fetch_once_json", return_value="[]"):
                with patch("builtins.print") as print_mock:
                    result = fetch_artist_once.main()

        self.assertEqual(result, 0)
        print_mock.assert_called_once_with("[]")

    def test_main_uses_in_memory_mode_when_requested(self) -> None:
        with patch(
            "sys.argv",
            [
                "fetch_artist_once.py",
                "--persist-in-memory",
                "--max-neighbors",
                "7",
                "a74b1b7f-71a5-4011-9441-d0b5e4122711",
            ],
        ):
            with patch(
                "scripts.fetch_artist_once.fetch_once_with_in_memory_persistence_json",
                return_value='{"ok": true}',
            ) as fetch_mock:
                with patch("builtins.print") as print_mock:
                    result = fetch_artist_once.main()

        self.assertEqual(result, 0)
        fetch_mock.assert_called_once()
        print_mock.assert_called_once_with('{"ok": true}')

    def test_main_converts_request_exception_to_system_exit(self) -> None:
        with patch(
            "sys.argv",
            ["fetch_artist_once.py", "a74b1b7f-71a5-4011-9441-d0b5e4122711"],
        ):
            with patch(
                "scripts.fetch_artist_once.fetch_once_json",
                side_effect=requests.Timeout("timed out"),
            ):
                with self.assertRaises(SystemExit) as exc:
                    fetch_artist_once.main()

        self.assertIn("ListenBrainz fetch failed", str(exc.exception))

    def test_main_converts_runtime_error_to_system_exit(self) -> None:
        with patch(
            "sys.argv",
            ["fetch_artist_once.py", "a74b1b7f-71a5-4011-9441-d0b5e4122711"],
        ):
            with patch(
                "scripts.fetch_artist_once.fetch_once_json",
                side_effect=RuntimeError("bad input"),
            ):
                with self.assertRaises(SystemExit) as exc:
                    fetch_artist_once.main()

        self.assertEqual(str(exc.exception), "bad input")

    def test_main_includes_underlying_listenbrainz_cause_in_exit_message(self) -> None:
        def raise_error(*args, **kwargs) -> None:
            try:
                raise requests.ConnectionError("dns issue")
            except requests.ConnectionError as cause:
                raise ListenBrainzAPIError("Failed to fetch similar artists") from cause

        with patch(
            "sys.argv",
            ["fetch_artist_once.py", "a74b1b7f-71a5-4011-9441-d0b5e4122711"],
        ):
            with patch("scripts.fetch_artist_once.fetch_once_json", side_effect=raise_error):
                with self.assertRaises(SystemExit) as exc:
                    fetch_artist_once.main()

        self.assertIn("Failed to fetch similar artists", str(exc.exception))
        self.assertIn("dns issue", str(exc.exception))

    def test_main_converts_listenbrainz_error_without_cause_to_system_exit(self) -> None:
        with patch(
            "sys.argv",
            ["fetch_artist_once.py", "a74b1b7f-71a5-4011-9441-d0b5e4122711"],
        ):
            with patch(
                "scripts.fetch_artist_once.fetch_once_json",
                side_effect=ListenBrainzAPIError("plain failure"),
            ):
                with self.assertRaises(SystemExit) as exc:
                    fetch_artist_once.main()

        self.assertEqual(str(exc.exception), "plain failure")

    def test_module_main_guard_executes_script(self) -> None:
        with patch(
            "app.fetch_once.fetch_once_json",
            return_value="[]",
        ):
            with patch("builtins.print") as print_mock:
                with patch(
                    "sys.argv",
                    ["fetch_artist_once.py", "a74b1b7f-71a5-4011-9441-d0b5e4122711"],
                ):
                    with self.assertRaises(SystemExit) as exc:
                        runpy.run_path(str(Path(fetch_artist_once.__file__)), run_name="__main__")

        self.assertEqual(exc.exception.code, 0)
        print_mock.assert_called_once_with("[]")


class SearchArtistMBIDsScriptTestCase(unittest.TestCase):
    def test_import_shim_adds_project_root_when_missing(self) -> None:
        root = str(Path(search_artist_mbids.__file__).resolve().parents[1])
        filtered_path = [entry for entry in sys.path if entry != root]

        with patch.object(sys, "path", filtered_path):
            importlib.reload(search_artist_mbids)
            self.assertIn(root, sys.path)

    def test_parse_args_defaults(self) -> None:
        with patch("sys.argv", ["search_artist_mbids.py", "radiohead"]):
            args = search_artist_mbids.parse_args()

        self.assertEqual(args.query, "radiohead")
        self.assertEqual(args.limit, 10)

    def test_main_prints_search_results(self) -> None:
        with patch("sys.argv", ["search_artist_mbids.py", "radiohead"]):
            with patch(
                "scripts.search_artist_mbids.format_artist_search_results",
                return_value="Radiohead\ta74b1b7f-71a5-4011-9441-d0b5e4122711",
            ):
                with patch.object(
                    search_artist_mbids.MusicBrainzClient,
                    "search_artists",
                    return_value=[],
                ):
                    with patch("builtins.print") as print_mock:
                        result = search_artist_mbids.main()

        self.assertEqual(result, 0)
        print_mock.assert_called_once_with(
            "Radiohead\ta74b1b7f-71a5-4011-9441-d0b5e4122711"
        )

    def test_main_converts_request_exception_to_system_exit(self) -> None:
        with patch("sys.argv", ["search_artist_mbids.py", "radiohead"]):
            with patch.object(
                search_artist_mbids.MusicBrainzClient,
                "search_artists",
                side_effect=requests.Timeout("timed out"),
            ):
                with self.assertRaises(SystemExit) as exc:
                    search_artist_mbids.main()

        self.assertIn("MusicBrainz search failed", str(exc.exception))

    def test_module_main_guard_executes_script(self) -> None:
        with patch(
            "app.musicbrainz.format_artist_search_results",
            return_value="Radiohead\ta74b1b7f-71a5-4011-9441-d0b5e4122711",
        ):
            with patch.object(
                search_artist_mbids.MusicBrainzClient,
                "search_artists",
                return_value=[],
            ):
                with patch("builtins.print") as print_mock:
                    with patch("sys.argv", ["search_artist_mbids.py", "radiohead"]):
                        with self.assertRaises(SystemExit) as exc:
                            runpy.run_path(
                                str(Path(search_artist_mbids.__file__)),
                                run_name="__main__",
                            )

        self.assertEqual(exc.exception.code, 0)
        print_mock.assert_called_once_with(
            "Radiohead\ta74b1b7f-71a5-4011-9441-d0b5e4122711"
        )


class MapArtistSeedNamesToMBIDsScriptTestCase(unittest.TestCase):
    def test_import_shim_adds_project_root_when_missing(self) -> None:
        root = str(Path(map_artist_seed_names_to_mbids.__file__).resolve().parents[1])
        filtered_path = [entry for entry in sys.path if entry != root]

        with patch.object(sys, "path", filtered_path):
            importlib.reload(map_artist_seed_names_to_mbids)
            self.assertIn(root, sys.path)

    def test_parse_args_defaults(self) -> None:
        with patch("sys.argv", ["map_artist_seed_names_to_mbids.py"]):
            args = map_artist_seed_names_to_mbids.parse_args()

        self.assertTrue(args.input.endswith("data/artist_seed_list_name_only.json"))
        self.assertTrue(args.output.endswith("data/artist_mbids.jsonl"))
        self.assertEqual(args.limit, 10)
        self.assertEqual(args.request_min_interval_seconds, 1.1)

    def test_load_artist_seed_names_validates_input(self) -> None:
        with TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "artists.json"
            input_path.write_text('["Radiohead", "Muse"]', encoding="utf-8")

            artist_names = map_artist_seed_names_to_mbids.load_artist_seed_names(input_path)

        self.assertEqual(artist_names, ["Radiohead", "Muse"])

    def test_load_artist_seed_names_rejects_non_list_payload(self) -> None:
        with TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "artists.json"
            input_path.write_text('{"artist": "Radiohead"}', encoding="utf-8")

            with self.assertRaises(ValueError) as exc:
                map_artist_seed_names_to_mbids.load_artist_seed_names(input_path)

        self.assertEqual(str(exc.exception), "Seed input must be a JSON list")

    def test_load_artist_seed_names_rejects_non_string_items(self) -> None:
        with TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "artists.json"
            input_path.write_text('["Radiohead", 7]', encoding="utf-8")

            with self.assertRaises(ValueError) as exc:
                map_artist_seed_names_to_mbids.load_artist_seed_names(input_path)

        self.assertEqual(
            str(exc.exception),
            "Seed input must contain only artist name strings",
        )

    def test_load_existing_artist_mbid_mappings_returns_empty_for_missing_file(self) -> None:
        with TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "artist_mbids.jsonl"

            mappings = map_artist_seed_names_to_mbids.load_existing_artist_mbid_mappings(
                output_path
            )

        self.assertEqual(mappings, {})

    def test_load_existing_artist_mbid_mappings_reads_jsonl_rows(self) -> None:
        with TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "artist_mbids.jsonl"
            output_path.write_text(
                '\n{"artist_name":"Radiohead","artist_mbid":"a74b1b7f-71a5-4011-9441-d0b5e4122711","status":"matched"}\n'
                '{"artist_name":"Muse","artist_mbid":"9c9f1380-2516-4fc9-a3e6-f9f61941d090","status":"matched"}\n',
                encoding="utf-8",
            )

            mappings = map_artist_seed_names_to_mbids.load_existing_artist_mbid_mappings(
                output_path
            )

        self.assertEqual(set(mappings), {"Radiohead", "Muse"})
        self.assertEqual(
            mappings["Radiohead"]["artist_mbid"],
            "a74b1b7f-71a5-4011-9441-d0b5e4122711",
        )

    def test_load_existing_artist_mbid_mappings_rejects_non_object_lines(self) -> None:
        with TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "artist_mbids.jsonl"
            output_path.write_text('"Radiohead"\n', encoding="utf-8")

            with self.assertRaises(ValueError) as exc:
                map_artist_seed_names_to_mbids.load_existing_artist_mbid_mappings(
                    output_path
                )

        self.assertEqual(
            str(exc.exception),
            "Existing mapping line 1 must be a JSON object",
        )

    def test_load_existing_artist_mbid_mappings_rejects_missing_artist_name(self) -> None:
        with TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "artist_mbids.jsonl"
            output_path.write_text('{"artist_mbid":"abc"}\n', encoding="utf-8")

            with self.assertRaises(ValueError) as exc:
                map_artist_seed_names_to_mbids.load_existing_artist_mbid_mappings(
                    output_path
                )

        self.assertEqual(
            str(exc.exception),
            "Existing mapping line 1 is missing artist_name",
        )

    def test_append_artist_mbid_mapping_appends_output_file(self) -> None:
        with TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "artist_mbids.jsonl"
            mapping = {
                "artist_name": "Radiohead",
                "artist_mbid": "a74b1b7f-71a5-4011-9441-d0b5e4122711",
                "matched_name": "Radiohead",
                "score": 100,
                "artist_type": "Group",
                "country": "GB",
                "disambiguation": None,
                "status": "matched",
            }

            map_artist_seed_names_to_mbids.append_artist_mbid_mapping(
                output_path,
                mapping,
            )
            map_artist_seed_names_to_mbids.append_artist_mbid_mapping(
                output_path,
                {
                    "artist_name": "Muse",
                    "artist_mbid": "9c9f1380-2516-4fc9-a3e6-f9f61941d090",
                    "matched_name": "Muse",
                    "score": 100,
                    "artist_type": "Group",
                    "country": "GB",
                    "disambiguation": None,
                    "status": "matched",
                },
            )

            rows = [
                json.loads(line)
                for line in output_path.read_text(encoding="utf-8").splitlines()
            ]

        self.assertEqual(rows[0], mapping)
        self.assertEqual(rows[1]["artist_name"], "Muse")

    def test_map_artist_seed_name_returns_serialized_row(self) -> None:
        mapping = map_artist_seed_names_to_mbids.map_artist_seed_name(
            client=type(
                "FakeClient",
                (),
                {
                    "search_artists": lambda self, search_text, limit=10: [
                        normalize_artist_search_result(
                            {
                                "id": "a74b1b7f-71a5-4011-9441-d0b5e4122711",
                                "name": "Radiohead",
                                "score": "100",
                                "type": "Group",
                                "country": "GB",
                            }
                        )
                    ]
                },
            )(),
            artist_name="Radiohead",
            limit=10,
        )

        self.assertEqual(
            mapping,
            {
                "artist_name": "Radiohead",
                "artist_mbid": "a74b1b7f-71a5-4011-9441-d0b5e4122711",
                "matched_name": "Radiohead",
                "score": 100,
                "artist_type": "Group",
                "country": "GB",
                "disambiguation": None,
                "status": "matched",
            },
        )

    def test_map_artist_seed_names_incrementally_skips_existing_rows(self) -> None:
        class FakeClient:
            def __init__(self) -> None:
                self.calls: list[str] = []

            def search_artists(
                self,
                search_text: str,
                limit: int = 10,
            ) -> list[object]:
                self.calls.append(search_text)
                return [
                    normalize_artist_search_result(
                        {
                            "id": f"{search_text}-mbid",
                            "name": search_text,
                            "score": "100",
                        }
                    )
                ]

        with TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "artist_mbids.jsonl"
            output_path.write_text(
                '{"artist_name":"Radiohead","artist_mbid":"existing","status":"matched"}\n',
                encoding="utf-8",
            )

            client = FakeClient()
            summary = map_artist_seed_names_to_mbids.map_artist_seed_names_incrementally(
                client,
                ["Radiohead", "Muse", "Muse"],
                output_path=output_path,
                limit=5,
            )
            rows = [
                json.loads(line)
                for line in output_path.read_text(encoding="utf-8").splitlines()
            ]

        self.assertEqual(summary, {"total": 3, "skipped": 2, "written": 1})
        self.assertEqual(client.calls, ["Muse"])
        self.assertEqual([row["artist_name"] for row in rows], ["Radiohead", "Muse"])

    def test_main_writes_incremental_jsonl_output(self) -> None:
        with TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "artists.json"
            output_path = Path(temp_dir) / "artist_mbids.jsonl"
            input_path.write_text('["Radiohead"]', encoding="utf-8")
            fake_summary = {"total": 1, "written": 1, "skipped": 0}

            with patch(
                "sys.argv",
                [
                    "map_artist_seed_names_to_mbids.py",
                    "--input",
                    str(input_path),
                    "--output",
                    str(output_path),
                    "--request-min-interval-seconds",
                    "2.5",
                ],
            ):
                with patch(
                    "scripts.map_artist_seed_names_to_mbids.map_artist_seed_names_incrementally",
                    return_value=fake_summary,
                ) as map_mock:
                    with patch(
                        "scripts.map_artist_seed_names_to_mbids.MusicBrainzClient",
                    ) as client_mock:
                        with patch("builtins.print") as print_mock:
                            result = map_artist_seed_names_to_mbids.main()

        self.assertEqual(result, 0)
        client_mock.assert_called_once_with(request_min_interval_seconds=2.5)
        map_mock.assert_called_once()
        print_mock.assert_called_once_with(
            f"Processed 1 artist seeds: wrote 1, skipped 0 existing rows in {output_path}"
        )

    def test_main_converts_request_exception_to_system_exit(self) -> None:
        with patch("sys.argv", ["map_artist_seed_names_to_mbids.py"]):
            with patch(
                "scripts.map_artist_seed_names_to_mbids.load_artist_seed_names",
                return_value=["Radiohead"],
            ):
                with patch(
                    "scripts.map_artist_seed_names_to_mbids.map_artist_seed_names_incrementally",
                    side_effect=requests.Timeout("timed out"),
                ):
                    with self.assertRaises(SystemExit) as exc:
                        map_artist_seed_names_to_mbids.main()

        self.assertIn("MusicBrainz mapping failed", str(exc.exception))

    def test_main_converts_value_error_to_system_exit(self) -> None:
        with patch("sys.argv", ["map_artist_seed_names_to_mbids.py"]):
            with patch(
                "scripts.map_artist_seed_names_to_mbids.load_artist_seed_names",
                side_effect=ValueError("bad input"),
            ):
                with self.assertRaises(SystemExit) as exc:
                    map_artist_seed_names_to_mbids.main()

        self.assertEqual(str(exc.exception), "bad input")

    def test_module_main_guard_executes_script(self) -> None:
        with TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "artists.json"
            output_path = Path(temp_dir) / "artist_mbids.jsonl"
            input_path.write_text('["Radiohead"]', encoding="utf-8")

            with patch(
                "app.musicbrainz.MusicBrainzClient.search_artists",
                return_value=[
                    normalize_artist_search_result(
                        {
                            "id": "a74b1b7f-71a5-4011-9441-d0b5e4122711",
                            "name": "Radiohead",
                            "score": "100",
                            "type": "Group",
                            "country": "GB",
                        }
                    )
                ],
            ):
                with patch("builtins.print") as print_mock:
                    with patch(
                        "sys.argv",
                        [
                            "map_artist_seed_names_to_mbids.py",
                            "--input",
                            str(input_path),
                            "--output",
                            str(output_path),
                        ],
                    ):
                        with self.assertRaises(SystemExit) as exc:
                            runpy.run_path(
                                str(Path(map_artist_seed_names_to_mbids.__file__)),
                                run_name="__main__",
                            )

            rows = [
                json.loads(line)
                for line in output_path.read_text(encoding="utf-8").splitlines()
            ]

        self.assertEqual(exc.exception.code, 0)
        self.assertEqual(rows[0]["artist_name"], "Radiohead")
        print_mock.assert_called_once_with(
            f"Processed 1 artist seeds: wrote 1, skipped 0 existing rows in {output_path}"
        )
