# SPDX-License-Identifier: LicenseRef-FPEAM
"""Numerical regression tests for MOVES result postprocessing."""

import importlib
from unittest.mock import Mock

import pandas as pd
import pytest

from FPEAM.EngineModules.Module import Module
from FPEAM.EngineModules.MOVES import MOVES


moves_module = importlib.import_module("FPEAM.EngineModules.MOVES")


def test_postprocess_combines_running_and_start_emissions(monkeypatch):
    """Running and per-vehicle emissions must survive the common output aggregation."""
    moves = MOVES.__new__(MOVES)
    cursor = Mock()
    moves.conn = Mock()
    moves.conn.cursor.return_value = cursor
    moves.moves_database = "movesdb"
    moves.moves_output_db = "fpeam_output"
    moves.source_type_id = 61
    moves.year = 2020
    moves.month = [1]
    moves.day = 5
    moves.moves_run_list = pd.DataFrame([{"MOVES_run_fips": "01001"}])
    moves.roadtypevmt = pd.DataFrame(
        [{"roadTypeID": 2, "sourceTypeID": 61, "roadTypeVMTFraction": 0.25}]
    )
    moves.pollutant_names = pd.DataFrame([{"pollutant": "NOX", "pollutantID": 3}])
    moves.prod_moves_runs = pd.DataFrame(
        [
            {
                "fips": "01001",
                "MOVES_run_fips": "01001",
                "state": "01",
                "region_production": "R1",
                "region_destination": "D1",
                "tillage_type": "conventional",
                "feedstock": "corn grain",
                "feedstock_measure": "production",
                "feedstock_amount": 100.0,
                "source_lon": -86.6,
                "source_lat": 32.5,
                "destination_lon": -87.6,
                "destination_lat": 33.5,
            }
        ]
    )
    moves.truck_capacity = pd.DataFrame([{"feedstock": "corn grain", "truck_capacity": 20.0}])
    moves._router = None
    moves.vmt_short_haul = 10.0
    moves.conversion_factors = Module._set_conversions()

    rate_per_distance = pd.DataFrame(
        [
            {
                "MOVESScenarioID": "01001_2020_1_5",
                "MOVESRunID": 1,
                "yearID": 2020,
                "monthID": 1,
                "dayID": 5,
                "hourID": 1,
                "pollutantID": 3,
                "processID": 1,
                "fuelTypeID": 2,
                "modelYearID": 2020,
                "roadTypeID": 2,
                "avgSpeedBinID": 1,
                "ratePerDistance": 10.0,
                "fips": "01001",
            }
        ]
    )
    rate_per_vehicle = pd.DataFrame(
        [
            {
                "MOVESScenarioID": "01001_2020_1_5",
                "MOVESRunID": 1,
                "yearID": 2020,
                "monthID": 1,
                "dayID": 5,
                "hourID": 1,
                "pollutantID": 3,
                "processID": 2,
                "fuelTypeID": 2,
                "modelYearID": 2020,
                "ratePerVehicle": 4.0,
                "fips": "01001",
            }
        ]
    )
    average_speed = pd.DataFrame(
        [
            {
                "roadTypeID": 2,
                "avgSpeedBinID": 1,
                "avgSpeedFraction": 0.5,
                "hourID": 1,
                "dayID": 5,
            }
        ]
    )
    day_vmt = pd.DataFrame([{"monthID": 1, "roadTypeID": 2, "dayID": 5, "dayVMTFraction": 0.2}])

    def fake_read_sql(query, _connection):
        normalized = query.lower()
        if "from fpeam_output.rateperdistance" in normalized:
            return rate_per_distance.copy()
        if "from  fpeam_output.ratepervehicle" in normalized:
            return rate_per_vehicle.copy()
        if "from movesdb.avgspeeddistribution" in normalized:
            return average_speed.copy()
        if "movesdb.dayvmtfraction" in normalized:
            return day_vmt.copy()
        raise AssertionError(f"Unexpected query: {query}")

    monkeypatch.setattr(moves_module.pd, "read_sql", fake_read_sql)

    result = moves.postprocess()

    # Weighted running rate: 10 * 0.5 * 0.25 * 0.2 = 0.25 g/mi.
    # Trips: max(2 * 100 / 20 - 1, 1) = 9. Running = 0.25 * 10 * 9 = 22.5 g.
    # Start/hotelling = 4 * 9 = 36 g. Total = 58.5 g.
    assert len(result) == 1
    row = result.iloc[0]
    assert row["pollutant"] == "nox"
    assert row["region_transportation"] == "R1"
    assert row["pollutant_amount"] == pytest.approx(58.5 * 0.002204623)
    moves.conn.cursor.assert_not_called()


def test_postprocess_rejects_empty_external_model_results(monkeypatch):
    moves = MOVES.__new__(MOVES)
    moves.conn = Mock()
    moves.moves_database = "movesdb"
    moves.moves_output_db = "fpeam_output"
    moves.source_type_id = 61
    moves.year = 2020
    moves.month = [1]
    moves.day = 5
    moves.moves_run_list = pd.DataFrame([{"MOVES_run_fips": "01001"}])

    def fake_read_sql(query, _connection):
        normalized = query.lower()
        if "rateperdistance" in normalized:
            return pd.DataFrame(columns=["fips"])
        if "ratepervehicle" in normalized:
            return pd.DataFrame(columns=["fips"])
        raise AssertionError(f"Postprocessing continued after empty MOVES output: {query}")

    monkeypatch.setattr(moves_module.pd, "read_sql", fake_read_sql)

    with pytest.raises(RuntimeError, match="no rows for requested FIPS.*01001"):
        moves.postprocess()
