# Work-unit execution

FPEAM provides a scheduler-neutral contract for running independent model
scenarios on a laptop, server, batch service, or high-performance computing
(HPC) scheduler. The contract is tested locally and has a bounded dated Slurm
qualification on NLR's Kestrel system. AWS Batch, automatic model
partitioning, general scheduler deployment, distributed locking, performance,
and scaling remain unqualified.

The contract deliberately keeps scheduler behavior outside the scientific
model. A plan contains ordinary argument-vector commands, their working
directories, required output files, exclusive-resource labels, timeouts, and
non-sensitive metadata. It never invokes a shell. Plans and units are
content-addressed with SHA-256 digests. Each execution writes separate standard
output and error logs plus an atomic result record. Collection fails if a unit
is missing, failed, belongs to another plan, or has an output whose size or
digest changed after execution.

The versioned machine-readable definitions are packaged as:

- `FPEAM/schemas/work-plan-v1.schema.json`
- `FPEAM/schemas/work-result-v1.schema.json`

## What constitutes a work unit

The initial public helper creates a work unit around the supported `fpeam`
command. A planner supplies a self-contained configuration and input subset for
each unit. Every unit must have its own output directory. Concurrent MOVES
units must also use isolated writable database namespaces and any other mutable
MOVES runtime state. Read-only source data may be shared.

This coarse-grained boundary works for all FPEAM modules and preserves the
ordinary local command. It does not yet automatically split production data by
county or rewrite MOVES/NONROAD configurations. Automatic model-aware
partitioning should be added only after its isolation rules are verified on the
target system.

```python
from FPEAM.work_units import WorkPlan, fpeam_work_unit

units = []
for fips in ("01001", "01003"):
    units.append(
        fpeam_work_unit(
            unit_id=f"moves-{fips}",
            scenario_name=f"county-{fips}",
            working_directory="/shared/fpeam/staged-run",
            output_directory=f"results/{fips}",
            run_config=f"configs/run-{fips}.ini",
            moves_config=f"configs/moves-{fips}.ini",
            resources=(f"database:moves-{fips}",),
            metadata={"fips": fips},
        )
    )

plan = WorkPlan.create(
    scenario="moves-county-run",
    units=units,
    metadata={"fpeam_version": "2.6.0"},
)
plan.write("/shared/fpeam/staged-run/work-plan.json")
```

Do not put passwords, tokens, private input values, or other credentials in a
plan. Commands are visible scheduler inputs. Supply credentials through the
worker environment or ignored local configuration, and review logs before
publishing them.

## Local reference runner

The local runner is the default way to test a plan before submitting it to a
scheduler:

```bash
fpeam-work validate work-plan.json
fpeam-work list work-plan.json
fpeam-work run-local work-plan.json --results work-results --workers 4
fpeam-work collect work-plan.json \
  --results work-results \
  --summary collection.json
```

`run-local` honors matching `resources` labels as exclusive locks, retries a
previously failed unit on the next invocation, and reuses a completed unit only
when its plan identity and output digests still match. The `--force` option
reruns a completed unit. Retry attempts receive separate log files, and the
prior result record is retained under `work-results/history/`.

## Scheduler adapters

Schedulers need only map an array index to the canonical unit order. For a
Slurm array whose range is `0` through one less than the number of plan units,
the task body is:

```bash
fpeam-work execute-index work-plan.json "$SLURM_ARRAY_TASK_ID" \
  --results work-results
```

The equivalent AWS Batch array uses `AWS_BATCH_JOB_ARRAY_INDEX`. These are
execution examples, not general deployment recipes. The Kestrel qualification
harness under `validation/kestrel/` is the one dated Slurm implementation in
this repository. An adapter must stage the
same plan and software environment on every worker, preserve exit codes and
logs, and avoid concurrent units with a shared exclusive resource. The current
CLI does not submit jobs, configure accounts or queues, transfer files, or
implement a distributed lock service.

### Distributed ownership design model

The bounded TLA+ model under `formal/work_units/` specifies a proposed claim,
lease-expiry, retry, fencing, exclusive-resource, and collection protocol for a
future multi-node adapter. It is a design artifact, not evidence that the
current Python executor provides distributed locking. See
[`verification.md`](verification.md) for the checked invariants and guarantee
boundaries.

After all tasks finish, run `fpeam-work collect` on the shared result directory.
Collection is the completion gate; successful scheduler launches alone do not
establish a complete FPEAM run.

## Kestrel qualification record

The site-specific Slurm scripts take the shared qualification directory
from `FPEAM_QUALIFICATION_ROOT`. Create its `logs` directory before
submission. Set `FPEAM_SLURM_ACCOUNT` to the site's allocation and submit
with `sbatch --account="$FPEAM_SLURM_ACCOUNT" --chdir="$FPEAM_QUALIFICATION_ROOT"`.
The setup script uses `pixi` from the batch environment or the executable
specified by `FPEAM_PIXI`.

The 2026-10-03 qualification records:

1. the immutable FPEAM revision and work-plan digest;
2. Kestrel operating environment, scheduler settings, model versions, native
   executable hashes, and database topology;
3. the unit count and exact partitioning rule;
4. isolation of writable directories and database namespaces;
5. a controlled failure, recorded failed result, retry, and successful
   collection;
6. completeness, schema, key, and numerical comparisons with the corresponding
   local Linux run; and
7. non-sensitive result manifests, output checksums, and known limits.

All seven checks passed for immutable FPEAM revision
`91409235ae96069e0401dcb2a9e2e4321dc1b0aa` and two pre-partitioned work
units: a bounded MOVES 5.0.1-derived case and a bounded NONROAD NR08a case.
The first MOVES attempt failed under controlled database unavailability; the
collector rejected the incomplete plan; MOVES then succeeded on retry; and the
final collector accepted both digest-checked results. Compared with the
corresponding local-Linux outputs at relative tolerance `1e-6`, MOVES had a
maximum relative difference of `4.913e-16` across 96 rows and NONROAD matched
exactly across 240 rows. The machine-readable job, executable, result, and
comparison record is under
[`validation/kestrel/evidence/2026-10-03/`](../validation/kestrel/evidence/2026-10-03/).

Detailed scaling and MOVES-version comparisons remain reserved for the related
modeling study and conference presentation. The SoftwareX evidence should be
limited to correct Slurm execution, retry, collection, and numerical agreement
for these recorded work units.
