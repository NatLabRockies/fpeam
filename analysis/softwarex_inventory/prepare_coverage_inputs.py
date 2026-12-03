# SPDX-License-Identifier: LicenseRef-FPEAM
"""Build the BC1060 input tables with scenario-specific coverage fixes."""

import argparse
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / "src/FPEAM/data"
SOILS = HERE.parent / "softwarex_ammonia/data/county_cropland_soil_properties.csv"
TILLAGE_TYPES = ("conventional tillage", "reduced tillage", "no tillage")
# EPA 2017 NEI, table 4-24. Reduced tillage uses the conservation category.
TILLAGE_PASSES = {
    "soybeans": (2, 1, 0),
    "barley": (5, 3, 3),
    "cotton": (8, 5, 5),
    "oats": (5, 3, 3),
    "rice": (5, 5, 5),
    "sorghum": (6, 1, 1),
}
PARTICLE_MULTIPLIERS = {"pm10": 0.21, "pm25": 0.042}


def tillage_dust_factors():
    """Apply the NEI tilling equation with representative crop and tillage rates."""
    production = pd.read_csv(
        DATA / "production/production_2017_bc1060.csv", dtype={"region_production": str}
    )
    acres = production.loc[
        production.feedstock.isin(TILLAGE_PASSES)
        & production.feedstock_measure.eq("harvested")
        & production.feedstock_amount.gt(0)
    ]
    if set(acres.tillage_type) != set(TILLAGE_TYPES) or not acres.unit_numerator.eq("acre").all():
        raise ValueError("Expected harvested acres for the three BC1060 tillage categories")
    silt = pd.read_csv(SOILS, usecols=["fips", "silt_pct_cult"], dtype={"fips": str})
    county = acres.merge(
        silt, left_on="region_production", right_on="fips", how="left", validate="many_to_one"
    ).dropna(subset=["silt_pct_cult"])
    if not county.silt_pct_cult.between(0, 100, inclusive="right").all():
        raise ValueError("Expected positive soil silt percentages up to 100")

    rows = []
    groups = county.groupby(["feedstock", "tillage_type"])
    for feedstock, counts in TILLAGE_PASSES.items():
        for tillage, passes in zip(TILLAGE_TYPES, counts, strict=True):
            if (feedstock, tillage) not in groups.groups:
                raise ValueError(f"No acreage with soil silt data for {feedstock}, {tillage}")
            crop = groups.get_group((feedstock, tillage))
            weighted_silt_term = (
                crop.silt_pct_cult.pow(0.6).mul(crop.feedstock_amount).sum()
                / crop.feedstock_amount.sum()
            )
            for pollutant, multiplier in PARTICLE_MULTIPLIERS.items():
                rows.append(
                    (
                        feedstock,
                        tillage,
                        pollutant,
                        4.8 * multiplier * weighted_silt_term * passes,
                        "pound",
                        "acre",
                    )
                )
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--payload-scale", type=float, choices=(0.8, 1.0, 1.2), default=1.0)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    for original, additions, key in (
        ("nonroad_equipment.csv", "equipment_overrides.csv", "equipment_name"),
        ("truck_capacity.csv", "payload_overrides.csv", "feedstock"),
    ):
        base = pd.read_csv(DATA / "inputs" / original, dtype=str).set_index(key)
        overrides = pd.read_csv(HERE / additions, dtype=str).set_index(key)
        if not (base.index.is_unique and overrides.index.is_unique):
            raise ValueError(f"Duplicate identifier in {original} or {additions}")
        if not base.columns.equals(overrides.columns):
            raise ValueError(f"Column mismatch for {additions}")
        if key == "feedstock" and args.payload_scale != 1.0:
            overrides["truck_capacity"] = (
                overrides.truck_capacity.astype(float).mul(args.payload_scale).round(4).astype(str)
            )
        pd.concat(
            [base.drop(index=overrides.index, errors="ignore"), overrides]
        ).sort_index().to_csv(args.output / original)

    for relative in ("equipment/bts16_equipment.csv", "inputs/resource_distribution.csv"):
        source = DATA / relative
        table = pd.read_csv(source, dtype=str)
        table["feedstock"] = table.feedstock.replace("soybean", "soybeans")
        table.to_csv(args.output / source.name, index=False)

    filename = "fugitive_dust_emission_factors.csv"
    field_dust = pd.read_csv(DATA / "inputs" / filename)
    added_dust = pd.DataFrame(tillage_dust_factors(), columns=field_dust.columns)
    combined = pd.concat([field_dust, added_dust], ignore_index=True)
    if combined.duplicated(["feedstock", "tillage_type", "pollutant"]).any():
        raise ValueError("Duplicate field-dust factor")
    combined.to_csv(args.output / filename, index=False)


if __name__ == "__main__":
    main()
