# SPDX-License-Identifier: LicenseRef-FPEAM
"""Scheduler-neutral work-unit manifests and local reference execution.

The contract deliberately describes external processes rather than a specific
scheduler.  A work plan is immutable and content-addressed; each unit executes
without a shell, records logs and output digests, and can be collected only
when the plan is complete and untampered.  Scheduler adapters can translate the
same manifest into job arrays while the local runner provides a reference
implementation and a small-machine default.

Manifests are trusted execution inputs.  Commands must not contain credentials;
workers inherit credentials and other sensitive configuration from their
execution environment.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import subprocess
import sys
import tempfile
from threading import Lock


SCHEMA_VERSION = 1
_RESULT_SUFFIX = ".result.json"
_UNIT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class WorkUnitContractError(ValueError):
    """Raised when a plan, result, or collection violates the contract."""


def _canonical_json(payload):
    return json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _digest_payload(payload):
    return hashlib.sha256(_canonical_json(payload)).hexdigest()


def _sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _json_copy(value, label):
    try:
        return json.loads(json.dumps(value, sort_keys=True))
    except (TypeError, ValueError) as exc:
        raise WorkUnitContractError(f"{label} must contain only JSON values") from exc


def _require_fields(payload, fields, label):
    if not isinstance(payload, dict):
        raise WorkUnitContractError(f"{label} must be a JSON object")
    expected = set(fields)
    present = set(payload)
    missing = sorted(expected - present)
    unexpected = sorted(present - expected)
    if missing:
        raise WorkUnitContractError(f"{label} is missing fields: {', '.join(missing)}")
    if unexpected:
        raise WorkUnitContractError(f"{label} has unexpected fields: {', '.join(unexpected)}")


def _write_json_atomic(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=2, sort_keys=True)
            stream.write("\n")
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def _read_json(path):
    try:
        with Path(path).open(encoding="utf-8") as stream:
            return json.load(stream)
    except (OSError, json.JSONDecodeError) as exc:
        raise WorkUnitContractError(f"cannot read JSON contract {path}: {exc}") from exc


def _utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class OutputSpec:
    """A required file produced relative to a unit's working directory."""

    path: str
    min_bytes: int = 1

    def __post_init__(self):
        if not isinstance(self.path, str) or not self.path:
            raise WorkUnitContractError("expected output path must be a nonempty string")
        posix = PurePosixPath(self.path)
        windows = PureWindowsPath(self.path)
        if (
            posix.is_absolute()
            or windows.is_absolute()
            or ".." in posix.parts
            or ".." in windows.parts
        ):
            raise WorkUnitContractError(
                f"expected output must stay within the working directory: {self.path}"
            )
        if (
            not isinstance(self.min_bytes, int)
            or isinstance(self.min_bytes, bool)
            or self.min_bytes < 0
        ):
            raise WorkUnitContractError("expected output min_bytes must be a nonnegative integer")

    def to_dict(self):
        return {"path": self.path, "min_bytes": self.min_bytes}

    @classmethod
    def from_dict(cls, payload):
        _require_fields(payload, {"path", "min_bytes"}, "expected output record")
        try:
            return cls(path=payload["path"], min_bytes=payload["min_bytes"])
        except (KeyError, TypeError) as exc:
            raise WorkUnitContractError("invalid expected output record") from exc


