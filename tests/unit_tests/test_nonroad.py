# SPDX-License-Identifier: LicenseRef-FPEAM
"""Contract and numerical tests for the optional NONROAD adapter."""

from io import StringIO
import importlib
import subprocess
from unittest.mock import Mock

import pandas as pd
import pytest

from FPEAM.EngineModules.Module import Module
from FPEAM.EngineModules.NONROAD import NONROAD


nonroad_module = importlib.import_module("FPEAM.EngineModules.NONROAD")


def _nonroad_postprocess_stub(tmp_path):
    nonroad = NONROAD.__new__(NONROAD)
    nonroad.project_path = str(tmp_path)
    nonroad.nr_files = pd.DataFrame(
        [
            {
                "out_opt_dir_names": "f0_t0_a0",
                "state_abbreviation": "AL",
                "feedstock": "corn grain",
                "tillage_type": "conventional",
                "activity": "harvest",
            }
        ]
    )
    nonroad.diesel_thc_voc_conversion = 0.8
    nonroad.diesel_lhv = 2.0
    nonroad.diesel_nh3_ef = 3.0
    nonroad.diesel_pm10topm25 = 0.9
    nonroad.conversion_factors = Module._set_conversions()
    nonroad.region_fips_map = pd.DataFrame([{"fips": "01001", "region": "R1"}])
    return nonroad


def test_postprocess_preserves_pollutant_units_and_identifiers(tmp_path, monkeypatch):
    """A one-row fixture checks every derived pollutant and the ton-to-pound boundary."""
    nonroad = _nonroad_postprocess_stub(tmp_path)
    raw = pd.DataFrame(
        [
            {
                "fips": "01001",
                "thc": 1.0,
                "co": 2.0,
                "nox": 3.0,
                "co2": 4.0,
                "so2": 5.0,
                "pm": 6.0,
                "fuel": 10.0,
            }
        ]
    )
    monkeypatch.setattr(nonroad_module.os.path, "isfile", lambda _path: True)
    monkeypatch.setattr(nonroad_module.pd, "read_csv", lambda *_args, **_kwargs: raw.copy())

    result = nonroad.postprocess()

    assert set(result["module"]) == {"nonroad"}
    assert set(result["region_production"]) == {"R1"}
    assert set(result["activity"]) == {"harvest"}
    amounts = result.set_index("pollutant")["pollutant_amount"].to_dict()
    assert amounts == pytest.approx(
        {
            "co": 4000.0,
            "nox": 6000.0,
            "co2": 8000.0,
            "so2": 10000.0,
            "pm10": 12000.0,
            "pm25": 10800.0,
            "voc": 1600.0,
            "nh3": 0.1322773572,
        }
    )


def test_postprocess_rejects_an_empty_output_set(tmp_path):
    nonroad = _nonroad_postprocess_stub(tmp_path)

    with pytest.raises(FileNotFoundError, match="NONROAD output"):
        nonroad.postprocess()


@pytest.mark.parametrize(
    ("maximum_horsepower", "expected_field"),
    [(100.0, " 100.0"), (100.25, "   100")],
)
def test_population_line_has_stable_fixed_width_fields(maximum_horsepower, expected_field):
    nonroad = NONROAD.__new__(NONROAD)
    nonroad.year = 2020
    output = StringIO()
    row = pd.Series(
        {
            "fips": "01001",
            "SCC": "2260002006",
            "equipment_description": "Agricultural tractor",
            "hpMin": 50,
            "hpMax": maximum_horsepower,
            "hpAvg": 75.0,
            "equipment_lifetime": 5000.0,
            "equipment_population": 1.25,
        }
    )

    nonroad._write_population_file_line(row, output)

    line = output.getvalue()
    assert line.startswith("01001       2020 2260002006")
    assert expected_field in line
    assert line.endswith("        1.2500000 \n")


def test_string_lengths_support_empty_and_unicode_values():
    assert NONROAD._strlist_len(["", "tractor", "NH\N{SUBSCRIPT THREE}"]) == [0, 7, 3]


def test_sorted_unique_strings_supports_pandas_string_arrays():
    values = pd.Series(["harvest", "establishment", "harvest"], dtype="string").unique()

    assert NONROAD._sorted_unique_strings(values).tolist() == ["establishment", "harvest"]


def test_population_horsepower_uses_one_epa_bin_at_shared_boundary():
    candidates = pd.DataFrame(
        {
            "equipment_horsepower": [75.0, 75.0, 75.1, 75.1],
            "hpMin": [50.0, 75.0, 50.0, 75.0],
            "hpMax": [75.0, 100.0, 75.0, 100.0],
        }
    )

    chosen = candidates.loc[NONROAD._population_hp_mask(candidates)]

    assert chosen.index.tolist() == [0, 3]


