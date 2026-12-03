# SPDX-License-Identifier: LicenseRef-FPEAM
"""Combine verified BC1060 component outputs into a county inventory."""

import argparse
import hashlib
import json
from pathlib import Path

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LogNorm

from FPEAM.loss_factors import aggregate_remaining_fraction

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "src/FPEAM/data"
PRODUCTION = DATA / "production/production_2017_bc1060.csv"
CAPACITY = DATA / "inputs/truck_capacity.csv"
LOSSES = DATA / "inputs/feedstock_loss_factors.csv"
CONTEXT = ROOT / "analysis/softwarex_ammonia/data/county_geophysical_context.csv"
REFERENCE_RATES = ROOT / "analysis/softwarex_ammonia/expected/county_nh3_rates.csv"
PARAMS = ROOT / "analysis/softwarex_ammonia/data/ammonia_provider_params.csv"
BOUNDARIES = DATA / "inputs/tl_2019_us_county/tl_2019_us_county.shp"
RATE = "average_rate_per_distance_g_per_mi_process1_only"
ENDPOINTS = {
    "CO RunExhaust": "co",
    "CO2eq RunExhaust": "co2eq",
    "N2O RunExhaust": "n2o",
    "NH3 RunExhaust": "nh3",
    "NOx RunExhaust": "nox",
    "PM2.5 RunExhaust": "pm25",
    "VOC RunExhaust": "voc",
}
MONTHS = (1, 4, 7, 10)
HOURS = 13
MILES = 20
GRAM_TO_POUND = 0.002204623
KEY = ["fips", "source", "pollutant"]
AMOUNT = "lb_per_year"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def component(path):
    rows = pd.read_csv(path, dtype={"region_production": str, "region_transportation": str})
    require(not rows.empty, f"Empty component: {path}")
    rows["pollutant_amount"] = pd.to_numeric(rows["pollutant_amount"], errors="raise")
    require(np.isfinite(rows.pollutant_amount).all(), f"Nonfinite mass: {path}")
    require(rows.pollutant_amount.ge(0).all(), f"Negative mass: {path}")
    return rows


def totals(frame, source, *, travel=False):
    fips = frame.region_production
    if travel:
        fips = frame.region_transportation.fillna(fips)
    summarized = frame.assign(fips=fips, source=source)
    return (
        summarized.groupby(KEY, as_index=False)["pollutant_amount"]
        .sum()
        .rename(columns={"pollutant_amount": AMOUNT})
    )


def onroad(rates_path, capacity_path=CAPACITY):
    production = pd.read_csv(PRODUCTION, dtype={"region_production": str})
    active = production.loc[
        production.feedstock_measure.eq("production") & production.feedstock_amount.gt(0)
    ].copy()
    require(active.unit_numerator.eq("dry short ton").all(), "Unexpected production unit")
    capacities = pd.read_csv(capacity_path)
    require(
        capacities.unit_numerator.eq("dry short ton").all()
        and capacities.unit_denominator.eq("trip").all(),
        "Expected payloads in dry short tons per trip",
    )
    require(
        np.isfinite(capacities.truck_capacity).all() and capacities.truck_capacity.gt(0).all(),
        "Payloads must be finite and positive",
    )
    losses = pd.read_csv(LOSSES)
    loss_factors = aggregate_remaining_fraction(
        losses, feedstocks=active.feedstock, stages={"farm gate"}, context="farm-gate"
    )
    active = active.merge(loss_factors, on="feedstock", validate="many_to_one")
    active = active.merge(
        capacities[["feedstock", "truck_capacity"]],
        on="feedstock",
        how="left",
        validate="many_to_one",
    )
    modeled = active.loc[active.truck_capacity.notna()].copy()
    modeled["farmgate_tons"] = modeled.feedstock_amount * modeled.dry_matter_remaining
    modeled["trips"] = np.maximum(2 * modeled.farmgate_tons / modeled.truck_capacity - 1, 1)
    miles = modeled.groupby("region_production").trips.sum().rename("annual_miles") * MILES
    miles.index.name = "fips"

    rates = pd.read_csv(rates_path, dtype={"fips": str})
    require(
        rates.version.eq("moves5").all()
        and rates.process_id.eq(1).all()
        and rates.fuel_type.eq(2).all(),
        "Expected MOVES5 diesel running exhaust",
    )
    require(np.isfinite(rates[RATE]).all() and rates[RATE].ge(0).all(), "Invalid MOVES rates")
    actual = pd.MultiIndex.from_frame(rates[["fips", "month", "endpoint"]])
    expected = pd.MultiIndex.from_product(
        [sorted(active.region_production.unique()), MONTHS, list(ENDPOINTS)],
        names=actual.names,
    )
    require(actual.is_unique and set(actual) == set(expected), "Unexpected MOVES rate coverage")
    applied = rates.merge(miles, on="fips", how="inner", validate="many_to_one")
    applied["pollutant"] = applied.endpoint.map(ENDPOINTS)
    # The source rate sums 13 hourly speed-weighted rates and already contains
    # the road-type weekday VMT fractions. Assume uniform activity in the 13
    # hours and allocate one quarter of annual travel to each modeled season.
    applied[AMOUNT] = applied[RATE] * applied.annual_miles * GRAM_TO_POUND / (HOURS * len(MONTHS))
    running = applied.groupby(["fips", "pollutant"], as_index=False)[AMOUNT].sum()
    require(
        np.isclose(running[AMOUNT].sum(), applied[AMOUNT].sum()), "MOVES mass did not reconcile"
    )
    running["source"] = "truck running exhaust"
    coverage = {
        "production_counties": active.region_production.nunique(),
        "truck_rate_rows": len(rates),
        "truck_activity_counties": len(miles),
        "truck_activity_counties_without_capacity": active.region_production.nunique() - len(miles),
        "truck_capacity_share_of_production": modeled.feedstock_amount.sum()
        / active.feedstock_amount.sum(),
        "truck_feedstocks_without_capacity": sorted(
            active.loc[active.truck_capacity.isna(), "feedstock"].unique()
        ),
        "annual_modelled_route_miles_before_weekday_weighting": miles.sum(),
    }
    return running, coverage


