# SPDX-License-Identifier: LicenseRef-FPEAM
"""Contract tests for scheduler-neutral FPEAM work units."""

import json
from importlib.resources import files
from pathlib import Path
import sys

import pytest

from FPEAM.work_units import (
    OutputSpec,
    WorkPlan,
    WorkUnit,
    WorkUnitContractError,
    collect_results,
    execute_unit,
    fpeam_work_unit,
    main,
    run_local,
)


def _write_command(output_name="result.txt", text="complete"):
    return (
        sys.executable,
        "-c",
        f"from pathlib import Path; Path({output_name!r}).write_text({text!r}, encoding='utf-8')",
    )


def _plan(tmp_path, *, command=None, unit_id="moves-01001"):
    unit = WorkUnit(
        unit_id=unit_id,
        module="MOVES",
        command=command or _write_command(),
        working_directory=str(tmp_path),
        expected_outputs=(OutputSpec("result.txt"),),
        resources=("database:moves-01001",),
        metadata={"fips": "01001"},
    )
    return WorkPlan.create(scenario="qualification", units=(unit,))


def test_plan_identifier_is_deterministic_and_round_trips(tmp_path):
    first = _plan(tmp_path)
    second = _plan(tmp_path)
    manifest = tmp_path / "work-plan.json"

    first.write(manifest)
    restored = WorkPlan.read(manifest)

    assert first.plan_id == second.plan_id
    assert restored == first
    assert json.loads(manifest.read_text(encoding="utf-8"))["plan_id"] == first.plan_id


def test_versioned_json_schemas_are_packaged_with_the_contract():
    schema_root = files("FPEAM.schemas")
    plan_schema = json.loads(schema_root.joinpath("work-plan-v1.schema.json").read_text())
    result_schema = json.loads(schema_root.joinpath("work-result-v1.schema.json").read_text())

    assert plan_schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert plan_schema["properties"]["schema_version"]["const"] == 1
    assert set(plan_schema["required"]) == {
        "schema_version",
        "plan_id",
        "scenario",
        "metadata",
        "units",
    }
    assert result_schema["properties"]["schema_version"]["const"] == 1
    assert "unit_digest" in result_schema["required"]
    assert "attempt" in result_schema["required"]


def test_plan_rejects_duplicate_or_unsafe_unit_identifiers(tmp_path):
    unit = _plan(tmp_path).units[0]

    with pytest.raises(WorkUnitContractError, match="duplicate unit_id"):
        WorkPlan.create(scenario="duplicate", units=(unit, unit))
    with pytest.raises(WorkUnitContractError, match="unit_id"):
        WorkUnit(
            unit_id="../escape",
            module="NONROAD",
            command=_write_command(),
            working_directory=str(tmp_path),
            expected_outputs=(OutputSpec("result.txt"),),
        )


def test_contract_rejects_ambiguous_sequence_and_metadata_shapes(tmp_path):
    with pytest.raises(WorkUnitContractError, match="command"):
        WorkUnit(
            unit_id="bad-command",
            module="MOVES",
            command="python script.py",
            working_directory=str(tmp_path),
            expected_outputs=(OutputSpec("result.txt"),),
        )
    with pytest.raises(WorkUnitContractError, match="resources"):
        WorkUnit(
            unit_id="bad-resources",
            module="MOVES",
            command=_write_command(),
            working_directory=str(tmp_path),
            expected_outputs=(OutputSpec("result.txt"),),
            resources="database:shared",
        )
    with pytest.raises(WorkUnitContractError, match="metadata"):
        WorkUnit(
            unit_id="bad-metadata",
            module="MOVES",
            command=_write_command(),
            working_directory=str(tmp_path),
            expected_outputs=(OutputSpec("result.txt"),),
            metadata=["not", "an", "object"],
        )
    with pytest.raises(WorkUnitContractError, match="units"):
        WorkPlan.create(scenario="bad-units", units="not-a-sequence-of-units")


def test_plan_detects_manifest_tampering(tmp_path):
    manifest = tmp_path / "work-plan.json"
    _plan(tmp_path).write(manifest)
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    payload["scenario"] = "changed-after-signing"
    manifest.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(WorkUnitContractError, match="plan_id"):
        WorkPlan.read(manifest)


def test_plan_rejects_nonobject_or_unknown_manifest_fields(tmp_path):
    manifest = tmp_path / "work-plan.json"
    manifest.write_text("[]", encoding="utf-8")
    with pytest.raises(WorkUnitContractError, match="JSON object"):
        WorkPlan.read(manifest)

    payload = _plan(tmp_path).to_dict()
    payload["unreviewed_extension"] = True
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(WorkUnitContractError, match="unexpected field"):
        WorkPlan.read(manifest)