@dataclass(frozen=True)
class WorkUnit:
    """One independent external process in a scheduler-neutral plan."""

    unit_id: str
    module: str
    command: tuple[str, ...]
    working_directory: str
    expected_outputs: tuple[OutputSpec, ...]
    resources: tuple[str, ...] = ()
    metadata: dict = field(default_factory=dict)
    timeout_seconds: int | None = 14400

    def __post_init__(self):
        if isinstance(self.command, (str, bytes)):
            raise WorkUnitContractError("command must be a sequence of argument strings")
        if isinstance(self.expected_outputs, (str, bytes)):
            raise WorkUnitContractError("expected_outputs must contain OutputSpec values")
        if isinstance(self.resources, (str, bytes)):
            raise WorkUnitContractError("resources must be a sequence of strings")
        if not isinstance(self.metadata, dict):
            raise WorkUnitContractError("unit metadata must be a JSON object")
        try:
            command = tuple(self.command)
            expected_outputs = tuple(self.expected_outputs)
            resources = tuple(self.resources)
        except TypeError as exc:
            raise WorkUnitContractError(
                "command, expected_outputs, and resources must be sequences"
            ) from exc
        if not all(isinstance(resource, str) and resource for resource in resources):
            raise WorkUnitContractError("resources must be nonempty strings")
        object.__setattr__(self, "command", command)
        object.__setattr__(self, "expected_outputs", expected_outputs)
        object.__setattr__(self, "resources", tuple(sorted(set(resources))))
        object.__setattr__(self, "metadata", _json_copy(self.metadata, "unit metadata"))

        if not isinstance(self.unit_id, str) or not _UNIT_ID.fullmatch(self.unit_id):
            raise WorkUnitContractError(
                "unit_id must contain only letters, numbers, periods, underscores, or hyphens"
            )
        if not isinstance(self.module, str) or not self.module.strip():
            raise WorkUnitContractError("module must be a nonempty string")
        if not self.command or not all(isinstance(value, str) for value in self.command):
            raise WorkUnitContractError("command must be a nonempty sequence of strings")
        if not self.command[0]:
            raise WorkUnitContractError("command executable must be nonempty")
        if not isinstance(self.working_directory, str) or not self.working_directory:
            raise WorkUnitContractError("working_directory must be a nonempty string")
        if not all(isinstance(output, OutputSpec) for output in self.expected_outputs):
            raise WorkUnitContractError("expected_outputs must contain OutputSpec values")
        output_paths = [output.path for output in self.expected_outputs]
        if len(output_paths) != len(set(output_paths)):
            raise WorkUnitContractError("expected output paths must be unique within a unit")
        if self.timeout_seconds is not None and (
            not isinstance(self.timeout_seconds, int)
            or isinstance(self.timeout_seconds, bool)
            or self.timeout_seconds <= 0
        ):
            raise WorkUnitContractError("timeout_seconds must be a positive integer or null")

    def to_dict(self):
        return {
            "unit_id": self.unit_id,
            "module": self.module,
            "command": list(self.command),
            "working_directory": self.working_directory,
            "expected_outputs": [output.to_dict() for output in self.expected_outputs],
            "resources": list(self.resources),
            "metadata": self.metadata,
            "timeout_seconds": self.timeout_seconds,
        }

    @property
    def digest(self):
        return _digest_payload(self.to_dict())

    @classmethod
    def from_dict(cls, payload):
        _require_fields(
            payload,
            {
                "unit_id",
                "module",
                "command",
                "working_directory",
                "expected_outputs",
                "resources",
                "metadata",
                "timeout_seconds",
            },
            "work unit record",
        )
        try:
            return cls(
                unit_id=payload["unit_id"],
                module=payload["module"],
                command=tuple(payload["command"]),
                working_directory=payload["working_directory"],
                expected_outputs=tuple(
                    OutputSpec.from_dict(output) for output in payload["expected_outputs"]
                ),
                resources=tuple(payload["resources"]),
                metadata=payload["metadata"],
                timeout_seconds=payload["timeout_seconds"],
            )
        except (KeyError, TypeError) as exc:
            raise WorkUnitContractError("invalid work unit record") from exc


