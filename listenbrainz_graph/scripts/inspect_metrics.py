#!/usr/bin/env python3
"""Print database-backed crawler metrics and simple daily rollups (Phase 10 Part A)."""

from __future__ import annotations

import argparse
import sys
from contextlib import closing
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app import db
from app.config import get_settings
from app.inspect_metrics import (
    collect_metrics,
    enrich_with_runtime_counters,
    format_json,
    format_text,
)
from app.logging_config import setup_logging


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Inspect aggregate metrics and daily rollups from the graph database.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit a JSON report instead of plain text",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    settings = get_settings()
    setup_logging(settings)

    with closing(db.connect_runtime(settings)) as connection:
        report = enrich_with_runtime_counters(collect_metrics(connection))

    if args.json:
        print(format_json(report), end="")
    else:
        print(format_text(report), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
