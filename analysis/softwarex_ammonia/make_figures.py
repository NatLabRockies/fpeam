#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-FPEAM
"""Generate all ammonia application figures from archived machine-readable data."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import geopandas as gpd
import matplotlib
import numpy as np
import pandas as pd


matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


matplotlib.rcParams.update(
    {
        "font.size": 10.0,
        "axes.titlesize": 10.0,
        "axes.labelsize": 9.5,
        "xtick.labelsize": 8.5,
        "ytick.labelsize": 8.5,
        "legend.fontsize": 9.0,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
    }
)


ANALYSIS_ROOT = Path(__file__).resolve().parent
REPOSITORY_ROOT = ANALYSIS_ROOT.parents[1]
SOURCE_ROOT = REPOSITORY_ROOT / "src"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from FPEAM.EmissionFactorProviders.ammonia import (  # noqa: E402
    AmmoniaFertilizerProvider,
)


def _save(figure, output_dir: Path, stem: str) -> None:
    figure.savefig(
        output_dir / f"{stem}.pdf",
        bbox_inches="tight",
        metadata={"Creator": "FPEAM", "CreationDate": None, "ModDate": None},
    )
    figure.savefig(
        output_dir / f"{stem}.png",
        dpi=200,
        bbox_inches="tight",
        metadata={"Software": "FPEAM"},
    )
    plt.close(figure)


def response_functions(context: pd.DataFrame, output_dir: Path) -> None:
    provider = AmmoniaFertilizerProvider(
        params=str(ANALYSIS_ROOT / "data" / "ammonia_provider_params.csv")
    )
    figure, axes = plt.subplots(1, 3, figsize=(6.8, 2.7))
    panels = (
        (
            np.linspace(0.6, 31.0, 400),
            lambda values: provider._f_temperature(values),
            context["temperature_c"],
            "Temperature (°C)",
            "Temperature",
            provider._t_ref_c,
            (0.6, 29.0),
        ),
        (
            np.linspace(0.5, 10.0, 400),
            lambda values: provider._f_wind(values),
            context["wind_speed_m_s"],
            "10-m wind speed (m s$^{-1}$)",
            "Wind speed",
            provider._w_ref_m_s,
            None,
        ),
        (
            np.linspace(3.5, 9.0, 400),
            lambda values: provider._f_ph(values),
            context["soil_ph"],
            "Soil pH (1:1 H$_2$O)",
            "Soil pH",
            provider._ph_ref,
            (provider.PH_MIN, provider.PH_MAX),
        ),
    )
    for axis, (x_values, function, observed, xlabel, title, reference, fitted_domain) in zip(
        axes, panels, strict=True
    ):
        histogram_axis = axis.twinx()
        histogram_axis.hist(observed, bins=35, color="0.88", edgecolor="none")
        histogram_axis.set_yticks([])
        histogram_axis.set_zorder(0)
        axis.set_zorder(1)
        axis.patch.set_visible(False)
        axis.plot(x_values, function(x_values), color="#0072B2", linewidth=2.2)
        axis.axhline(1.0, color="0.35", linestyle=":", linewidth=1.1)
        axis.axvline(reference, color="0.35", linestyle=":", linewidth=1.1)
        if fitted_domain is not None:
            lower, upper = fitted_domain
            if x_values.min() < lower:
                axis.axvspan(x_values.min(), lower, color="#D55E00", alpha=0.12, linewidth=0)
            if x_values.max() > upper:
                axis.axvspan(upper, x_values.max(), color="#D55E00", alpha=0.12, linewidth=0)
        axis.set_xlabel(xlabel)
        axis.set_title(title)
        axis.grid(axis="y", color="0.9", linewidth=0.6)
    axes[0].set_ylabel("Dimensionless correction factor")
    figure.tight_layout(pad=0.4, w_pad=0.5)
    _save(figure, output_dir, "ammonia_response_functions")


def rate_distribution(rates: pd.DataFrame, summary: dict, output_dir: Path) -> None:
    values = rates["nh3_rate_lb_nh3_per_lb_n"]
    weighted_mean = summary["production_weighted_mean_lb_nh3_per_lb_n"]
    median = summary["county_rate_lb_nh3_per_lb_n"]["median"]
    figure, axis = plt.subplots(figsize=(6.8, 3.8))
    axis.hist(values, bins=60, color="#E69F00", edgecolor="white", linewidth=0.45)
    axis.axvline(median, color="0.25", linestyle=":", linewidth=2.0, label="County median")
    axis.axvline(
        weighted_mean,
        color="#0072B2",
        linestyle="--",
        linewidth=2.0,
        label="Production-weighted mean",
    )
    axis.set_xlabel("Ammonia rate (lb NH$_3$ per lb N applied)")
    axis.set_ylabel("Counties")
    axis.legend(frameon=False)
    axis.grid(axis="y", color="0.9", linewidth=0.6)
    figure.tight_layout()
    _save(figure, output_dir, "ammonia_rate_distribution")


def county_map(rates: pd.DataFrame, output_dir: Path) -> None:
    counties = gpd.read_file(
        REPOSITORY_ROOT / "src/FPEAM/data/inputs/tl_2019_us_county/tl_2019_us_county.shp"
    )
    counties["fips"] = counties["STATEFP"] + counties["COUNTYFP"]
    counties = counties[~counties["STATEFP"].isin({"02", "15", "60", "66", "69", "72", "78"})]
    merged = counties.merge(rates, on="fips", how="left", validate="one_to_one")
    column = "nh3_rate_lb_nh3_per_lb_n"
    figure, axis = plt.subplots(figsize=(7.2, 4.25))
    merged.plot(
        column=column,
        cmap="viridis",
        linewidth=0.08,
        edgecolor="0.65",
        vmin=float(merged[column].min()),
        vmax=float(merged[column].quantile(0.98)),
        legend=True,
        ax=axis,
        missing_kwds={"color": "0.9", "edgecolor": "0.75"},
        rasterized=True,
        legend_kwds={
            "label": "lb NH$_3$ per lb N applied",
            "shrink": 0.72,
            "extend": "max",
        },
    )
    axis.set_axis_off()
    figure.tight_layout()
    _save(figure, output_dir, "county_ammonia_rate_map")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, default=ANALYSIS_ROOT / "expected")
    parser.add_argument("--output-dir", type=Path, default=ANALYSIS_ROOT / "figures")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    rates = pd.read_csv(args.results_dir / "county_nh3_rates.csv", dtype={"fips": str})
    summary = json.loads((args.results_dir / "summary.json").read_text(encoding="utf-8"))
    context = pd.read_csv(
        ANALYSIS_ROOT / "data/county_geophysical_context.csv", dtype={"region": str}
    )
    response_functions(context, args.output_dir)
    rate_distribution(rates, summary, args.output_dir)
    county_map(rates, args.output_dir)
    print(f"Wrote figures to {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
