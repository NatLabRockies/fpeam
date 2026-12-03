#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-FPEAM
"""Prepare the bounded FPEAM Kestrel qualification work plan."""

import argparse
import json
from pathlib import Path
import re
from types import SimpleNamespace

from FPEAM.work_units import WorkPlan, fpeam_work_unit


_REVISION = re.compile(r"^[0-9a-f]{7,40}$")


def _validated_revision(value, label):
    if not isinstance(value, str) or not _REVISION.fullmatch(value):
        raise ValueError(f"{label} revision must be a 7- to 40-character lowercase Git SHA")
    return value


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.strip() + "\n", encoding="utf-8")


def _run_config(scenario, output_directory, module):
    return f"""
[run_config]
scenario_name = {scenario}
project_path = {output_directory}
modules = {module}
logger_level = INFO
use_router_engine = False
equipment = data/equipment/equipment_sample_bc1060_mhle_2017.csv
production = data/production/production_sample_bc1060_mhle_2017.csv
feedstock_loss_factors = data/inputs/feedstock_loss_factors.csv
forestry_feedstock_names = forest whole tree, forest residues
transportation_graph = data/inputs/transportation_graph.csv
vmt_short_haul = 20
truck_capacity = data/inputs/truck_capacity.csv
node_locations = data/inputs/node_locations.csv
backfill = True
"""


def _moves_config():
    return """
[moves]
moves_by_state = True
moves_by_state_and_feedstock = False
use_cached_results = False
feedstock_measure_type = production
pop_short_haul = 1
hpmsv_type_id = 60
source_type_id = 61
year = 2017
moves_db_host = 127.0.0.1
moves_db_port = 43306
moves_db_user = moves
moves_database = movesdb20241112
moves_output_db = fpeam_kestrel_moves_output
moves_version = MOVES5.0.1
moves_datafiles_path = /tmp/fpeam-moves-data
moves_path = /tmp/fpeam-kestrel-moves
moves_home = /tmp/fpeam-kestrel-moves
moves_worker_config = /tmp/fpeam-kestrel-moves/WorkerConfiguration.txt
mysql_binary = /usr/bin/false
avft = data/inputs/avft.csv
region_fips_map = data/inputs/region_fips_map.csv

[[vmt_fraction]]
rural_restricted = 0.30
rural_unrestricted = 0.28
urban_restricted = 0.21
urban_unrestricted = 0.21

[[moves_timespan]]
month = 1,
day = 5
beginning_hour = 8
ending_hour = 8
"""


def _nonroad_config():
    return """
[nonroad]
year = 2017
nonroad_datafiles_path = /tmp/nr
encode_names = True
feedstock_measure_type = harvested
irrigation_feedstock_measure_type = planted
time_resource_name = time
irrigated_feedstock_names = corn grain,
region_fips_map = data/inputs/region_fips_map.csv
nonroad_equipment = data/inputs/nonroad_equipment.csv
irrigation = data/inputs/irrigation.csv
nonroad_database = movesdb20241112
nonroad_db_port = 43306
nonroad_db_user = moves
nonroad_db_host = 127.0.0.1
nonroad_path = /tmp/fpeam-nonroad
nonroad_exe = NONROAD.linux
nonroad_temp_min = 50.0
nonroad_temp_max = 68.8
nonroad_temp_mean = 60.0
diesel_lhv = 0.12845
diesel_nh3_ef = 0.68
diesel_thc_voc_conversion = 1.053
diesel_pm10topm25 = 0.97
"""


def prepare(*, root, account, fpeam_revision, moves_revision):
    """Write configs and an immutable two-unit work plan below ``root``."""

    fpeam_revision = _validated_revision(fpeam_revision, "FPEAM")
    moves_revision = _validated_revision(moves_revision, "MOVES")
    root = Path(root).expanduser().resolve()
    run_root = root / "runs" / fpeam_revision
    config_root = run_root / "configs"
    moves_output = run_root / "outputs" / "moves"
    nonroad_output = run_root / "outputs" / "nonroad"
    result_root = run_root / "work-results"
    for directory in (config_root, moves_output, nonroad_output, result_root):
        directory.mkdir(parents=True, exist_ok=True)

    moves_run = config_root / "moves-run.ini"
    nonroad_run = config_root / "nonroad-run.ini"
    moves_config = config_root / "moves.ini"
    nonroad_config = config_root / "nonroad.ini"
    _write(moves_run, _run_config("moves_kestrel_2017", moves_output, "MOVES"))
    _write(nonroad_run, _run_config("nonroad_kestrel_2017", nonroad_output, "NONROAD"))
    _write(moves_config, _moves_config())
    _write(nonroad_config, _nonroad_config())

    units = (
        fpeam_work_unit(
            unit_id="moves-bc1060-2017",
            scenario_name="moves_kestrel_2017",
            working_directory=run_root,
            output_directory="outputs/moves",
            run_config="configs/moves-run.ini",
            moves_config="configs/moves.ini",
            resources=("database:moves-bc1060-2017",),
            metadata={"external_model": "MOVES5.0.1", "representative_fips": "51101"},
            timeout_seconds=14400,
        ),
        fpeam_work_unit(
            unit_id="nonroad-bc1060-2017",
            scenario_name="nonroad_kestrel_2017",
            working_directory=run_root,
            output_directory="outputs/nonroad",
            run_config="configs/nonroad-run.ini",
            nonroad_config="configs/nonroad.ini",
            resources=("database:nonroad-bc1060-2017",),
            metadata={"external_model": "NONROAD NR08a", "expected_invocations": 15},
            timeout_seconds=14400,
        ),
    )
    plan = WorkPlan.create(
        scenario="kestrel-external-model-qualification",
        units=units,
        metadata={
            "account": account,
            "fpeam_revision": fpeam_revision,
            "input_case": "packaged-2017-bc1060",
            "moves_database": "movesdb20241112",
            "moves_revision": moves_revision,
            "scheduler": "Slurm",
            "site": "Kestrel",
        },
    )
    plan_path = run_root / "work-plan.json"
    plan.write(plan_path)
    return SimpleNamespace(
        plan=plan_path,
        moves_config=moves_config,
        nonroad_config=nonroad_config,
        run_root=run_root,
        result_root=result_root,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--account", required=True)
    parser.add_argument("--fpeam-revision", required=True)
    parser.add_argument("--moves-revision", required=True)
    args = parser.parse_args(argv)
    artifacts = prepare(
        root=args.root,
        account=args.account,
        fpeam_revision=args.fpeam_revision,
        moves_revision=args.moves_revision,
    )
    payload = json.loads(artifacts.plan.read_text(encoding="utf-8"))
    print(json.dumps({"plan": str(artifacts.plan), "plan_id": payload["plan_id"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