@pytest.mark.parametrize(
    ("forestry_names", "indicator", "county_amount", "state_amount"),
    [
        (None, "FRM", 2.0, 5.0),
        (["forest residue"], "LOG", 2.0 * 2000.0 / 30.0, 5.0 * 2000.0 / 30.0),
    ],
)
def test_allocate_file_preserves_county_and_state_totals(
    tmp_path, forestry_names, indicator, county_amount, state_amount
):
    nonroad = NONROAD.__new__(NONROAD)
    (tmp_path / "ALLOCATE").mkdir()
    nonroad.project_path = str(tmp_path)
    nonroad.year = 2020
    feedstock = "forest residue" if forestry_names else "corn grain"
    nonroad.forestry_feedstock_names = forestry_names
    nonroad.nr_files = pd.DataFrame(
        [
            {
                "alo_file_names": "AL_case",
                "state_abbreviation": "AL",
                "state_fips": "01",
                "feedstock": feedstock,
                "tillage_type": "conventional",
                "activity": "harvest",
            }
        ]
    )
    nonroad.prod_equip_merge = pd.DataFrame(
        [
            {
                "state_abbreviation": "AL",
                "feedstock": feedstock,
                "tillage_type": "conventional",
                "activity": "harvest",
                "fips": "01001",
                "feedstock_amount": 2.0,
            },
            {
                "state_abbreviation": "AL",
                "feedstock": feedstock,
                "tillage_type": "conventional",
                "activity": "harvest",
                "fips": "01003",
                "feedstock_amount": 3.0,
            },
        ]
    )

    nonroad.create_allocate_files()

    contents = (tmp_path / "ALLOCATE" / "AL_case.alo").read_text()
    assert f"{indicator}  01001      2020    {county_amount}" in contents
    assert f"{indicator}  01000      2020    {state_amount}" in contents
    assert contents.endswith("/END/")


def test_batch_writer_creates_worker_files_and_master_manifest(tmp_path):
    nonroad = NONROAD.__new__(NONROAD)
    (tmp_path / "OPT" / "f0_t0_a0").mkdir(parents=True)
    nonroad.project_path = str(tmp_path)
    nonroad.nonroad_path = r"C:\\NONROAD"
    nonroad.nonroad_exe = "NONROAD.exe"
    nonroad.model_run_title = "scenario"
    nonroad.nr_files = pd.DataFrame(
        [
            {"out_opt_dir_names": "f0_t0_a0", "state_abbreviation": "AL"},
            {"out_opt_dir_names": "f0_t0_a0", "state_abbreviation": "GA"},
        ]
    )

    nonroad.create_batch_files()

    worker = (tmp_path / "OPT" / "f0_t0_a0.bat").read_text()
    assert worker.count("NONROAD.exe") == 2
    assert str(tmp_path / "OPT" / "f0_t0_a0" / "AL.opt") in worker
    assert str(tmp_path / "OPT" / "f0_t0_a0" / "GA.opt") in worker
    master = (tmp_path / "OPT" / "scenario.bat").read_text()
    assert master == f'CALL "{tmp_path / "OPT" / "f0_t0_a0.bat"}"\n'


def test_data_file_resolves_official_uppercase_nonroad_tree(tmp_path):
    expected = tmp_path / "DATA" / "ALLOCATE" / "ALLOCATE.XRF"
    expected.parent.mkdir(parents=True)
    expected.touch()
    nonroad = NONROAD.__new__(NONROAD)
    nonroad.nonroad_path = str(tmp_path)

    assert nonroad._data_file("allocate", "allocate.xrf") == str(expected)


def test_data_file_rejects_missing_nonroad_resource(tmp_path):
    nonroad = NONROAD.__new__(NONROAD)
    nonroad.nonroad_path = str(tmp_path)

    with pytest.raises(FileNotFoundError, match="NONROAD data resource"):
        nonroad._data_file("activity", "activity.dat")


def test_equipment_validation_accepts_in_range_and_rejects_out_of_range(monkeypatch):
    nonroad = NONROAD.__new__(NONROAD)
    nonroad._conn = object()
    nonroad.nonroad_equipment = pd.DataFrame(
        [{"equipment_name": "tractor", "nonroad_equipment_scc": "2260002006"}]
    )
    ranges = pd.DataFrame(
        [{"nonroad_equipment_scc": "2260002006", "hp_min": 25.0, "hp_max": 100.0}]
    )
    monkeypatch.setattr(nonroad_module.pd, "read_sql", lambda **_kwargs: ranges.copy())
    valid = pd.DataFrame([{"equipment_name": "tractor", "equipment_horsepower": 75.0}])

    nonroad.equipment = valid
    assert nonroad.equipment.equals(valid)

    invalid = pd.DataFrame([{"equipment_name": "tractor", "equipment_horsepower": 150.0}])
    with pytest.raises(ValueError, match="invalid HP ranges"):
        nonroad.equipment = invalid


