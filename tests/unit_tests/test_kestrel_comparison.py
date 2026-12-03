# SPDX-License-Identifier: LicenseRef-FPEAM
"""Numerical acceptance contract for Kestrel external-model outputs."""

import importlib.util
import json
from pathlib import Path

import pytest


_SCRIPT = Path(__file__).parents[2] / "validation" / "kestrel" / "compare_outputs.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("kestrel_comparison", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(path, rows):
    path.write_text("region,pollutant,pollutant_amount\n" + rows, encoding="utf-8")


def test_compare_file_accepts_reordered_rows_within_relative_tolerance(tmp_path):
    comparison = _load_script()
    baseline = tmp_path / "baseline.csv"
    candidate = tmp_path / "candidate.csv"
    _write(baseline, "51101,co,10\n51107,nox,2000000\n")
    _write(candidate, "51107,nox,2000001\n51101,co,10.000005\n")

    result = comparison.compare_file(
        name="nonroad",
        baseline=baseline,
        candidate=candidate,
        relative_tolerance=1e-6,
    )

    assert result["rows"] == 2
    assert result["keys_match"] is True
    assert result["all_values_positive"] is True
    assert result["maximum_relative_difference"] == pytest.approx(5e-7)
    assert result["passed"] is True


def test_compare_file_rejects_key_or_positive_value_contract_violations(tmp_path):
    comparison = _load_script()
    baseline = tmp_path / "baseline.csv"
    candidate = tmp_path / "candidate.csv"
    _write(baseline, "51101,co,10\n")
    _write(candidate, "51107,co,0\n")

    with pytest.raises(comparison.ComparisonError, match="positive|keys"):
        comparison.compare_file(
            name="moves",
            baseline=baseline,
            candidate=candidate,
            relative_tolerance=1e-6,
        )


def test_compare_file_projects_configured_measure_from_enriched_fpeam_output(tmp_path):
    comparison = _load_script()
    baseline = tmp_path / "baseline.csv"
    candidate = tmp_path / "candidate.csv"
    _write(baseline, "51101,co,10\n")
    candidate.write_text(
        "region,pollutant,pollutant_amount,feedstock_measure,unit_numerator\n"
        "51101,co,10,harvested,lb pollutant\n"
        "51101,co,10,production,lb pollutant\n",
        encoding="utf-8",
    )

    result = comparison.compare_file(
        name="nonroad",
        baseline=baseline,
        candidate=candidate,
        relative_tolerance=1e-6,
        candidate_selector={"feedstock_measure": "harvested"},
    )

    assert result["rows"] == 1
    assert result["candidate_selector"] == {"feedstock_measure": "harvested"}


def test_compare_file_restores_module_coordinates_from_enriched_output(tmp_path):
    comparison = _load_script()
    baseline = tmp_path / "baseline.csv"
    candidate = tmp_path / "candidate.csv"
    baseline.write_text(
        "region,source_lon,source_lat,pollutant,pollutant_amount\n51101,-77.1,37.7,co,10\n",
        encoding="utf-8",
    )
    candidate.write_text(
        "region,source_lon_x,source_lat_x,source_lon_y,source_lat_y,"
        "pollutant,pollutant_amount,feedstock_measure\n"
        "51101,-77.1,37.7,-77.1,37.7,co,10,production\n",
        encoding="utf-8",
    )

    result = comparison.compare_file(
        name="moves",
        baseline=baseline,
        candidate=candidate,
        relative_tolerance=1e-6,
        candidate_selector={"feedstock_measure": "production"},
    )

    assert result["rows"] == 1
    assert result["keys_match"] is True


def test_cli_writes_combined_machine_readable_evidence(tmp_path):
    comparison = _load_script()
    moves_baseline = tmp_path / "moves-baseline.csv"
    moves_candidate = tmp_path / "moves-candidate.csv"
    nonroad_baseline = tmp_path / "nonroad-baseline.csv"
    nonroad_candidate = tmp_path / "nonroad-candidate.csv"
    evidence = tmp_path / "evidence.json"
    for path in (moves_baseline, nonroad_baseline):
        _write(path, "51101,co,10\n")
    moves_candidate.write_text(
        "region,pollutant,pollutant_amount,feedstock_measure\n51101,co,10,production\n",
        encoding="utf-8",
    )
    nonroad_candidate.write_text(
        "region,pollutant,pollutant_amount,feedstock_measure\n51101,co,10,harvested\n",
        encoding="utf-8",
    )

    status = comparison.main(
        [
            "--moves-baseline",
            str(moves_baseline),
            "--moves-candidate",
            str(moves_candidate),
            "--nonroad-baseline",
            str(nonroad_baseline),
            "--nonroad-candidate",
            str(nonroad_candidate),
            "--output",
            str(evidence),
        ]
    )

    payload = json.loads(evidence.read_text(encoding="utf-8"))
    assert status == 0
    assert payload["relative_tolerance"] == 1e-6
    assert payload["comparisons"]["moves"]["passed"] is True
    assert payload["comparisons"]["nonroad"]["passed"] is True