def test_execute_detects_in_memory_plan_mutation(tmp_path):
    plan = _plan(tmp_path)
    plan.metadata["changed"] = True

    with pytest.raises(WorkUnitContractError, match="plan_id"):
        execute_unit(plan, "moves-01001", tmp_path / "work-results")


def test_execute_unit_records_logs_output_digest_and_result(tmp_path):
    plan = _plan(tmp_path)
    result_dir = tmp_path / "work-results"

    result = execute_unit(plan, "moves-01001", result_dir)

    assert result.status == "complete"
    assert result.return_code == 0
    assert result.attempt == 1
    assert result.plan_id == plan.plan_id
    assert result.unit_digest == plan.units[0].digest
    assert result.outputs[0].path == "result.txt"
    assert result.outputs[0].size == len("complete")
    assert len(result.outputs[0].sha256) == 64
    assert (result_dir / "moves-01001.result.json").is_file()
    assert (result_dir / "logs" / "moves-01001.attempt-0001.stdout.log").is_file()
    assert (result_dir / "logs" / "moves-01001.attempt-0001.stderr.log").is_file()


def test_execute_unit_records_failure_without_hiding_it(tmp_path):
    command = (sys.executable, "-c", "raise SystemExit(7)")
    plan = _plan(tmp_path, command=command)
    result_dir = tmp_path / "work-results"

    result = execute_unit(plan, "moves-01001", result_dir)

    assert result.status == "failed"
    assert result.return_code == 7
    with pytest.raises(WorkUnitContractError, match="failed"):
        collect_results(plan, result_dir)


def test_failed_unit_can_be_retried_without_forcing_a_completed_unit(tmp_path):
    command = (
        sys.executable,
        "-c",
        "from pathlib import Path; "
        "marker=Path('attempted'); "
        "first=not marker.exists(); "
        "marker.touch(); "
        "Path('result.txt').write_text('complete', encoding='utf-8') if not first else None; "
        "raise SystemExit(5 if first else 0)",
    )
    plan = _plan(tmp_path, command=command)
    result_dir = tmp_path / "work-results"

    first = execute_unit(plan, "moves-01001", result_dir)
    second = execute_unit(plan, "moves-01001", result_dir)
    third = execute_unit(plan, "moves-01001", result_dir)

    assert first.status == "failed"
    assert first.attempt == 1
    assert second.status == "complete"
    assert second.attempt == 2
    assert third == second
    assert (result_dir / "history" / "moves-01001.attempt-0001.result.json").is_file()
    assert (result_dir / "logs" / "moves-01001.attempt-0001.stderr.log").is_file()
    assert (result_dir / "logs" / "moves-01001.attempt-0002.stderr.log").is_file()


def test_collect_requires_complete_untampered_results(tmp_path):
    plan = _plan(tmp_path)
    result_dir = tmp_path / "work-results"

    with pytest.raises(WorkUnitContractError, match="missing"):
        collect_results(plan, result_dir)

    execute_unit(plan, "moves-01001", result_dir)
    (tmp_path / "result.txt").write_text("changed", encoding="utf-8")

    with pytest.raises(WorkUnitContractError, match="digest"):
        collect_results(plan, result_dir)


def test_local_runner_executes_independent_units_and_collects(tmp_path):
    units = tuple(
        WorkUnit(
            unit_id=f"nonroad-{index}",
            module="NONROAD",
            command=_write_command(f"result-{index}.txt", str(index)),
            working_directory=str(tmp_path),
            expected_outputs=(OutputSpec(f"result-{index}.txt"),),
        )
        for index in range(3)
    )
    plan = WorkPlan.create(scenario="local", units=units)
    result_dir = tmp_path / "work-results"

    results = run_local(plan, result_dir, max_workers=2)
    collected = collect_results(plan, result_dir)

    assert [result.unit_id for result in results] == [
        "nonroad-0",
        "nonroad-1",
        "nonroad-2",
    ]
    assert collected.completed == 3
    assert collected.failed == 0
    assert collected.plan_id == plan.plan_id