@dataclass(frozen=True)
class WorkPlan:
    """An immutable, content-addressed collection of work units."""

    schema_version: int
    plan_id: str
    scenario: str
    units: tuple[WorkUnit, ...]
    metadata: dict = field(default_factory=dict)

    @classmethod
    def create(cls, scenario, units, metadata=None):
        if not isinstance(scenario, str) or not scenario.strip():
            raise WorkUnitContractError("scenario must be a nonempty string")
        if isinstance(units, (str, bytes)):
            raise WorkUnitContractError("work plan units must be a sequence of WorkUnit values")
        try:
            units = tuple(units)
        except TypeError as exc:
            raise WorkUnitContractError(
                "work plan units must be a sequence of WorkUnit values"
            ) from exc
        if not units:
            raise WorkUnitContractError("work plan must contain at least one unit")
        if not all(isinstance(unit, WorkUnit) for unit in units):
            raise WorkUnitContractError("work plan units must be WorkUnit values")
        units = tuple(sorted(units, key=lambda unit: unit.unit_id))
        unit_ids = [unit.unit_id for unit in units]
        duplicates = sorted({unit_id for unit_id in unit_ids if unit_ids.count(unit_id) > 1})
        if duplicates:
            raise WorkUnitContractError(f"duplicate unit_id values: {', '.join(duplicates)}")
        metadata = {} if metadata is None else metadata
        if not isinstance(metadata, dict):
            raise WorkUnitContractError("plan metadata must be a JSON object")
        metadata = _json_copy(metadata, "plan metadata")
        content = {
            "schema_version": SCHEMA_VERSION,
            "scenario": scenario,
            "metadata": metadata,
            "units": [unit.to_dict() for unit in units],
        }
        return cls(
            schema_version=SCHEMA_VERSION,
            plan_id=_digest_payload(content),
            scenario=scenario,
            units=units,
            metadata=metadata,
        )

    def to_dict(self):
        return {
            "schema_version": self.schema_version,
            "plan_id": self.plan_id,
            "scenario": self.scenario,
            "metadata": self.metadata,
            "units": [unit.to_dict() for unit in self.units],
        }

    def write(self, path):
        self.validate()
        _write_json_atomic(path, self.to_dict())

    def validate(self):
        if self.schema_version != SCHEMA_VERSION:
            raise WorkUnitContractError(
                f"unsupported work-plan schema_version: {self.schema_version}"
            )
        canonical = self.create(self.scenario, self.units, self.metadata)
        if self.plan_id != canonical.plan_id:
            raise WorkUnitContractError(
                "work plan plan_id does not match its canonical content; the manifest changed"
            )
        if self.units != canonical.units:
            raise WorkUnitContractError("work plan units are not in canonical unit_id order")
        return self

    @classmethod
    def read(cls, path):
        payload = _read_json(path)
        _require_fields(
            payload,
            {"schema_version", "plan_id", "scenario", "metadata", "units"},
            "work plan",
        )
        if payload.get("schema_version") != SCHEMA_VERSION:
            raise WorkUnitContractError(
                f"unsupported work-plan schema_version: {payload.get('schema_version')}"
            )
        try:
            plan = cls.create(
                scenario=payload["scenario"],
                units=tuple(WorkUnit.from_dict(unit) for unit in payload["units"]),
                metadata=payload["metadata"],
            )
            recorded_plan_id = payload["plan_id"]
        except (KeyError, TypeError) as exc:
            raise WorkUnitContractError("invalid work plan") from exc
        if recorded_plan_id != plan.plan_id:
            raise WorkUnitContractError(
                "work plan plan_id does not match its canonical content; the manifest changed"
            )
        return plan

    def unit(self, unit_id):
        for unit in self.units:
            if unit.unit_id == unit_id:
                return unit
        raise WorkUnitContractError(f"unknown unit_id: {unit_id}")


@dataclass(frozen=True)
class OutputRecord:
    path: str
    size: int
    sha256: str

    def to_dict(self):
        return {"path": self.path, "size": self.size, "sha256": self.sha256}

    @classmethod
    def from_dict(cls, payload):
        _require_fields(payload, {"path", "size", "sha256"}, "output result record")
        try:
            return cls(path=payload["path"], size=payload["size"], sha256=payload["sha256"])
        except (KeyError, TypeError) as exc:
            raise WorkUnitContractError("invalid output result record") from exc


@dataclass(frozen=True)
class WorkResult:
    schema_version: int
    plan_id: str
    unit_id: str
    unit_digest: str
    attempt: int
    status: str
    return_code: int | None
    started_at: str
    finished_at: str
    stdout_log: str
    stderr_log: str
    outputs: tuple[OutputRecord, ...]
    error: str | None = None

    def to_dict(self):
        return {
            "schema_version": self.schema_version,
            "plan_id": self.plan_id,
            "unit_id": self.unit_id,
            "unit_digest": self.unit_digest,
            "attempt": self.attempt,
            "status": self.status,
            "return_code": self.return_code,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "stdout_log": self.stdout_log,
            "stderr_log": self.stderr_log,
            "outputs": [output.to_dict() for output in self.outputs],
            "error": self.error,
        }

    def write(self, path):
        _write_json_atomic(path, self.to_dict())

    @classmethod
    def read(cls, path):
        payload = _read_json(path)
        _require_fields(
            payload,
            {
                "schema_version",
                "plan_id",
                "unit_id",
                "unit_digest",
                "attempt",
                "status",
                "return_code",
                "started_at",
                "finished_at",
                "stdout_log",
                "stderr_log",
                "outputs",
                "error",
            },
            "work result",
        )
        if payload.get("schema_version") != SCHEMA_VERSION:
            raise WorkUnitContractError(
                f"unsupported work-result schema_version: {payload.get('schema_version')}"
            )
        try:
            result = cls(
                schema_version=payload["schema_version"],
                plan_id=payload["plan_id"],
                unit_id=payload["unit_id"],
                unit_digest=payload["unit_digest"],
                attempt=payload["attempt"],
                status=payload["status"],
                return_code=payload["return_code"],
                started_at=payload["started_at"],
                finished_at=payload["finished_at"],
                stdout_log=payload["stdout_log"],
                stderr_log=payload["stderr_log"],
                outputs=tuple(OutputRecord.from_dict(item) for item in payload["outputs"]),
                error=payload["error"],
            )
        except (KeyError, TypeError) as exc:
            raise WorkUnitContractError("invalid work result") from exc
        if result.status not in {"complete", "failed"}:
            raise WorkUnitContractError(f"invalid work result status: {result.status}")
        if not isinstance(result.attempt, int) or result.attempt < 1:
            raise WorkUnitContractError("work result attempt must be a positive integer")
        return result


