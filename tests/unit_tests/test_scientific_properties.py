# SPDX-License-Identifier: LicenseRef-FPEAM
"""Property and metamorphic tests for cross-module scientific invariants."""

import math

from hypothesis import given
from hypothesis import strategies as st
import pandas as pd
import pytest

from FPEAM.loss_factors import aggregate_remaining_fraction


_loss = st.floats(
    min_value=0.0,
    max_value=0.95,
    allow_nan=False,
    allow_infinity=False,
    width=64,
)


def _loss_frame(losses):
    return pd.DataFrame(
        {
            "feedstock": ["generated feedstock"] * len(losses),
            "supply_chain_stage": [f"stage-{index}" for index in range(len(losses))],
            "dry_matter_loss": losses,
        }
    )


@given(losses=st.lists(_loss, min_size=1, max_size=20))
def test_remaining_fraction_matches_multiplicative_mass_balance(losses):
    result = aggregate_remaining_fraction(
        _loss_frame(losses),
        feedstocks=["generated feedstock"],
    )
    remaining = result.loc[0, "dry_matter_remaining"]

    assert remaining == pytest.approx(math.prod(1.0 - loss for loss in losses))
    assert 0.0 <= remaining <= 1.0


@given(losses=st.lists(_loss, min_size=2, max_size=20))
def test_loss_aggregation_is_order_and_partition_invariant(losses):
    frame = _loss_frame(losses)
    midpoint = len(losses) // 2
    first_stages = set(frame.loc[: midpoint - 1, "supply_chain_stage"])
    second_stages = set(frame.loc[midpoint:, "supply_chain_stage"])

    full = aggregate_remaining_fraction(frame, ["generated feedstock"])
    reordered = aggregate_remaining_fraction(
        frame.iloc[::-1].reset_index(drop=True),
        ["generated feedstock"],
    )
    first = aggregate_remaining_fraction(
        frame,
        ["generated feedstock"],
        stages=first_stages,
    )
    second = aggregate_remaining_fraction(
        frame,
        ["generated feedstock"],
        stages=second_stages,
    )

    full_remaining = full.loc[0, "dry_matter_remaining"]
    assert reordered.loc[0, "dry_matter_remaining"] == pytest.approx(full_remaining)
    assert first.loc[0, "dry_matter_remaining"] * second.loc[
        0, "dry_matter_remaining"
    ] == pytest.approx(full_remaining)


@given(
    known_losses=st.lists(_loss, min_size=1, max_size=10),
    missing=st.text(min_size=1, max_size=24).filter(lambda value: value != "known"),
)
def test_missing_loss_factor_preserves_mass(known_losses, missing):
    frame = _loss_frame(known_losses).assign(feedstock="known")

    result = aggregate_remaining_fraction(frame, ["known", missing])
    remaining = result.set_index("feedstock")["dry_matter_remaining"]

    assert remaining[missing] == pytest.approx(1.0)
