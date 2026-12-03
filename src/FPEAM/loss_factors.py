# SPDX-License-Identifier: LicenseRef-FPEAM
"""Shared feedstock dry-matter loss calculations."""

from collections.abc import Iterable

import pandas as pd

from . import utils

LOGGER = utils.logger(name=__name__)


def aggregate_remaining_fraction(
    loss_factors,
    feedstocks: Iterable[str],
    stages: set[str] | None = None,
    context: str = "supply-chain",
):
    """Return one dry-matter remaining fraction for every requested feedstock.

    Explicit loss rows are converted to remaining fractions and multiplied
    across the selected supply-chain stages. A feedstock with no matching row
    receives a remaining fraction of 1.0 (zero loss) and produces a warning.
    The input frame is never mutated.
    """

    requested = pd.DataFrame(
        {"feedstock": pd.Series(feedstocks, dtype="object").dropna().astype(str).unique()}
    )
    if requested.empty:
        return pd.DataFrame(
            {
                "feedstock": pd.Series(dtype="object"),
                "dry_matter_remaining": pd.Series(dtype="float64"),
            }
        )

    factors = loss_factors[["feedstock", "supply_chain_stage", "dry_matter_loss"]].copy()
    if stages is not None:
        factors = factors[factors["supply_chain_stage"].isin(stages)]

    factors["dry_matter_loss"] = pd.to_numeric(factors["dry_matter_loss"], errors="raise")
    factors["dry_matter_remaining"] = 1.0 - factors["dry_matter_loss"]
    aggregated = (
        factors[["feedstock", "dry_matter_remaining"]]
        .groupby("feedstock", as_index=False)
        .prod(numeric_only=True)
    )

    result = requested.merge(aggregated, on="feedstock", how="left", validate="one_to_one")
    missing = sorted(result.loc[result["dry_matter_remaining"].isna(), "feedstock"].tolist())
    if missing:
        LOGGER.warning(
            "No %s loss factor was provided for feedstock(s) %s; assuming 0%% loss.",
            context,
            ", ".join(missing),
        )
        result["dry_matter_remaining"] = result["dry_matter_remaining"].fillna(1.0)

    return result