@dataclass(frozen=True)
class CollectionSummary:
    plan_id: str
    completed: int
    failed: int
    unit_ids: tuple[str, ...]

    def to_dict(self):
        return {
            "schema_version": SCHEMA_VERSION,
            "plan_id": self.plan_id,
            "completed": self.completed,
            "failed": self.failed,
            "unit_ids": list(self.unit_ids),
        }

    def write(self, path):
        _write_json_atomic(path, self.to_dict())


def fpeam_work_unit(
    *,
    unit_id,
    scenario_name,
    working_directory,
    output_directory,
    run_config,
    fpeam_config=None,
    moves_config=None,
    nonroad_config=None,
    emissionfactors_config=None,
    fugitivedust_config=None,
    resources=(),
    metadata=None,
    timeout_seconds=14400,
):
    """Build a work unit around the supported FPEAM command-line interface.

    The caller is responsible for preparing a self-contained configuration and
    input subset for the unit.  Output directories must be relative to the
    working directory so collection cannot read files outside the staged run.
    Database credentials remain in the worker environment or ignored local
    configuration and are never copied into the manifest.
    """

    output_directory = str(output_directory)
    output_names = (
        f"{scenario_name}_raw.csv",
        f"{scenario_name}_total_emissions_by_module.csv",
        f"{scenario_name}_total_emissions_by_production_region.csv",
        f"{scenario_name}_normalized_total_emissions_by_production_region.csv",
    )
    expected_outputs = tuple(
        OutputSpec(str(PurePosixPath(output_directory) / output_name))
        for output_name in output_names
    )
    command = [sys.executable, "-m", "FPEAM.scripts.fpeam"]
    config_options = (
        ("--fpeam_config", fpeam_config),
        ("--moves_config", moves_config),
        ("--nonroad_config", nonroad_config),
        ("--emissionfactors_config", emissionfactors_config),
        ("--fugitivedust_config", fugitivedust_config),
    )
    for option, value in config_options:
        if value is not None:
            command.extend((option, str(value)))
    command.extend(("--output-dir", output_directory, str(run_config)))
    unit_metadata = {"scenario_name": scenario_name}
    unit_metadata.update(metadata or {})
    return WorkUnit(
        unit_id=unit_id,
        module="FPEAM",
        command=tuple(command),
        working_directory=str(working_directory),
        expected_outputs=expected_outputs,
        resources=tuple(resources),
        metadata=unit_metadata,
        timeout_seconds=timeout_seconds,
    )


def _result_path(result_directory, unit_id):
    return Path(result_directory) / f"{unit_id}{_RESULT_SUFFIX}"


def _record_outputs(unit, working_directory):
    records = []
    for expected in unit.expected_outputs:
        output_path = (working_directory / expected.path).resolve()
        if working_directory != output_path and working_directory not in output_path.parents:
            raise WorkUnitContractError(
                f"unit {unit.unit_id} expected output escapes its working directory: "
                f"{expected.path}"
            )
        if not output_path.is_file():
            raise WorkUnitContractError(
                f"unit {unit.unit_id} expected output is missing: {expected.path}"
            )
        size = output_path.stat().st_size
        if size < expected.min_bytes:
            raise WorkUnitContractError(
                f"unit {unit.unit_id} output {expected.path} has {size} bytes; "
                f"expected at least {expected.min_bytes}"
            )
        records.append(
            OutputRecord(path=expected.path, size=size, sha256=_sha256_file(output_path))
        )
    return tuple(records)


