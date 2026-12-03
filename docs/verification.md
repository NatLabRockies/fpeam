# Verification strategy

FPEAM uses complementary verification methods because no single method covers
its Python implementation, external model integrations, scientific assumptions,
and distributed execution protocol.

## Deterministic tests

Unit and integration tests exercise concrete examples, error handling, packaged
resources, command-line behavior, and the portable reviewer workflow. The
repository coverage gate reports the supported core, MOVES adapter, and NONROAD
adapter separately so excluded legacy code cannot dilute a weak supported
surface or make a strong supported surface appear weak.

## Property-based and metamorphic tests

Hypothesis generates bounded, domain-valid examples for contracts that can be
stated independently of one fixture. These tests exercise the production Python
implementation; they are not mathematical proofs.

The current property suite checks:

- work-plan identity is independent of input ordering;
- canonical plans survive a JSON write/read round trip;
- meaningful work-unit changes alter the content digest;
- output paths cannot traverse above a unit working directory;
- dry-matter remaining fractions equal the product of the remaining fraction
  at each selected supply-chain stage;
- dry-matter aggregation is invariant to input row order and stage partitioning;
- valid loss fractions produce a remaining fraction in the closed interval
  `[0, 1]`; and
- a missing loss factor preserves mass by applying the documented zero-loss
  fallback.

The strategies intentionally generate values inside each public contract.
Separate deterministic tests cover invalid inputs and diagnostics. Generating
arbitrary malformed data, NaNs, or external-model configurations would mainly
exercise pandas, MOVES, NONROAD, or database failure behavior rather than a
scientific FPEAM invariant.

The property tests live in:

- `tests/unit_tests/test_work_unit_properties.py`
- `tests/unit_tests/test_scientific_properties.py`

Run them through the normal repository gate or directly:

```bash
pixi run env PYTHONPATH=src python -m pytest \
  tests/unit_tests/test_work_unit_properties.py \
  tests/unit_tests/test_scientific_properties.py
```

## Distributed protocol model

`formal/work_units/WorkUnitProtocol.tla` is a small TLA+ design model for a
future distributed claim, lease-expiry, and retry protocol. It checks bounded
instances of the following safety properties:

- every running unit has one logical owner;
- units with a shared exclusive resource cannot be running concurrently;
- only the current owner and fencing epoch can commit a completion;
- completed results belong to the current attempt;
- attempts and fencing epochs remain consistent; and
- collection occurs only after every unit has a current completed result.

The model is deliberately separate from the implemented local executor. The
current `run-local` resource locks protect threads in one Python process. The
current `execute` and `execute-index` commands do not provide a distributed
lock, lease service, or atomic cross-node claim. A scheduler adapter must not
infer those guarantees from the TLA+ model.

Before implementing distributed claims, the adapter design must refine the
model's actions and define how a stale process is fenced from committing output.
Exclusive external resources require isolated namespaces or confirmation that a
previous worker has stopped before reassignment; a logical lease alone cannot
make a shared MOVES database safe.

See `formal/work_units/README.md` for the checked model instance and command.

## Scientific and external validation

Property tests and model checking do not establish empirical accuracy. Scientific
qualification still requires provenance for equations and factors, comparison
with trusted outputs, sensitivity or uncertainty analysis where appropriate,
and review of the assumptions defining the modeled system. MOVES, NONROAD,
operating-system, and HPC claims additionally require dated live executions on
the named model versions and platforms. The bounded 2026-10-03 Kestrel record
meets that requirement for Slurm execution of the two documented isolated work
units; it does not validate the unimplemented distributed ownership protocol or
establish scientific accuracy, performance, or scaling.
