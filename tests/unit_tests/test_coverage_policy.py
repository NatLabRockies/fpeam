# SPDX-License-Identifier: LicenseRef-FPEAM
"""Tests for the release coverage policy."""

import json
from pathlib import Path
import subprocess
import sys


CHECKER = Path(__file__).parents[2] / "tools" / "check_coverage.py"


def _write_coverage(path, *, core, moves, nonroad):
    def record(covered, statements):
        return {"summary": {"covered_lines": covered, "num_statements": statements}}

    path.write_text(
        json.dumps(
            {
                "files": {
                    "src/FPEAM/Data.py": record(*core),
                    "src/FPEAM/EngineModules/MOVES.py": record(*moves),
                    "src/FPEAM/EngineModules/NONROAD.py": record(*nonroad),
                    "src/FPEAM/gui/AllModuleTab.py": record(0, 3000),
                }
            }
        )
    )


def test_coverage_policy_accepts_each_supported_tier(tmp_path):
    report = tmp_path / "coverage.json"
    _write_coverage(report, core=(80, 100), moves=(65, 100), nonroad=(50, 100))

    completed = subprocess.run(
        [sys.executable, str(CHECKER), str(report)], capture_output=True, text=True, check=False
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "submission core: 80.0%" in completed.stdout
    assert "MOVES adapter: 65.0%" in completed.stdout
    assert "NONROAD adapter: 50.0%" in completed.stdout


def test_coverage_policy_reports_the_failing_tier(tmp_path):
    report = tmp_path / "coverage.json"
    _write_coverage(report, core=(90, 100), moves=(65, 100), nonroad=(44, 100))

    completed = subprocess.run(
        [sys.executable, str(CHECKER), str(report)], capture_output=True, text=True, check=False
    )

    assert completed.returncode == 1
    assert "NONROAD adapter requires 45.0%" in completed.stderr
    assert "external adapters combined requires 55.0%" in completed.stderr