def _validate_result(plan, unit, result, verify_outputs=True):
    if result.plan_id != plan.plan_id:
        raise WorkUnitContractError(f"result for {unit.unit_id} has the wrong plan_id")
    if result.unit_id != unit.unit_id:
        raise WorkUnitContractError(f"result file does not match unit {unit.unit_id}")
    if result.unit_digest != unit.digest:
        raise WorkUnitContractError(f"result for {unit.unit_id} has the wrong unit digest")
    if verify_outputs and result.status == "complete":
        current = _record_outputs(unit, Path(unit.working_directory).expanduser().resolve())
        if current != result.outputs:
            raise WorkUnitContractError(
                f"output digest or size changed after unit {unit.unit_id} completed"
            )


def execute_unit(plan, unit_id, result_directory, force=False):
    """Execute one trusted work unit and atomically record its result."""

    if not isinstance(plan, WorkPlan):
        raise WorkUnitContractError("plan must be a WorkPlan")
    plan.validate()
    unit = plan.unit(unit_id)
    result_directory = Path(result_directory)
    result_path = _result_path(result_directory, unit.unit_id)
    attempt = 1
    if result_path.is_file():
        previous = WorkResult.read(result_path)
        _validate_result(
            plan,
            unit,
            previous,
            verify_outputs=previous.status == "complete",
        )
        if previous.status == "complete" and not force:
            return previous
        history_directory = result_directory / "history"
        history_directory.mkdir(parents=True, exist_ok=True)
        previous.write(
            history_directory / f"{unit.unit_id}.attempt-{previous.attempt:04d}{_RESULT_SUFFIX}"
        )
        attempt = previous.attempt + 1

    result_directory.mkdir(parents=True, exist_ok=True)
    log_directory = result_directory / "logs"
    log_directory.mkdir(parents=True, exist_ok=True)
    stdout_path = log_directory / f"{unit.unit_id}.attempt-{attempt:04d}.stdout.log"
    stderr_path = log_directory / f"{unit.unit_id}.attempt-{attempt:04d}.stderr.log"
    stdout_relative = str(stdout_path.relative_to(result_directory))
    stderr_relative = str(stderr_path.relative_to(result_directory))
    working_directory = Path(unit.working_directory).expanduser().resolve()
    started_at = _utc_now()
    return_code = None
    error = None
    outputs = ()

    try:
        if not working_directory.is_dir():
            raise WorkUnitContractError(
                f"unit {unit.unit_id} working directory does not exist: {working_directory}"
            )
        with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
            completed = subprocess.run(
                unit.command,
                cwd=working_directory,
                stdout=stdout,
                stderr=stderr,
                check=False,
                timeout=unit.timeout_seconds,
            )
        return_code = completed.returncode
        if return_code != 0:
            error = f"command returned nonzero exit status {return_code}"
        else:
            outputs = _record_outputs(unit, working_directory)
    except subprocess.TimeoutExpired:
        error = f"command exceeded timeout of {unit.timeout_seconds} seconds"
    except (OSError, WorkUnitContractError) as exc:
        error = str(exc)

    result = WorkResult(
        schema_version=SCHEMA_VERSION,
        plan_id=plan.plan_id,
        unit_id=unit.unit_id,
        unit_digest=unit.digest,
        attempt=attempt,
        status="complete" if error is None else "failed",
        return_code=return_code,
        started_at=started_at,
        finished_at=_utc_now(),
        stdout_log=stdout_relative,
        stderr_log=stderr_relative,
        outputs=outputs,
        error=error,
    )
    result.write(result_path)
    return result


def run_local(plan, result_directory, max_workers=1, force=False):
    """Run a plan locally while serializing units that share resources."""

    if not isinstance(plan, WorkPlan):
        raise WorkUnitContractError("plan must be a WorkPlan")
    plan.validate()
    if not isinstance(max_workers, int) or max_workers < 1:
        raise WorkUnitContractError("max_workers must be a positive integer")
    resource_locks = {resource: Lock() for unit in plan.units for resource in unit.resources}

    def _run(unit):
        locks = [resource_locks[resource] for resource in unit.resources]
        for lock in locks:
            lock.acquire()
        try:
            return execute_unit(plan, unit.unit_id, result_directory, force=force)
        finally:
            for lock in reversed(locks):
                lock.release()

    if max_workers == 1:
        return tuple(_run(unit) for unit in plan.units)
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {unit.unit_id: executor.submit(_run, unit) for unit in plan.units}
        return tuple(futures[unit.unit_id].result() for unit in plan.units)


