#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-FPEAM
"""Reproduce the national corn-grain ammonia application used by SoftwareX."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

import numpy as np
import pandas as pd


ANALYSIS_ROOT = Path(__file__).resolve().parent
REPOSITORY_ROOT = ANALYSIS_ROOT.parents[1]
SOURCE_ROOT = REPOSITORY_ROOT / "src"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from FPEAM.EmissionFactorProviders.ammonia import (  # noqa: E402
    AmmoniaFertilizerProvider,
)


LOGGER = logging.getLogger("softwarex_ammonia")
EXPECTED_COUNTIES = 2796
EXPECTED_PRODUCTION_COUNTIES = 2428
REQUIRED_CONTEXT_COLUMNS = {
    "region",
    "temperature_c",
    "wind_speed_m_s",
    "soil_ph",
}
SUMMARY_SIGNIFICANT_DIGITS = 14


def _stable_summary_float(value: float) -> float:
    """Normalize derived statistics across supported numerical platforms."""

    return float(f"{float(value):.{SUMMARY_SIGNIFICANT_DIGITS}g}")


def _load_context(path: Path) -> pd.DataFrame:
    context = pd.read_csv(path, dtype={"region": str})
    missing = REQUIRED_CONTEXT_COLUMNS.difference(context.columns)
    if missing:
        raise ValueError(f"Context is missing required columns: {sorted(missing)}")
    if context["region"].duplicated().any():
        duplicates = context.loc[context["region"].duplicated(), "region"].tolist()
        raise ValueError(f"Context contains duplicate county identifiers: {duplicates[:10]}")
    if not context["region"].str.fullmatch(r"\d{5}").all():
        raise ValueError("Every context region must be a five-digit county FIPS code")
    if context[list(REQUIRED_CONTEXT_COLUMNS - {"region"})].isna().any().any():
        raise ValueError("Context contains missing ammonia-driver values")
    if len(context) != EXPECTED_COUNTIES:
        raise ValueError(f"Expected {EXPECTED_COUNTIES} context counties; found {len(context)}")
    return context.sort_values("region").reset_index(drop=True)


def _corn_nitrogen_distribution(path: Path) -> pd.DataFrame:
    distribution = pd.read_csv(path)
    selected = distribution[
        distribution["feedstock"].str.casefold().eq("corn grain")
        & distribution["resource"].str.casefold().eq("nitrogen")
    ][["resource_subtype", "distribution"]].copy()
    if selected.empty:
        raise ValueError("No corn-grain nitrogen distribution rows were found")
    if selected["resource_subtype"].duplicated().any():
        raise ValueError("Corn-grain nitrogen distribution has duplicate subtypes")
    share_sum = float(selected["distribution"].sum())
    if not np.isclose(share_sum, 1.0):
        LOGGER.warning(
            "Corn-grain nitrogen subtype shares sum to %.4f; preserving the source "
            "table and treating the unallocated share as having zero emissions.",
            share_sum,
        )
    return selected.sort_values("resource_subtype").reset_index(drop=True)


def _production_weights(path: Path) -> pd.DataFrame:
    production = pd.read_csv(path, dtype={"region_production": str})
    selected = production[
        production["feedstock"].str.casefold().eq("corn grain")
        & production["feedstock_measure"].str.casefold().eq("production")
        & production["unit_numerator"].str.casefold().eq("dry short ton")
    ].copy()
    if selected.empty:
        raise ValueError("No corn-grain production rows in dry short tons were found")
    weights = (
        selected.groupby("region_production", as_index=False)["feedstock_amount"]
        .sum()
        .rename(columns={"region_production": "region", "feedstock_amount": "production_dst"})
    )
    weights["region"] = weights["region"].str.zfill(5)
    if (weights["production_dst"] <= 0).any():
        raise ValueError("Production weights must be positive")
    return weights


def _county_rates(
    context: pd.DataFrame,
    distribution: pd.DataFrame,
    provider: AmmoniaFertilizerProvider,
) -> pd.DataFrame:
    records = context.merge(distribution, how="cross")
    records["feedstock"] = "corn grain"
    records["resource"] = "nitrogen"
    factors = provider.factors(records)
    factors = factors.merge(distribution, on="resource_subtype", validate="many_to_one")
    factors["weighted_rate"] = factors["rate"] * factors["distribution"]
    rates = (
        factors.groupby("region", as_index=False)["weighted_rate"]
        .sum()
        .rename(
            columns={
                "region": "fips",
                "weighted_rate": "nh3_rate_lb_nh3_per_lb_n",
            }
        )
        .sort_values("fips")
        .reset_index(drop=True)
    )
    if len(rates) != len(context):
        raise RuntimeError(f"Expected {len(context)} county rates; produced {len(rates)}")
    return rates


def _variance_shares(
    context: pd.DataFrame, provider: AmmoniaFertilizerProvider
) -> dict[str, float]:
    components = pd.DataFrame(
        {
            "temperature": np.log(provider._f_temperature(context["temperature_c"])),
            "wind_speed": np.log(provider._f_wind(context["wind_speed_m_s"])),
            "soil_ph": np.log(provider._f_ph(context["soil_ph"])),
        }
    )
    total = components.sum(axis=1)
    total_variance = float(total.var(ddof=1))
    if total_variance == 0:
        raise RuntimeError("The logged combined modifier has zero variance")
    shares = {
        column: float(components[column].cov(total) / total_variance) for column in components
    }
    if not np.isclose(sum(shares.values()), 1.0, atol=1e-12):
        raise RuntimeError("Log-variance shares do not sum to one")
    return {key: _stable_summary_float(value) for key, value in shares.items()}


def reproduce(output_dir: Path) -> tuple[pd.DataFrame, dict]:
    context = _load_context(ANALYSIS_ROOT / "data" / "county_geophysical_context.csv")
    distribution = _corn_nitrogen_distribution(
        REPOSITORY_ROOT / "src" / "FPEAM" / "data" / "inputs" / "resource_distribution.csv"
    )
    weights = _production_weights(
        REPOSITORY_ROOT / "src" / "FPEAM" / "data" / "production" / "production_2017_bc1060.csv"
    )
    provider = AmmoniaFertilizerProvider(
        params=str(ANALYSIS_ROOT / "data" / "ammonia_provider_params.csv")
    )
    rates = _county_rates(context, distribution, provider)

    weighted = rates.merge(
        weights,
        left_on="fips",
        right_on="region",
        how="inner",
        validate="one_to_one",
    )
    if len(weighted) != EXPECTED_PRODUCTION_COUNTIES:
        raise ValueError(
            f"Expected {EXPECTED_PRODUCTION_COUNTIES} producing counties with context; "
            f"found {len(weighted)}"
        )
    weighted_mean = float(
        np.average(
            weighted["nh3_rate_lb_nh3_per_lb_n"],
            weights=weighted["production_dst"],
        )
    )
    reference_mix_rate = float(
        (
            distribution["resource_subtype"].map(provider._params["base_rate_nh3"])
            * distribution["distribution"]
        ).sum()
    )
    if not np.isclose(weighted_mean, reference_mix_rate, atol=1e-8):
        raise RuntimeError(
            "Production-weighted mean does not match the reference-condition mix rate: "
            f"{weighted_mean} != {reference_mix_rate}"
        )

    values = rates["nh3_rate_lb_nh3_per_lb_n"]
    summary = {
        "analysis": "CONUS corn-grain ammonia volatilization-rate application",
        "county_count": int(len(rates)),
        "production_county_count": int(len(weighted)),
        "fertilizer_distribution_sum": _stable_summary_float(distribution["distribution"].sum()),
        "reference_mix_rate_lb_nh3_per_lb_n": _stable_summary_float(reference_mix_rate),
        "production_weighted_mean_lb_nh3_per_lb_n": _stable_summary_float(weighted_mean),
        "county_rate_lb_nh3_per_lb_n": {
            "mean": _stable_summary_float(values.mean()),
            "standard_deviation": _stable_summary_float(values.std(ddof=1)),
            "minimum": _stable_summary_float(values.min()),
            "first_quartile": _stable_summary_float(values.quantile(0.25)),
            "median": _stable_summary_float(values.median()),
            "third_quartile": _stable_summary_float(values.quantile(0.75)),
            "maximum": _stable_summary_float(values.max()),
            "maximum_to_minimum_ratio": _stable_summary_float(values.max() / values.min()),
        },
        "input_domain": {
            "temperature_c_minimum": _stable_summary_float(context["temperature_c"].min()),
            "temperature_c_maximum": _stable_summary_float(context["temperature_c"].max()),
            "temperature_c_above_reported_domain": int((context["temperature_c"] > 29.0).sum()),
            "wind_speed_m_s_minimum": _stable_summary_float(context["wind_speed_m_s"].min()),
            "wind_speed_m_s_maximum": _stable_summary_float(context["wind_speed_m_s"].max()),
            "soil_ph_minimum": _stable_summary_float(context["soil_ph"].min()),
            "soil_ph_maximum": _stable_summary_float(context["soil_ph"].max()),
            "soil_ph_below_model_domain": int((context["soil_ph"] < provider.PH_MIN).sum()),
            "soil_ph_above_model_domain": int((context["soil_ph"] > provider.PH_MAX).sum()),
        },
        "log_variance_share": _variance_shares(context, provider),
        "notes": [
            "Rates are lb NH3 per lb nitrogen applied, not NH3-N fractions.",
            "Soil pH is clamped to the Zhan et al. (2021) domain of 5.5 to 8.6.",
            "Temperature is not clamped; the warmest county means extrapolate beyond the reported 29 C domain.",
            "The source fertilizer subtype shares sum to 0.99 and are not renormalized.",
            "This application demonstrates deterministic spatial differentiation; it is not validation against measured fluxes or an emissions inventory.",
        ],
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    rates.to_csv(output_dir / "county_nh3_rates.csv", index=False, float_format="%.15g")
    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return rates, summary


def _verify(output_dir: Path) -> None:
    actual_rates = pd.read_csv(output_dir / "county_nh3_rates.csv", dtype={"fips": str})
    expected_rates = pd.read_csv(
        ANALYSIS_ROOT / "expected" / "county_nh3_rates.csv", dtype={"fips": str}
    )
    pd.testing.assert_frame_equal(actual_rates, expected_rates, rtol=1e-12, atol=1e-14)
    actual_summary = json.loads((output_dir / "summary.json").read_text(encoding="utf-8"))
    expected_summary = json.loads(
        (ANALYSIS_ROOT / "expected" / "summary.json").read_text(encoding="utf-8")
    )
    if actual_summary != expected_summary:
        raise AssertionError("Regenerated summary differs from the archived expected summary")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ANALYSIS_ROOT / "results",
        help="directory for regenerated CSV and JSON results",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="compare regenerated results with the archived expected results",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    _, summary = reproduce(args.output_dir)
    if args.verify:
        _verify(args.output_dir)
        LOGGER.info("Regenerated results match the archived expected results.")
    LOGGER.info("Wrote %d county rates to %s.", summary["county_count"], args.output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
