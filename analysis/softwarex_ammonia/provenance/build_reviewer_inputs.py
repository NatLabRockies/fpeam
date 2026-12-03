#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-FPEAM
"""Create the four-county reviewer fixture from tracked national inputs."""

from __future__ import annotations

from pathlib import Path

import pandas as pd


COUNTIES = ("17019", "19169", "20173", "31109")


def main() -> int:
    analysis_root = Path(__file__).resolve().parents[1]
    repository_root = analysis_root.parents[1]
    reviewer = analysis_root / "reviewer"
    reviewer.mkdir(parents=True, exist_ok=True)

    production = pd.read_csv(
        repository_root / "src/FPEAM/data/production/production_2017_bc1060.csv",
        dtype={"region_production": str, "region_destination": str},
    )
    production["region_production"] = production["region_production"].str.zfill(5)
    production["region_destination"] = production["region_destination"].str.zfill(5)
    production["equipment_group"] = production["equipment_group"].astype(str)
    production = production[
        production["feedstock"].str.casefold().eq("corn grain")
        & production["region_production"].isin(COUNTIES)
    ].copy()
    found = tuple(sorted(production["region_production"].unique()))
    if found != COUNTIES:
        raise ValueError(f"Expected reviewer counties {COUNTIES}; found {found}")
    production = production.sort_values(
        [
            "region_production",
            "tillage_type",
            "equipment_group",
            "feedstock_measure",
            "region_destination",
        ]
    )
    production.to_csv(reviewer / "production.csv", index=False, float_format="%.15g")

    combinations = production[["feedstock", "tillage_type", "equipment_group"]].drop_duplicates()
    equipment = pd.read_csv(repository_root / "src/FPEAM/data/equipment/bts16_equipment.csv")
    equipment["equipment_group"] = equipment["equipment_group"].astype(str)
    equipment = equipment.merge(
        combinations,
        on=["feedstock", "tillage_type", "equipment_group"],
        how="inner",
        validate="many_to_one",
    ).sort_values(["tillage_type", "equipment_group", "resource", "activity", "equipment_name"])
    equipment.to_csv(reviewer / "equipment.csv", index=False, float_format="%.15g")

    context = pd.read_csv(
        analysis_root / "data/county_geophysical_context.csv", dtype={"region": str}
    )
    context = context[context["region"].isin(COUNTIES)].sort_values("region")
    if tuple(context["region"]) != COUNTIES:
        raise ValueError("Reviewer context does not contain every selected county")
    context.to_csv(reviewer / "geophysical_context.csv", index=False, float_format="%.15g")
    print(
        f"Wrote {len(production)} production rows, {len(equipment)} equipment rows, "
        f"and {len(context)} context rows to {reviewer}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