def test_run_executes_each_options_file_with_native_nonroad_on_posix(tmp_path, monkeypatch):
    nonroad = NONROAD.__new__(NONROAD)
    nonroad.status = "new"
    nonroad.project_path = str(tmp_path)
    nonroad.nonroad_path = "/models/nonroad"
    nonroad.nonroad_exe = "NONROAD.linux"
    nonroad.nr_files = pd.DataFrame(
        [
            {"out_opt_dir_names": "f0_t0_a0", "state_abbreviation": "AL"},
            {"out_opt_dir_names": "f0_t0_a0", "state_abbreviation": "GA"},
        ]
    )
    nonroad.create_population_files = Mock()
    nonroad.create_allocate_files = Mock()
    nonroad.create_options_files = Mock()
    nonroad.create_batch_files = Mock()
    expected = pd.DataFrame([{"pollutant": "nox", "pollutant_amount": 1.0}])
    nonroad.postprocess = Mock(return_value=expected)
    run = Mock()
    monkeypatch.setattr(nonroad_module, "_IS_WINDOWS", False)
    monkeypatch.setattr(nonroad_module.subprocess, "run", run)

    nonroad.run()

    nonroad.create_population_files.assert_called_once_with()
    nonroad.create_allocate_files.assert_called_once_with()
    nonroad.create_options_files.assert_called_once_with()
    nonroad.create_batch_files.assert_not_called()
    executable = "/models/nonroad/NONROAD.linux"
    assert run.call_args_list == [
        (
            ([executable, str(tmp_path / "OPT" / "f0_t0_a0" / "AL.opt")],),
            {"cwd": str(tmp_path), "check": True},
        ),
        (
            ([executable, str(tmp_path / "OPT" / "f0_t0_a0" / "GA.opt")],),
            {"cwd": str(tmp_path), "check": True},
        ),
    ]
    assert nonroad.status == "complete"
    assert nonroad.results.equals(expected)


def test_run_uses_checked_master_batch_on_windows(tmp_path, monkeypatch):
    nonroad = NONROAD.__new__(NONROAD)
    nonroad.status = "new"
    nonroad.project_path = str(tmp_path)
    nonroad.master_batch_filepath = str(tmp_path / "OPT" / "scenario.bat")
    nonroad.create_population_files = Mock()
    nonroad.create_allocate_files = Mock()
    nonroad.create_options_files = Mock()
    nonroad.create_batch_files = Mock()
    nonroad.postprocess = Mock(return_value=pd.DataFrame())
    run = Mock()
    monkeypatch.setattr(nonroad_module, "_IS_WINDOWS", True)
    monkeypatch.setattr(nonroad_module.subprocess, "run", run)

    nonroad.run()

    nonroad.create_batch_files.assert_called_once_with()
    run.assert_called_once_with(
        ["cmd", "/c", nonroad.master_batch_filepath],
        cwd=str(tmp_path),
        check=True,
    )
    assert nonroad.status == "complete"


def test_run_records_external_process_failure_and_reraises(tmp_path, monkeypatch):
    nonroad = NONROAD.__new__(NONROAD)
    nonroad.status = "new"
    nonroad.project_path = str(tmp_path)
    nonroad.nonroad_path = "/models/nonroad"
    nonroad.nonroad_exe = "NONROAD.linux"
    nonroad.nr_files = pd.DataFrame([{"out_opt_dir_names": "f0_t0_a0", "state_abbreviation": "AL"}])
    nonroad.create_population_files = Mock()
    nonroad.create_allocate_files = Mock()
    nonroad.create_options_files = Mock()
    nonroad.create_batch_files = Mock()
    nonroad.postprocess = Mock()
    error = subprocess.CalledProcessError(9, "NONROAD.linux")
    monkeypatch.setattr(nonroad_module, "_IS_WINDOWS", False)
    monkeypatch.setattr(nonroad_module.subprocess, "run", Mock(side_effect=error))

    with pytest.raises(subprocess.CalledProcessError) as excinfo:
        nonroad.run()

    assert excinfo.value.returncode == 9
    assert nonroad.status == "failed"
    assert nonroad.results is None
    nonroad.postprocess.assert_not_called()