def fertilizer(base, neutral, adjusted, distribution):
    def corn_nh3(rows):
        return (
            rows.feedstock.eq("corn grain")
            & rows.resource.eq("nitrogen")
            & rows.pollutant.eq("nh3")
        )

    fixed = base.loc[~corn_nh3(base)]
    original = neutral.loc[corn_nh3(neutral)]
    current = adjusted.loc[corn_nh3(adjusted)]
    identity = list(original.columns.drop("pollutant_amount"))
    old = original.groupby(identity, dropna=False).pollutant_amount.agg(["size", "sum"])
    new = current.groupby(identity, dropna=False).pollutant_amount.agg(["size", "sum"])
    pd.testing.assert_series_equal(old["size"], new["size"])
    ctx = pd.read_csv(CONTEXT, dtype={"region": str})
    covered = new.index.get_level_values("region_production").isin(ctx.region)
    np.testing.assert_allclose(old["sum"][~covered], new["sum"][~covered], rtol=1e-12)
    rates = pd.read_csv(REFERENCE_RATES, dtype={"fips": str}).set_index("fips")
    mixes = pd.read_csv(distribution)
    mixes = mixes.loc[mixes.feedstock.eq("corn grain") & mixes.resource.eq("nitrogen")]
    params = pd.read_csv(PARAMS, comment="#")
    mix = mixes.merge(params, on="resource_subtype", validate="one_to_one")
    base_factor = (mix.distribution * mix.base_rate_nh3).sum()
    county = old["sum"].groupby("region_production").sum().to_frame("base")
    county["adjusted"] = new["sum"].groupby("region_production").sum()
    common = county.join(rates, how="inner")
    require(len(common) == county.index.isin(ctx.region).sum(), "Fertilizer rate coverage mismatch")
    np.testing.assert_allclose(
        common.adjusted, common.base * common.nh3_rate_lb_nh3_per_lb_n / base_factor, rtol=1e-11
    )
    evidence = {
        "corn_fertilizer_base_lb_nh3": old["sum"].sum(),
        "corn_fertilizer_adjusted_lb_nh3": new["sum"].sum(),
        "corn_fertilizer_counties_with_context": current.loc[
            current.region_production.isin(ctx.region), "region_production"
        ].nunique(),
        "corn_fertilizer_counties_at_reference": current.loc[
            ~current.region_production.isin(ctx.region), "region_production"
        ].nunique(),
    }
    return [totals(fixed, "other direct factors"), totals(current, "corn fertilizer")], evidence


