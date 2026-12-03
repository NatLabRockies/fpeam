#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-FPEAM
"""Compare bounded Kestrel outputs with qualified Linux baselines."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd


class ComparisonError(ValueError):
    """Raised when a candidate violates the scientific comparison contract."""


_COLLECTED_COORDINATES = (
    "source_lon",
    "source_lat",
    "destination_lon",
    "destination_lat",
)


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _load(path, name, selector=None):
    path = Path(path)
    try:
        frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    except (OSError, pd.errors.ParserError) as exc:
        raise ComparisonError(f"cannot read {name} output {path}: {exc}") from exc
    source_rows = len(frame)
    selector = selector or {}
    for column, value in selector.items():
        if column not in frame.columns:
            raise ComparisonError(f"{name} output is missing selector column {column}")
        frame = frame.loc[frame[column] == value].copy()
    if frame.empty:
        raise ComparisonError(f"{name} selector did not match any rows")
    if "pollutant_amount" not in frame.columns or len(frame.columns) < 2:
        raise ComparisonError(f"{name} output must contain keys and pollutant_amount")
    try:
        frame["pollutant_amount"] = pd.to_numeric(frame["pollutant_amount"], errors="raise")
    except (TypeError, ValueError) as exc:
        raise ComparisonError(f"{name} pollutant_amount values must be numeric") from exc
    values = frame["pollutant_amount"].to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ComparisonError(f"{name} pollutant_amount values must be finite")
    if not (values > 0).all():
        raise ComparisonError(f"{name} outputs must contain only positive pollutant_amount values")
    return frame, source_rows


def compare_file(*, name, baseline, candidate, relative_tolerance=1e-6, candidate_selector=None):
    """Return evidence when candidate keys and positive values match within tolerance."""

    if not np.isfinite(relative_tolerance) or relative_tolerance < 0:
        raise ComparisonError("relative tolerance must be finite and nonnegative")
    baseline = Path(baseline)
    candidate = Path(candidate)
    reference, baseline_source_rows = _load(baseline, f"{name} baseline")
    observed, candidate_source_rows = _load(
        candidate, f"{name} candidate", selector=candidate_selector
    )
    for column in _COLLECTED_COORDINATES:
        collected_column = f"{column}_x"
        if column not in observed.columns and collected_column in observed.columns:
            observed[column] = observed[collected_column]
    missing_columns = sorted(set(reference.columns) - set(observed.columns))
    if missing_columns:
        raise ComparisonError(
            f"{name} candidate schema is missing baseline columns: {', '.join(missing_columns)}"
        )
    observed = observed.loc[:, reference.columns]

    key_columns = [column for column in reference.columns if column != "pollutant_amount"]
    if reference.duplicated(key_columns).any() or observed.duplicated(key_columns).any():
        raise ComparisonError(f"{name} outputs contain duplicate scientific keys")
    comparison = reference.merge(
        observed,
        on=key_columns,
        how="outer",
        suffixes=("_baseline", "_candidate"),
        indicator=True,
        validate="one_to_one",
    )
    if not (comparison["_merge"] == "both").all():
        raise ComparisonError(f"{name} candidate keys do not match the baseline")

    baseline_values = comparison["pollutant_amount_baseline"].to_numpy(dtype=float)
    candidate_values = comparison["pollutant_amount_candidate"].to_numpy(dtype=float)
    absolute_difference = np.abs(candidate_values - baseline_values)
    relative_difference = absolute_difference / np.abs(baseline_values)
    maximum_relative_difference = float(relative_difference.max(initial=0.0))
    if maximum_relative_difference > relative_tolerance:
        raise ComparisonError(
            f"{name} maximum relative difference {maximum_relative_difference:.12g} "
            f"exceeds {relative_tolerance:.12g}"
        )

    return {
        "all_values_positive": True,
        "baseline_file": baseline.name,
        "baseline_source_rows": baseline_source_rows,
        "baseline_sha256": _sha256(baseline),
        "baseline_total": float(baseline_values.sum()),
        "candidate_file": candidate.name,
        "candidate_selector": candidate_selector or {},
        "candidate_sha256": _sha256(candidate),
        "candidate_source_rows": candidate_source_rows,
        "candidate_total": float(candidate_values.sum()),
        "key_columns": key_columns,
        "keys_match": True,
        "maximum_absolute_difference": float(absolute_difference.max(initial=0.0)),
        "maximum_relative_difference": maximum_relative_difference,
        "passed": True,
        "rows": int(len(comparison)),
    }


def _parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--moves-baseline", required=True, type=Path)
    parser.add_argument("--moves-candidate", required=True, type=Path)
    parser.add_argument("--nonroad-baseline", required=True, type=Path)
    parser.add_argument("--nonroad-candidate", required=True, type=Path)
    parser.add_argument("--relative-tolerance", default=1e-6, type=float)
    parser.add_argument("--output", required=True, type=Path)
    return parser


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        comparisons = {
            "moves": compare_file(
                name="moves",
                baseline=args.moves_baseline,
                candidate=args.moves_candidate,
                relative_tolerance=args.relative_tolerance,
                candidate_selector={"feedstock_measure": "production"},
            ),
            "nonroad": compare_file(
                name="nonroad",
                baseline=args.nonroad_baseline,
                candidate=args.nonroad_candidate,
                relative_tolerance=args.relative_tolerance,
                candidate_selector={"feedstock_measure": "harvested"},
            ),
        }
    except ComparisonError as exc:
        print(f"comparison error: {exc}", file=sys.stderr)
        return 2
    payload = {
        "comparisons": comparisons,
        "relative_tolerance": args.relative_tolerance,
        "schema_version": 1,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(payload, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
