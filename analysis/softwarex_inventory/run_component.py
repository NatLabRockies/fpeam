# SPDX-License-Identifier: LicenseRef-FPEAM
"""Run and check one FPEAM component for the BC1060 inventory."""

import argparse
import json
import logging
import re
from pathlib import Path

from configobj import ConfigObj

from FPEAM.FPEAM import FPEAM
from FPEAM.IO import load_configs

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "src/FPEAM/data"
AMMONIA = ROOT / "analysis/softwarex_ammonia/data"
RATE_MODES = {"base", "neutral", "adjusted"}


def write_config(path, section, values):
    config = ConfigObj()
    config[section] = values
    config.filename = str(path)
    config.write()
    return str(path)


def audit_nonroad(module):
    """Reject missing native results and record cases with unmapped inputs."""
    native = Path(module.project_path)
    accepted = []
    excluded = []
    mapped = set(module.nonroad_equipment.dropna(subset=["nonroad_equipment_scc"]).equipment_name)
    runs = module.prod_equip_merge.groupby(
        ["state_abbreviation", "feedstock", "tillage_type", "activity"], sort=False
    )
    for index, case in module.nr_files.iterrows():
        state = case.state_abbreviation
        relative = Path(case.out_opt_dir_names) / state
        options = (native / "OPT" / relative).with_suffix(".opt")
        output = (native / "OUT" / relative).with_suffix(".out")
        messages = native / "MESSAGES" / f"{case.msg_file_names}.msg"
        population = native / "POP" / f"{case.pop_file_names}.pop"
        for path in (options, output, messages, population):
            if not path.is_file():
                raise ValueError(f"Missing NONROAD artifact: {path}")
        pop_text = population.read_text(encoding="ascii")
        detail = messages.read_text(encoding="ascii", errors="replace")
        populated = re.search(r"^\d{5}\s", pop_text, re.MULTILINE) is not None
        if output.stat().st_size == 0:
            key = (state, case.feedstock, case.tillage_type, case.activity)
            group = runs.get_group(key)
            active = sorted(group.loc[group.total_annual_rate.gt(0), "equipment_name"].unique())
            if (
                populated
                or any(name in mapped for name in active)
                or "Could not find any population data" not in detail
            ):
                raise ValueError(f"Unexpected empty NONROAD result: {output}")
            excluded.append(
                {
                    "case": str(relative),
                    "state": state,
                    "feedstock": case.feedstock,
                    "tillage": case.tillage_type,
                    "activity": case.activity,
                    "equipment_without_mapping": active,
                }
            )
            continue
        if re.search(r"^\s*ERROR:", detail, re.MULTILINE) or not populated:
            raise ValueError(f"Unexpected NONROAD error or empty population: {messages}")
        with output.open(encoding="ascii") as stream:
            header = "".join(stream.readline() for _ in range(10))
        if "Total for year: 2017" not in header or "Tons/Year" not in header:
            raise ValueError(f"Unexpected NONROAD output year or unit: {output}")
        accepted.append(index)
    if not accepted:
        raise ValueError("No accepted NONROAD cases")
    total = len(module.nr_files)
    module.nr_files = module.nr_files.loc[accepted]
    return {
        "requested_cases": total,
        "accepted_cases": len(accepted),
        "cases_without_mapped_equipment": excluded,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["pilot", "nonroad", "dust", *sorted(RATE_MODES)])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--nonroad-config", type=Path)
    parser.add_argument(
        "--coverage-inputs", type=Path, help="Directory from prepare_coverage_inputs.py"
    )
    parser.add_argument("--existing-native-directory", type=Path)
    args = parser.parse_args()
    pilot = args.mode == "pilot"
    if not pilot and args.coverage_inputs is None:
        parser.error("the full BC1060 scenario requires --coverage-inputs")
    inputs = args.coverage_inputs.resolve() if args.coverage_inputs else DATA / "inputs"
    logging.basicConfig(level=logging.INFO)
    folder = args.output.resolve() / args.mode
    folder.mkdir(parents=True, exist_ok=False)
    module_name = (
        "NONROAD"
        if args.mode in {"pilot", "nonroad"}
        else "fugitivedust"
        if args.mode == "dust"
        else "emissionfactors"
    )
    equipment_file = (
        DATA / "equipment/equipment_sample_bc1060_mhle_2017.csv"
        if pilot
        else inputs / "bts16_equipment.csv"
    )
    production_file = (
        "production_sample_bc1060_mhle_2017.csv"
        if args.mode == "pilot"
        else "production_2017_bc1060.csv"
    )
    config = write_config(
        folder / "run.ini",
        "run_config",
        {
            "scenario_name": "p" if args.mode == "pilot" else "n",
            "project_path": str(folder),
            "modules": [module_name],
            "use_router_engine": False,
            "vmt_short_haul": 20,
            "equipment": str(equipment_file),
            "production": str(DATA / "production" / production_file),
            "feedstock_loss_factors": str(DATA / "inputs/feedstock_loss_factors.csv"),
            "truck_capacity": str(inputs / "truck_capacity.csv"),
            "forestry_feedstock_names": ["forest whole tree", "forest residues"],
            "backfill": True,
        },
    )
    if module_name == "emissionfactors":
        rates = {"resource_distribution": str(inputs / "resource_distribution.csv")}
        if args.mode != "base":
            rates.update(
                {
                    "provider": "ammonia_fertilizer",
                    "provider_params": str(AMMONIA / "ammonia_provider_params.csv"),
                }
            )
        if args.mode == "adjusted":
            rates["geophysical_context"] = str(AMMONIA / "county_geophysical_context.csv")
        extra = write_config(folder / "factors.ini", module_name, rates)
    elif module_name == "fugitivedust":
        extra = write_config(
            folder / "dust.ini",
            module_name,
            {"fugitive_dust_factors": str(inputs / "fugitive_dust_emission_factors.csv")},
        )
    else:
        extra = str(args.nonroad_config) if args.nonroad_config else None
    if args.existing_native_directory and module_name != "NONROAD":
        parser.error("only NONROAD can collect from an existing native directory")
    if module_name == "NONROAD" and not extra:
        parser.error("NONROAD requires --nonroad-config")
    loaded = load_configs(config, extra)
    if module_name == "NONROAD":
        new_native = (
            Path(loaded["nonroad"]["nonroad_datafiles_path"]).resolve()
            / loaded["run_config"]["scenario_name"]
        )
        if new_native.exists():
            parser.error("use a fresh NONROAD scratch path to preserve existing native results")
    with FPEAM(run_config=loaded) as model:
        module = getattr(model, module_name)
        if module_name == "NONROAD":
            if args.existing_native_directory:
                module.project_path = str(args.existing_native_directory.resolve())
            else:
                module.create_population_files()
                module.create_allocate_files()
                module.create_options_files()
                module._execute_nonroad()
            evidence = audit_nonroad(module)
            results = module.postprocess()
            (folder / "native_verification.json").write_text(
                json.dumps(evidence, indent=2) + "\n", encoding="utf-8"
            )
        else:
            module.run()
            if module.status != "complete":
                raise RuntimeError(f"{args.mode} failed")
            results = module.results
        if results.empty:
            raise ValueError(f"{args.mode} has no results")
        results.to_csv(folder / "component.csv", index=False)


if __name__ == "__main__":
    main()