def test_local_runner_serializes_units_with_a_shared_resource(tmp_path):
    script = tmp_path / "exclusive.py"
    script.write_text(
        "from pathlib import Path\n"
        "import sys\n"
        "import time\n"
        "lock = Path('database.lock')\n"
        "if lock.exists():\n"
        "    raise SystemExit(9)\n"
        "lock.touch()\n"
        "time.sleep(0.05)\n"
        "Path(sys.argv[1]).write_text('complete', encoding='utf-8')\n"
        "lock.unlink()\n",
        encoding="utf-8",
    )
    units = tuple(
        WorkUnit(
            unit_id=f"moves-{index}",
            module="MOVES",
            command=(sys.executable, str(script), f"result-{index}.txt"),
            working_directory=str(tmp_path),
            expected_outputs=(OutputSpec(f"result-{index}.txt"),),
            resources=("database:shared",),
        )
        for index in range(2)
    )
    plan = WorkPlan.create(scenario="exclusive", units=units)

    results = run_local(plan, tmp_path / "work-results", max_workers=2)

    assert [result.status for result in results] == ["complete", "complete"]


def test_output_paths_cannot_escape_the_working_directory():
    with pytest.raises(WorkUnitContractError, match="expected output"):
        OutputSpec("../outside.txt")
    with pytest.raises(WorkUnitContractError, match="expected output"):
        OutputSpec(str(Path("/") / "outside.txt"))
    with pytest.raises(WorkUnitContractError, match="expected output"):
        OutputSpec(r"..\outside.txt")


def test_fpeam_work_unit_builds_an_isolated_standard_cli_invocation(tmp_path):
    unit = fpeam_work_unit(
        unit_id="moves-01001",
        scenario_name="county-01001",
        working_directory=tmp_path,
        output_directory="results/01001",
        run_config="configs/run-01001.ini",
        moves_config="configs/moves-01001.ini",
        resources=("database:moves-01001",),
    )

    assert unit.module == "FPEAM"
    assert unit.command[:3] == (sys.executable, "-m", "FPEAM.scripts.fpeam")
    assert unit.command[-1] == "configs/run-01001.ini"
    assert unit.command[unit.command.index("--moves_config") + 1] == "configs/moves-01001.ini"
    assert unit.command[unit.command.index("--output-dir") + 1] == "results/01001"
    assert unit.expected_outputs == (
        OutputSpec("results/01001/county-01001_raw.csv"),
        OutputSpec("results/01001/county-01001_total_emissions_by_module.csv"),
        OutputSpec("results/01001/county-01001_total_emissions_by_production_region.csv"),
        OutputSpec(
            "results/01001/county-01001_normalized_total_emissions_by_production_region.csv"
        ),
    )
    assert unit.resources == ("database:moves-01001",)


def test_worker_cli_validates_executes_and_collects_a_plan(tmp_path, capsys):
    plan = _plan(tmp_path)
    manifest = tmp_path / "work-plan.json"
    result_dir = tmp_path / "work-results"
    summary = tmp_path / "collection.json"
    plan.write(manifest)

    assert main(["validate", str(manifest)]) == 0
    assert capsys.readouterr().out.strip() == plan.plan_id
    assert main(["execute", str(manifest), "moves-01001", "--results", str(result_dir)]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                "collect",
                str(manifest),
                "--results",
                str(result_dir),
                "--summary",
                str(summary),
            ]
        )
        == 0
    )
    assert json.loads(summary.read_text(encoding="utf-8"))["completed"] == 1


def test_worker_cli_maps_array_index_to_canonical_unit_order(tmp_path, capsys):
    units = (
        WorkUnit(
            unit_id="unit-b",
            module="NONROAD",
            command=_write_command("b.txt", "b"),
            working_directory=str(tmp_path),
            expected_outputs=(OutputSpec("b.txt"),),
        ),
        WorkUnit(
            unit_id="unit-a",
            module="MOVES",
            command=_write_command("a.txt", "a"),
            working_directory=str(tmp_path),
            expected_outputs=(OutputSpec("a.txt"),),
        ),
    )
    plan = WorkPlan.create(scenario="array", units=units)
    manifest = tmp_path / "work-plan.json"
    result_dir = tmp_path / "work-results"
    plan.write(manifest)

    assert main(["list", str(manifest)]) == 0
    assert capsys.readouterr().out.splitlines() == ["0\tunit-a\tMOVES", "1\tunit-b\tNONROAD"]
    assert main(["execute-index", str(manifest), "1", "--results", str(result_dir)]) == 0
    capsys.readouterr()
    assert (tmp_path / "b.txt").read_text(encoding="utf-8") == "b"
    assert not (tmp_path / "a.txt").exists()


def test_worker_cli_rejects_an_out_of_range_array_index(tmp_path, capsys):
    manifest = tmp_path / "work-plan.json"
    _plan(tmp_path).write(manifest)

    assert main(["execute-index", str(manifest), "2", "--results", str(tmp_path / "results")]) == 2
    assert "outside work-plan range" in capsys.readouterr().err
