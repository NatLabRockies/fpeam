#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-FPEAM
"""Build the county geophysical context from archived component tables.

The script consumes NOAA nClimDiv normal files and county crosswalk, the
archived state-station wind table, and the cropland-masked soil table produced
by ``aggregate_cropland_soils.py``. It does not download data.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd


STATE_FIPS_TO_NAME = {
    "01": "Alabama",
    "04": "Arizona",
    "05": "Arkansas",
    "06": "California",
    "08": "Colorado",
    "09": "Connecticut",
    "10": "Delaware",
    "11": "District of Columbia",
    "12": "Florida",
    "13": "Georgia",
    "16": "Idaho",
    "17": "Illinois",
    "18": "Indiana",
    "19": "Iowa",
    "20": "Kansas",
    "21": "Kentucky",
    "22": "Louisiana",
    "23": "Maine",
    "24": "Maryland",
    "25": "Massachusetts",
    "26": "Michigan",
    "27": "Minnesota",
    "28": "Mississippi",
    "29": "Missouri",
    "30": "Montana",
    "31": "Nebraska",
    "32": "Nevada",
    "33": "New Hampshire",
    "34": "New Jersey",
    "35": "New Mexico",
    "36": "New York",
    "37": "North Carolina",
    "38": "North Dakota",
    "39": "Ohio",
    "40": "Oklahoma",
    "41": "Oregon",
    "42": "Pennsylvania",
    "44": "Rhode Island",
    "45": "South Carolina",
    "46": "South Dakota",
    "47": "Tennessee",
    "48": "Texas",
    "49": "Utah",
    "50": "Vermont",
    "51": "Virginia",
    "53": "Washington",
    "54": "West Virginia",
    "55": "Wisconsin",
    "56": "Wyoming",
}
GROWING_SEASON_MONTHS = (5, 6, 7, 8, 9)
NORMAL_PERIOD_CODE = 10  # NOAA code 0010 is the 1991-2020 normal.


def load_climate_normal(path: Path, value_name: str, months: tuple[int, ...]) -> pd.DataFrame:
    frame = pd.read_fwf(path, widths=[10] + [7] * 12, header=None)
    frame.columns = ["code"] + [f"month_{month}" for month in range(1, 13)]
    frame["code"] = frame["code"].astype(str).str.zfill(10)
    frame["climate_division"] = frame["code"].str[:4]
    frame["normal_period_code"] = frame["code"].str[6:10].astype(int)
    frame = frame[frame["normal_period_code"] == NORMAL_PERIOD_CODE].copy()
    if frame["climate_division"].duplicated().any():
        raise ValueError(f"Expected one 1991-2020 record per division in {path}")
    frame[value_name] = frame[[f"month_{month}" for month in months]].mean(axis=1)
    return frame[["climate_division", value_name]]


def build_context(args: argparse.Namespace) -> pd.DataFrame:
    crosswalk = pd.read_csv(
        args.county_crosswalk,
        sep=r"\s+",
        skiprows=2,
        names=["fips", "ncdc_fips", "climate_division"],
        dtype=str,
    )
    crosswalk["fips"] = crosswalk["fips"].str.zfill(5)
    crosswalk["climate_division"] = crosswalk["climate_division"].str.zfill(4)
    crosswalk = crosswalk.drop_duplicates(subset="fips")

    temperature = load_climate_normal(
        args.temperature_normals, "temperature_f", GROWING_SEASON_MONTHS
    )
    precipitation = load_climate_normal(args.precipitation_normals, "precipitation_in", (5,))
    context = crosswalk.merge(
        temperature, on="climate_division", how="left", validate="many_to_one"
    ).merge(precipitation, on="climate_division", how="left", validate="many_to_one")
    context["temperature_c"] = (context["temperature_f"] - 32.0) * 5.0 / 9.0
    context["precipitation_mm"] = context["precipitation_in"] * 25.4

    wind = pd.read_csv(args.state_wind)
    context["state_name"] = context["fips"].str[:2].map(STATE_FIPS_TO_NAME)
    context = context.merge(
        wind[["state", "wind_speed_m_s"]],
        left_on="state_name",
        right_on="state",
        how="left",
        validate="many_to_one",
    )

    soils = pd.read_csv(args.cropland_soils, dtype={"fips": str})
    soils["fips"] = soils["fips"].str.zfill(5)
    soils["soil_ph"] = soils["ph_corn"].fillna(soils["ph_cult"])
    soils = soils[soils["soil_ph"].notna()]
    context = context.merge(
        soils[["fips", "soil_ph"]], on="fips", how="inner", validate="one_to_one"
    )

    output = context[
        [
            "fips",
            "temperature_c",
            "wind_speed_m_s",
            "precipitation_mm",
            "soil_ph",
        ]
    ].rename(columns={"fips": "region"})
    output["year"] = 2017
    output["month"] = 5
    output = output.dropna().sort_values("region").reset_index(drop=True)
    if output["region"].duplicated().any():
        raise ValueError("County context contains duplicate FIPS codes")
    return output


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    data = root / "data"
    raw = data / "raw"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--county-crosswalk", type=Path, default=raw / "county-to-climdivs.txt")
    parser.add_argument(
        "--temperature-normals",
        type=Path,
        default=raw / "climdiv-norm-tmpcdv-v1.0.0-20260904",
    )
    parser.add_argument(
        "--precipitation-normals",
        type=Path,
        default=raw / "climdiv-norm-pcpndv-v1.0.0-20260904",
    )
    parser.add_argument("--state-wind", type=Path, default=data / "state_wind_speed_2023.csv")
    parser.add_argument(
        "--cropland-soils",
        type=Path,
        default=data / "county_cropland_soil_properties.csv",
    )
    parser.add_argument("--output", type=Path, default=data / "county_geophysical_context.csv")
    args = parser.parse_args()
    output = build_context(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    output.to_csv(args.output, index=False, float_format="%.15g")
    print(f"Wrote {len(output)} counties to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
