# SPDX-License-Identifier: LicenseRef-FPEAM
"""Workflow tests for MOVES request planning and external command orchestration."""

import importlib
from unittest.mock import Mock

import pandas as pd
import pytest

from FPEAM.EngineModules.MOVES import MOVES


moves_module = importlib.import_module("FPEAM.EngineModules.MOVES")


def _moves_run_stub(tmp_path):
    moves = MOVES.__new__(MOVES)
    moves.status = "new"
    moves._create_output_database = Mock()
    moves.region_fips_map = pd.DataFrame([{"region": "R1", "fips": "01001"}])
    moves.production = pd.DataFrame(
        [
            {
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
    moves.feedstock_measure_type = "production"
    moves.feedstock_loss_factors = pd.DataFrame(
        [
            {
                "feedstock": "corn grain",
                "supply_chain_stage": "farm gate",
                "dry_matter_loss": 0.1,
            }
        ]
    )
    moves.moves_by_state = False
    moves.moves_by_state_and_feedstock = False
    moves.use_cached_results = False
    moves._create_national_data = Mock()
    moves._create_county_data = Mock()
    moves.moves_home = str(tmp_path / "MOVES")
    moves.moves_path = moves.moves_home
    moves.moves_worker_config = str(tmp_path / "MOVES" / "WorkerConfiguration.txt")
    moves.db_host = "localhost"
    moves._config = {
        "moves_db_host": "localhost",
        "moves_db_user": "user",
        "moves_db_pass": "password",
        "moves_db_port": 3306,
        "moves_output_db": "fpeam_output",
    }
    cursor = Mock()
    moves.conn = Mock()
    moves.conn.cursor.return_value = cursor

    def create_import(fips):
        moves.db_in = f"fips_{fips}_2020_MOVES5_in"
        moves.xmlimport_filename = str(tmp_path / f"{fips}_import.mrs")

    def create_runspec(fips):
        moves.runspec_filename = str(tmp_path / f"{fips}_runspec.mrs")

    moves._create_xml_import = Mock(side_effect=create_import)
    moves._create_xml_runspec = Mock(side_effect=create_runspec)
    expected = pd.DataFrame([{"pollutant": "nox", "pollutant_amount": 1.0}])
    moves.postprocess = Mock(return_value=expected)
    return moves, cursor, expected


def test_run_applies_farm_gate_losses_and_executes_one_county(tmp_path, monkeypatch):
    moves, cursor, expected = _moves_run_stub(tmp_path)
    commands = []
    monkeypatch.setattr(
        moves_module,
        "_run_moves_command",
        lambda **kwargs: commands.append(kwargs),
    )

    moves.run()

    moves._create_output_database.assert_called_once_with()
    moves._create_national_data.assert_called_once_with()
    moves._create_county_data.assert_called_once_with(fips="01001")
    moves._create_xml_import.assert_called_once_with(fips="01001")
    moves._create_xml_runspec.assert_called_once_with(fips="01001")
    assert [command["flag"] for command in commands] == ["-i", "-r"]
    assert [command["database_port"] for command in commands] == [3306, 3306]
    assert commands[0]["worker_config"] is None
    assert commands[1]["worker_config"] == moves.moves_worker_config
    assert moves.moves_run_list.to_dict("records") == [
        {"MOVES_run_fips": "01001", "MOVES_run_state": "01"}
    ]
    assert moves.prod_moves_runs["feedstock_amount"].iloc[0] == pytest.approx(90.0)
    assert cursor.execute.call_count == 2
    assert moves.status == "complete"
    assert moves.results.equals(expected)


def test_cached_county_skips_external_execution_but_still_postprocesses(tmp_path, monkeypatch):
    moves, _cursor, expected = _moves_run_stub(tmp_path)
    moves.use_cached_results = True
    moves._get_cached_results = Mock(return_value=["01001"])
    command = Mock()
    monkeypatch.setattr(moves_module, "_run_moves_command", command)

    moves.run()

    moves._get_cached_results.assert_called_once_with()
    moves._create_output_database.assert_not_called()
    moves._create_national_data.assert_not_called()
    command.assert_not_called()
    moves.postprocess.assert_called_once_with()
    assert moves.status == "complete"
    assert moves.results.equals(expected)


def test_postprocess_failure_sets_failed_status(tmp_path, monkeypatch):
    moves, _cursor, _expected = _moves_run_stub(tmp_path)
    moves.use_cached_results = True
    moves._get_cached_results = Mock(return_value=["01001"])
    moves.postprocess = Mock(side_effect=RuntimeError("invalid MOVES result"))
    monkeypatch.setattr(moves_module, "_run_moves_command", Mock())

    with pytest.raises(RuntimeError, match="invalid MOVES result"):
        moves.run()

    assert moves.status == "failed"
    assert moves.results is None


def _run_from_cache(moves, cached_fips, monkeypatch):
    moves.use_cached_results = True
    moves._get_cached_results = Mock(return_value=cached_fips)
    monkeypatch.setattr(moves_module, "_run_moves_command", Mock())
    moves.run()


def test_state_mode_selects_county_with_largest_farm_gate_mass(tmp_path, monkeypatch):
    moves, _cursor, _expected = _moves_run_stub(tmp_path)
    moves.region_fips_map = pd.DataFrame(
        [
            {"region": "R1", "fips": "01001"},
            {"region": "R2", "fips": "01003"},
        ]
    )
    second = moves.production.iloc[0].copy()
    second["region_production"] = "R2"
    second["feedstock_amount"] = 10.0
    moves.production = pd.concat([moves.production, second.to_frame().T], ignore_index=True)
    moves.moves_by_state = True

    _run_from_cache(moves, ["01001"], monkeypatch)

    assert moves.moves_run_list.to_dict("records") == [
        {"MOVES_run_fips": "01001", "MOVES_run_state": "01"}
    ]
    assert set(moves.prod_moves_runs["MOVES_run_fips"]) == {"01001"}


def test_state_feedstock_mode_maps_each_feedstock_to_its_peak_county(tmp_path, monkeypatch):
    moves, _cursor, _expected = _moves_run_stub(tmp_path)
    moves.region_fips_map = pd.DataFrame(
        [
            {"region": "R1", "fips": "01001"},
            {"region": "R2", "fips": "01003"},
        ]
    )
    rows = []
    for region, feedstock, amount in (
        ("R1", "corn grain", 100.0),
        ("R2", "corn grain", 10.0),
        ("R1", "forest residues", 5.0),
        ("R2", "forest residues", 200.0),
    ):
        row = moves.production.iloc[0].copy()
        row["region_production"] = region
        row["feedstock"] = feedstock
        row["feedstock_amount"] = amount
        rows.append(row)
    moves.production = pd.DataFrame(rows)
    moves.feedstock_loss_factors = pd.DataFrame(
        [
            {
                "feedstock": feedstock,
                "supply_chain_stage": "farm gate",
                "dry_matter_loss": 0.0,
            }
            for feedstock in ("corn grain", "forest residues")
        ]
    )
    moves.moves_by_state_and_feedstock = True

    _run_from_cache(moves, ["01001", "01003"], monkeypatch)

    representatives = moves.moves_run_list.set_index("feedstock")["MOVES_run_fips"].to_dict()
    assert representatives == {"corn grain": "01001", "forest residues": "01003"}
    assigned = moves.prod_moves_runs.groupby("feedstock")["MOVES_run_fips"].unique().to_dict()
    assert {key: values.tolist() for key, values in assigned.items()} == {
        "corn grain": ["01001"],
        "forest residues": ["01003"],
    }


def test_county_mode_preserves_each_production_countys_fips(tmp_path, monkeypatch):
    moves, _cursor, _expected = _moves_run_stub(tmp_path)
    moves.region_fips_map = pd.DataFrame(
        [
            {"region": "R1", "fips": "01001"},
            {"region": "R2", "fips": "01003"},
        ]
    )
    second = moves.production.iloc[0].copy()
    second["region_production"] = "R2"
    moves.production = pd.concat([moves.production, second.to_frame().T], ignore_index=True)

    _run_from_cache(moves, ["01001", "01003"], monkeypatch)

    assigned = moves.prod_moves_runs.set_index("region_production")["MOVES_run_fips"].to_dict()
    assert assigned == {"R1": "01001", "R2": "01003"}
    assert len(moves.prod_moves_runs) == 2