def collect_results(plan, result_directory):
    """Validate completeness, identity, status, and output digests for a plan."""

    if not isinstance(plan, WorkPlan):
        raise WorkUnitContractError("plan must be a WorkPlan")
    plan.validate()
    result_directory = Path(result_directory)
    expected_ids = {unit.unit_id for unit in plan.units}
    present_paths = list(result_directory.glob(f"*{_RESULT_SUFFIX}"))
    present_ids = {
        path.name[: -len(_RESULT_SUFFIX)]
        for path in present_paths
        if path.name.endswith(_RESULT_SUFFIX)
    }
    missing = sorted(expected_ids - present_ids)
    unexpected = sorted(present_ids - expected_ids)
    if missing:
        raise WorkUnitContractError(f"work plan is missing results for: {', '.join(missing)}")
    if unexpected:
        raise WorkUnitContractError(
            f"result directory contains units outside this plan: {', '.join(unexpected)}"
        )

    results = []
    for unit in plan.units:
        result = WorkResult.read(_result_path(result_directory, unit.unit_id))
        _validate_result(plan, unit, result, verify_outputs=result.status == "complete")
        results.append(result)
    failed = [result.unit_id for result in results if result.status != "complete"]
    if failed:
        raise WorkUnitContractError(f"work units failed: {', '.join(failed)}")
    return CollectionSummary(
        plan_id=plan.plan_id,
        completed=len(results),
        failed=0,
        unit_ids=tuple(result.unit_id for result in results),
    )


def _parser():
    parser = argparse.ArgumentParser(description="Execute and validate FPEAM work-unit plans")
    subparsers = parser.add_subparsers(dest="operation", required=True)

    validate = subparsers.add_parser("validate", help="validate a work-plan manifest")
    validate.add_argument("plan")

    list_units = subparsers.add_parser(
        "list", help="list canonical array indexes, unit IDs, and modules"
    )
    list_units.add_argument("plan")

    execute = subparsers.add_parser("execute", help="execute one work unit")
    execute.add_argument("plan")
    execute.add_argument("unit_id")
    execute.add_argument("--results", required=True)
    execute.add_argument("--force", action="store_true")

    execute_index = subparsers.add_parser(
        "execute-index", help="execute one unit by its canonical array index"
    )
    execute_index.add_argument("plan")
    execute_index.add_argument("index", type=int)
    execute_index.add_argument("--results", required=True)
    execute_index.add_argument("--force", action="store_true")

    local = subparsers.add_parser("run-local", help="execute all units on this host")
    local.add_argument("plan")
    local.add_argument("--results", required=True)
    local.add_argument("--workers", type=int, default=1)
    local.add_argument("--force", action="store_true")

    collect = subparsers.add_parser("collect", help="validate and summarize completed units")
    collect.add_argument("plan")
    collect.add_argument("--results", required=True)
    collect.add_argument("--summary")
    return parser


def main(argv=None):
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        plan = WorkPlan.read(args.plan)
        if args.operation == "validate":
            print(plan.plan_id)
            return 0
        if args.operation == "list":
            for index, unit in enumerate(plan.units):
                print(f"{index}\t{unit.unit_id}\t{unit.module}")
            return 0
        if args.operation == "execute-index":
            if args.index < 0 or args.index >= len(plan.units):
                raise WorkUnitContractError(
                    f"array index {args.index} is outside work-plan range 0..{len(plan.units) - 1}"
                )
            unit_id = plan.units[args.index].unit_id
            result = execute_unit(
                plan,
                unit_id,
                args.results,
                force=args.force,
            )
            print(json.dumps(result.to_dict(), sort_keys=True))
            return 0 if result.status == "complete" else 1
        if args.operation == "execute":
            result = execute_unit(
                plan,
                args.unit_id,
                args.results,
                force=args.force,
            )
            print(json.dumps(result.to_dict(), sort_keys=True))
            return 0 if result.status == "complete" else 1
        if args.operation == "run-local":
            results = run_local(
                plan,
                args.results,
                max_workers=args.workers,
                force=args.force,
            )
            print(json.dumps([result.to_dict() for result in results], sort_keys=True))
            return 0 if all(result.status == "complete" for result in results) else 1
        summary = collect_results(plan, args.results)
        if args.summary:
            summary.write(args.summary)
        print(json.dumps(summary.to_dict(), sort_keys=True))
        return 0
    except WorkUnitContractError as exc:
        print(f"work-unit error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "CollectionSummary",
    "OutputRecord",
    "OutputSpec",
    "WorkPlan",
    "WorkResult",
    "WorkUnit",
    "WorkUnitContractError",
    "collect_results",
    "execute_unit",
    "fpeam_work_unit",
    "main",
    "run_local",
]
