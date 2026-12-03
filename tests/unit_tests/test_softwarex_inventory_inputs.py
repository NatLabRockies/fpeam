# SPDX-License-Identifier: LicenseRef-FPEAM
"""Regression checks for the BC1060 publication scenario inputs."""

import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "src/FPEAM/data"


def test_coverage_inputs_use_production_soybean_name(tmp_path):
    output = tmp_path / "inputs"
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "analysis/softwarex_inventory/prepare_coverage_inputs.py"),
            str(output),
        ],
        check=True,
    )

    for relative in ("equipment/bts16_equipment.csv", "inputs/resource_distribution.csv"):
        source = pd.read_csv(DATA / relative, dtype=str)
        generated = pd.read_csv(output / Path(relative).name, dtype=str)
        pd.testing.assert_frame_equal(
            generated, source.assign(feedstock=source.feedstock.replace("soybean", "soybeans"))
        )

    production = pd.read_csv(
        DATA / "production/production_2017_bc1060.csv", dtype={"equipment_group": str}
    )
    equipment = pd.read_csv(output / "bts16_equipment.csv", dtype=str)
    keys = ["feedstock", "tillage_type", "equipment_group"]
    active = production.loc[
        production.feedstock.eq("soybeans")
        & production.feedstock_measure.eq("harvested")
        & production.feedstock_amount.gt(0),
        keys,
    ]
    budget = equipment.loc[equipment.resource.eq("time") & equipment.rate.astype(float).gt(0)]
    assert not active.empty
    matched = active.merge(budget[keys].drop_duplicates(), on=keys, validate="many_to_one")
    assert len(matched) == len(active)

    filename = "fugitive_dust_emission_factors.csv"
    original = pd.read_csv(DATA / "inputs" / filename)
    factors = pd.read_csv(output / filename)
    soybeans = factors.feedstock.eq("soybeans")
    added_crops = {"barley", "cotton", "oats", "rice", "sorghum", "soybeans"}
    new_field = factors.loc[factors.feedstock.isin(added_crops)]
    pd.testing.assert_frame_equal(
        factors.loc[~factors.feedstock.isin(added_crops)].reset_index(drop=True), original
    )
    added = factors.loc[soybeans]
    assert set(new_field.feedstock) == added_crops
    assert len(new_field) == 36
    paired = new_field.pivot(
        index=["feedstock", "tillage_type"], columns="pollutant", values="rate"
    )
    pd.testing.assert_series_equal(paired.pm25, paired.pm10 * 0.2, check_names=False)
    assert added.unit_numerator.eq("pound").all()
    assert added.unit_denominator.eq("acre").all()
    rates = added.pivot(index="tillage_type", columns="pollutant", values="rate").sort_index()
    expected = pd.DataFrame(
        {"pm10": [19.27775724092953, 0.0, 9.92593659910431]},
        index=pd.Index(
            ["conventional tillage", "no tillage", "reduced tillage"], name="tillage_type"
        ),
    )
    expected["pm25"] = expected.pm10 * 0.2
    expected.columns.name = "pollutant"
    pd.testing.assert_frame_equal(rates, expected)