def map_inventory(inventory, output):
    counties = gpd.read_file(BOUNDARIES)
    counties["fips"] = counties.STATEFP + counties.COUNTYFP
    counties = counties.loc[
        counties.STATEFP.astype(int).lt(57) & ~counties.STATEFP.isin(["02", "15"])
    ].to_crs("EPSG:5070")
    counties["geometry"] = counties.geometry.simplify(300, preserve_topology=True)
    county_mass = inventory.groupby(["fips", "pollutant"])[AMOUNT].sum().unstack()
    joined = counties.merge(county_mass, on="fips", how="left", validate="one_to_one")
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.15), layout="constrained")
    fig.get_layout_engine().set(rect=(0, 0, 1, 0.9))
    for axis, pollutant in zip(axes, ("nh3", "pm25")):
        joined.plot(ax=axis, color="#e6e6e6", linewidth=0, rasterized=True)
        positive = joined.loc[joined[pollutant].gt(0)].copy()
        var = positive[pollutant] / 2000
        positive["short_tons"] = var
        norm = LogNorm(vmin=var.min(), vmax=var.max())
        positive.plot(
            ax=axis, column="short_tons", linewidth=0, cmap="viridis", norm=norm, rasterized=True
        )
        colorbar = fig.colorbar(
            plt.cm.ScalarMappable(norm=norm, cmap="viridis"),
            ax=axis,
            orientation="horizontal",
            shrink=0.78,
            pad=0.035,
        )
        colorbar.set_label("Short tons per county per year", fontsize=13)
        colorbar.ax.tick_params(labelsize=12)
        axis.set_axis_off()
    fig.canvas.draw()
    for axis, title in zip(axes, ("Ammonia", "Fine particulate matter")):
        position = axis.get_position()
        fig.text(
            (position.x0 + position.x1) / 2,
            0.97,
            title,
            ha="center",
            va="top",
            fontweight="bold",
            fontsize=15,
        )
    fig.savefig(output, dpi=300, metadata={"CreationDate": None})
    plt.close(fig)
    return sorted(set(county_mass.index).difference(counties.fips))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rates", type=Path, required=True)
    parser.add_argument("--coverage-inputs", type=Path, required=True)
    parser.add_argument("--run-directory", type=Path, required=True)
    parser.add_argument("--output-directory", type=Path, required=True)
    args = parser.parse_args()
    truck_capacity = args.coverage_inputs / "truck_capacity.csv"
    distribution = args.coverage_inputs / "resource_distribution.csv"
    paths = {
        name: args.run_directory / name / "component.csv"
        for name in ("nonroad", "adjusted", "neutral", "base", "dust")
    }
    nonroad = component(paths["nonroad"])
    dust = component(paths["dust"])
    running, coverage = onroad(args.rates, truck_capacity)
    direct, ammonia = fertilizer(
        component(paths["base"]),
        component(paths["neutral"]),
        component(paths["adjusted"]),
        distribution,
    )
    components = [
        totals(nonroad, "nonroad equipment"),
        totals(dust, "fugitive dust", travel=True),
        running,
        *direct,
    ]
    inventory = pd.concat(components, ignore_index=True).sort_values(KEY)
    require(not inventory.duplicated(KEY).any(), "Duplicate county/source/pollutant key")
    require(inventory.fips.str.fullmatch(r"\d{5}").all(), "Invalid county key")
    require(
        np.isclose(
            inventory.loc[inventory.source.eq("nonroad equipment"), AMOUNT].sum(),
            nonroad.pollutant_amount.sum(),
        ),
        "NONROAD mass did not reconcile",
    )
    require(
        np.isclose(
            inventory.loc[inventory.source.eq("fugitive dust"), AMOUNT].sum(),
            dust.pollutant_amount.sum(),
        ),
        "Dust mass did not reconcile",
    )
    output = args.output_directory
    output.mkdir(parents=True, exist_ok=True)
    inventory.to_csv(output / "county_inventory.csv", index=False)
    summed = inventory.groupby(["source", "pollutant"], as_index=False)[AMOUNT].sum()
    summed.to_csv(output / "source_totals.csv", index=False)
    unmapped = map_inventory(inventory, output / "county_inventory.pdf")
    summary = {
        **coverage,
        **ammonia,
        "nonroad_output_rows": len(nonroad),
        "nonroad_counties": nonroad.region_production.nunique(),
        "county_inventory_rows": len(inventory),
        "inventory_counties": inventory.fips.nunique(),
        "inventory_counties_not_mapped": unmapped,
        "input_sha256": {
            name: hashlib.file_digest(path.open("rb"), "sha256").hexdigest()
            for name, path in {
                **paths,
                "moves_rates": args.rates,
                "production": PRODUCTION,
                "truck_capacity": truck_capacity,
                "losses": LOSSES,
                "context": CONTEXT,
                "fertilizer_reference_rates": REFERENCE_RATES,
                "fertilizer_params": PARAMS,
                "resource_distribution": distribution,
                "activity_budget": args.coverage_inputs / "bts16_equipment.csv",
                "equipment_crosswalk": args.coverage_inputs / "nonroad_equipment.csv",
                "field_dust_factors": args.coverage_inputs / "fugitive_dust_emission_factors.csv",
                "cropland_soil_properties": ROOT
                / "analysis/softwarex_ammonia/data/county_cropland_soil_properties.csv",
            }.items()
        },
    }
    (output / "verification.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
