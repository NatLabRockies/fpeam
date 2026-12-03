#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-FPEAM
"""Enforce release coverage thresholds for supported FPEAM surfaces."""

from __future__ import annotations

import json
from pathlib import Path
import sys


MOVES_PATH = "src/FPEAM/EngineModules/MOVES.py"
NONROAD_PATH = "src/FPEAM/EngineModules/NONROAD.py"
EXCLUDED_PREFIXES = ("src/FPEAM/gui/",)
EXCLUDED_FILES = {
    "src/FPEAM/scripts/add_edges.py",
    "src/FPEAM/scripts/drop_routes.py",
    "src/FPEAM/scripts/requirements_check.py",
}
THRESHOLDS = {
    "submission core": 80.0,
    "MOVES adapter": 60.0,
    "NONROAD adapter": 45.0,
    "external adapters combined": 55.0,
}


def _totals(records):
    covered = sum(record["summary"]["covered_lines"] for record in records)
    statements = sum(record["summary"]["num_statements"] for record in records)
    if statements == 0:
        raise ValueError("Coverage group contains no executable statements")
    return covered, statements, 100.0 * covered / statements


def evaluate(report):
    files = report.get("files", {})
    missing = [path for path in (MOVES_PATH, NONROAD_PATH) if path not in files]
    if missing:
        raise ValueError("Coverage report is missing required files: " + ", ".join(missing))

    core = [
        record
        for path, record in files.items()
        if path not in {MOVES_PATH, NONROAD_PATH}
        and path not in EXCLUDED_FILES
        and not path.startswith(EXCLUDED_PREFIXES)
    ]
    moves = [files[MOVES_PATH]]
    nonroad = [files[NONROAD_PATH]]
    adapters = moves + nonroad
    return {
        "submission core": _totals(core),
        "MOVES adapter": _totals(moves),
        "NONROAD adapter": _totals(nonroad),
        "external adapters combined": _totals(adapters),
    }


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    report_path = Path(args[0]) if args else Path("coverage.json")
    report = json.loads(report_path.read_text())
    results = evaluate(report)

    failures = []
    for name, (covered, statements, percent) in results.items():
        threshold = THRESHOLDS[name]
        print(f"{name}: {percent:.1f}% ({covered}/{statements}; required {threshold:.1f}%)")
        if percent < threshold:
            failures.append(f"{name} requires {threshold:.1f}% but measured {percent:.1f}%")

    if failures:
        for failure in failures:
            print(f"coverage failure: {failure}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
