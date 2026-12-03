# SPDX-License-Identifier: LicenseRef-FPEAM
"""Verify that modeled transport responds to the BC1060 payload assumptions."""

import argparse
import json
from pathlib import Path

import pandas as pd

from assemble_inventory import AMOUNT, component, onroad


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rates", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    cases = {
        "low_payload": ("coverage_low", "coverage_low"),
        "central": ("coverage_inputs", "coverage"),
        "high_payload": ("coverage_high", "coverage_high"),
    }
    summary = {}
    reference = None
    for label, (input_dir, result_dir) in cases.items():
        running, coverage = onroad(args.rates, args.work / input_dir / "truck_capacity.csv")
        if coverage["truck_capacity_share_of_production"] != 1:
            raise ValueError(f"Incomplete truck coverage in {label}")
        dust = component(args.work / result_dir / "dust/component.csv")
        field = dust.loc[dust.activity.eq("on farm fugitive dust")].reset_index(drop=True)
        if reference is None:
            reference = field
        else:
            pd.testing.assert_frame_equal(field, reference, check_exact=True)
        summary[label] = {
            "annual_miles_before_weekday_weighting": coverage[
                "annual_modelled_route_miles_before_weekday_weighting"
            ],
            "running_exhaust_lb_per_year": running.groupby("pollutant")[AMOUNT].sum().to_dict(),
            "road_dust_lb_per_year": dust.loc[~dust.activity.eq("on farm fugitive dust")]
            .groupby("pollutant")
            .pollutant_amount.sum()
            .to_dict(),
        }
    low, central, high = summary.values()
    for group in ("running_exhaust_lb_per_year", "road_dust_lb_per_year"):
        for pollutant in central[group]:
            if not low[group][pollutant] > central[group][pollutant] > high[group][pollutant]:
                raise ValueError(f"Unexpected mass response to payload for {group}/{pollutant}")
    args.output.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
