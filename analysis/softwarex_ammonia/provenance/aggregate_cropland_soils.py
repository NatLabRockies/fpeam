#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-FPEAM
"""Aggregate aligned 1 km soil-property rasters over county cropland.

This records the high-performance-computing preprocessing used to create
``county_cropland_soil_properties.csv``. It requires Rasterio and access to the
NLR-prepared gSSURGO derivative rasters and resampled 2021 Cropland Data Layer;
those large raster inputs are not distributed with FPEAM.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.mask import mask
from shapely import wkb


PROPERTIES = {
    "claytotal": "clay_pct",
    "silttotal": "silt_pct",
    "sandtotal": "sand_pct",
    "ph1to1h2o": "ph",
    "ksat": "ksat",
    "dbthirdbar": "bulk_density",
    "wthirdbar": "water_thirdbar",
    "wfifteenbar": "water_fifteenbar",
}
LIMITS = {
    "clay_pct": (0.1, 100.0),
    "silt_pct": (0.1, 100.0),
    "sand_pct": (0.1, 100.0),
    "ph": (3.5, 10.0),
    "ksat": (0.01, 1000.0),
    "bulk_density": (0.1, 2.5),
    "water_thirdbar": (0.1, 100.0),
    "water_fifteenbar": (0.05, 100.0),
}
NON_CONUS = {"02", "15", "60", "66", "69", "72", "78"}
CORN_CODE = 1


def cultivated_codes() -> np.ndarray:
    """Return crop classes used by the original 2021 CDL mask."""
    codes = set(range(1, 61)) | set(range(66, 73)) | set(range(74, 78))
    codes |= set(range(204, 255))
    return np.array(sorted(codes - {61, 62, 63, 64, 65}), dtype="uint8")


CULTIVATED_CODES = cultivated_codes()


def _process_counties(task):
    county_records, soils_dir, cropland_raster = task
    soil_sources = {
        prop: rasterio.open(Path(soils_dir) / f"soils.1km.4326.{prop}.tiff") for prop in PROPERTIES
    }
    cropland = rasterio.open(cropland_raster)
    rows = []
    try:
        for fips, geometry_wkb in county_records:
            geometry = [wkb.loads(geometry_wkb)]
            crop_values, _ = mask(cropland, geometry, crop=True, all_touched=True)
            crop_values = crop_values[0]
            corn_mask = crop_values == CORN_CODE
            cultivated_mask = np.isin(crop_values, CULTIVATED_CODES)
            record = {
                "fips": fips,
                "n_corn_px": int(corn_mask.sum()),
                "n_cult_px": int(cultivated_mask.sum()),
                "n_px": int(crop_values.size),
            }
            for prop, column in PROPERTIES.items():
                values, _ = mask(soil_sources[prop], geometry, crop=True, all_touched=True)
                values = values[0].astype("float64")
                if values.shape != crop_values.shape:
                    raise ValueError(
                        f"Soil and cropland windows differ for county {fips}: "
                        f"{values.shape} != {crop_values.shape}"
                    )
                lower, upper = LIMITS[column]
                valid = np.isfinite(values) & (values >= lower) & (values <= upper)
                corn = values[valid & corn_mask]
                cultivated = values[valid & cultivated_mask]
                record[f"{column}_corn"] = float(corn.mean()) if corn.size else np.nan
                record[f"{column}_cult"] = float(cultivated.mean()) if cultivated.size else np.nan
                record[f"{column}_cult_n"] = int(cultivated.size)
            rows.append(record)
    finally:
        cropland.close()
        for source in soil_sources.values():
            source.close()
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--counties", type=Path, required=True)
    parser.add_argument("--soils-dir", type=Path, required=True)
    parser.add_argument("--cropland-raster", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--processes", type=int, default=1)
    parser.add_argument("--chunk-size", type=int, default=60)
    args = parser.parse_args()

    counties = gpd.read_file(args.counties)
    counties = counties[~counties["STATEFP"].isin(NON_CONUS)].copy()
    counties["fips"] = counties["STATEFP"] + counties["COUNTYFP"]
    counties = counties.sort_values("fips")
    records = [(row.fips, row.geometry.wkb) for row in counties.itertuples()]
    chunks = [
        records[index : index + args.chunk_size]
        for index in range(0, len(records), args.chunk_size)
    ]
    tasks = [(chunk, str(args.soils_dir), str(args.cropland_raster)) for chunk in chunks]

    if args.processes == 1:
        results = [_process_counties(task) for task in tasks]
    else:
        with ProcessPoolExecutor(max_workers=args.processes) as executor:
            results = list(executor.map(_process_counties, tasks))
    rows = [row for chunk in results for row in chunk]
    output = pd.DataFrame(rows).sort_values("fips")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    output.to_csv(args.output, index=False)
    print(f"Wrote {len(output)} counties to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
