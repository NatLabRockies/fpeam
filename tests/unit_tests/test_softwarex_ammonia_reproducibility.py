# SPDX-License-Identifier: LicenseRef-FPEAM
"""Regression tests for the SoftwareX ammonia reproducibility package."""

import json
import hashlib
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from FPEAM.scripts.fpeam import main as fpeam_main


REPOSITORY_ROOT = Path(__file__).parents[2]
ANALYSIS_ROOT = REPOSITORY_ROOT / "analysis" / "softwarex_ammonia"


def test_national_analysis_reproduces_archived_results(tmp_path):
    output_dir = tmp_path / "national"
    subprocess.run(
        [
            sys.executable,
            str(ANALYSIS_ROOT / "run_analysis.py"),
            "--output-dir",
            str(output_dir),
        ],
        cwd=REPOSITORY_ROOT,
        check=True,
    )

    actual = pd.read_csv(output_dir / "county_nh3_rates.csv", dtype={"fips": str})
    expected = pd.read_csv(ANALYSIS_ROOT / "expected" / "county_nh3_rates.csv", dtype={"fips": str})
    pd.testing.assert_frame_equal(actual, expected, rtol=1e-12, atol=1e-14)

    summary = json.loads((output_dir / "summary.json").read_text(encoding="utf-8"))
    expected_summary = json.loads(
        (ANALYSIS_ROOT / "expected" / "summary.json").read_text(encoding="utf-8")
    )
    assert summary == expected_summary
    assert summary["county_count"] == 2796
    assert summary["production_county_count"] == 2428
    assert summary["production_weighted_mean_lb_nh3_per_lb_n"] == pytest.approx(
        summary["reference_mix_rate_lb_nh3_per_lb_n"], abs=1e-8
    )
    assert sum(summary["log_variance_share"].values()) == pytest.approx(1.0, abs=1e-12)


def test_national_input_is_unique_and_within_documented_domains():
    context = pd.read_csv(
        ANALYSIS_ROOT / "data" / "county_geophysical_context.csv", dtype={"region": str}
    )

    assert len(context) == 2796
    assert context["region"].is_unique
    assert context["region"].str.fullmatch(r"\d{5}").all()
    assert context[["temperature_c", "wind_speed_m_s", "soil_ph"]].notna().all().all()
    assert context["temperature_c"].between(0.6, 31.0).all()
    assert (context["temperature_c"] > 29.0).any(), (
        "The fixture should retain, rather than silently clamp, counties just "
        "outside the temperature range reported by Zhan et al. (2021)."
    )
    assert context["wind_speed_m_s"].between(0.5, 10.0).all()


def test_reviewer_case_runs_through_public_command_line(tmp_path):
    output_dir = tmp_path / "reviewer"
    exit_code = fpeam_main(
        [
            "--emissionfactors_config",
            str(ANALYSIS_ROOT / "reviewer" / "emissionfactors.ini"),
            "--output-dir",
            str(output_dir),
            str(ANALYSIS_ROOT / "reviewer" / "run_config.ini"),
        ]
    )

    assert exit_code == 0
    raw = pd.read_csv(output_dir / "softwarex_ammonia_reviewer_raw.csv")
    assert set(raw["region_production"].astype(str).str.zfill(5)) == {
        "17019",
        "19169",
        "20173",
        "31109",
    }
    assert set(raw["pollutant"]) == {"nh3"}
    assert (raw["pollutant_amount"] >= 0).all()


def test_reproducibility_package_contains_provenance_and_integrity_records():
    required = (
        "README.md",
        "SOURCES.md",
        "CHECKSUMS.sha256",
        "provenance/aggregate_cropland_soils.py",
        "provenance/build_county_context.py",
    )
    for relative_path in required:
        assert (ANALYSIS_ROOT / relative_path).is_file(), relative_path


def test_reproducibility_package_checksums_match():
    checksum_path = ANALYSIS_ROOT / "CHECKSUMS.sha256"
    for line in checksum_path.read_text(encoding="utf-8").splitlines():
        expected_digest, relative_path = line.split("  ", maxsplit=1)
        path = REPOSITORY_ROOT / relative_path
        actual_digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert actual_digest == expected_digest, relative_path
