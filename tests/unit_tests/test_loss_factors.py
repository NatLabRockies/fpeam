# SPDX-License-Identifier: LicenseRef-FPEAM
"""Tests for consistent feedstock-loss fallback behavior."""

import logging

import pandas as pd
import pytest

from FPEAM.loss_factors import aggregate_remaining_fraction


def test_missing_feedstock_defaults_to_zero_loss_and_warns(caplog):
    loss_factors = pd.DataFrame(
        [
            {
                "feedstock": "corn grain",
                "supply_chain_stage": "farm gate",
                "dry_matter_loss": 0.1,
            }
        ]
    )

    with caplog.at_level(logging.WARNING):
        result = aggregate_remaining_fraction(
            loss_factors,
            feedstocks=["corn grain", "barley"],
            stages={"farm gate"},
            context="farm-gate",
        )

    remaining = result.set_index("feedstock")["dry_matter_remaining"]
    assert remaining["corn grain"] == pytest.approx(0.9)
    assert remaining["barley"] == pytest.approx(1.0)
    assert "barley" in caplog.text
    assert "0% loss" in caplog.text


def test_multiple_stage_losses_are_multiplied():
    loss_factors = pd.DataFrame(
        [
            {
                "feedstock": "corn grain",
                "supply_chain_stage": "farm gate",
                "dry_matter_loss": 0.1,
            },
            {
                "feedstock": "corn grain",
                "supply_chain_stage": "transportation",
                "dry_matter_loss": 0.2,
            },
        ]
    )

    result = aggregate_remaining_fraction(loss_factors, feedstocks=["corn grain"])

    assert result.loc[0, "dry_matter_remaining"] == pytest.approx(0.72)


def test_aggregation_does_not_mutate_source_frame():
    loss_factors = pd.DataFrame(
        [
            {
                "feedstock": "corn grain",
                "supply_chain_stage": "farm gate",
                "dry_matter_loss": 0.1,
            }
        ]
    )
    original = loss_factors.copy(deep=True)

    aggregate_remaining_fraction(loss_factors, feedstocks=["corn grain", "barley"])

    pd.testing.assert_frame_equal(loss_factors, original)


def test_empty_request_preserves_numeric_remaining_fraction_dtype():
    loss_factors = pd.DataFrame(columns=["feedstock", "supply_chain_stage", "dry_matter_loss"])

    result = aggregate_remaining_fraction(loss_factors, feedstocks=[])

    assert result.empty
    assert pd.api.types.is_float_dtype(result["dry_matter_remaining"])
