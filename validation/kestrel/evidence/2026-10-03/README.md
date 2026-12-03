# Kestrel qualification evidence

This directory records the bounded FPEAM work-unit qualification completed on
the National Laboratory of the Rockies' Kestrel system on 2026-10-03. The
machine-readable record is
[`qualification.json`](qualification.json).

The qualification used immutable FPEAM revision
`91409235ae96069e0401dcb2a9e2e4321dc1b0aa` and archive SHA-256
`0c29ce43cc3baf0c06ab1f413f01d2c1cc5c9187c4092bba9aa21e7b4d329854`.
It submitted two isolated Slurm work units: one bounded MOVES 5.0.1-derived
case and one bounded NONROAD NR08a case. The sequence intentionally failed the
first MOVES attempt, confirmed that incomplete collection was rejected, retried
MOVES, and collected both completed results. MOVES and NONROAD outputs were
then compared with the corresponding qualified local-Linux outputs at relative
tolerance `1e-6`.

The public record omits the project allocation name. It includes scheduler job states, runtime and executable identities,
result hashes, collection status, and numerical comparison statistics. Raw
external-model outputs, databases, containers, and executables are not
redistributed. Their hashes provide identity checks without incorporating
third-party software or large generated results into the FPEAM release.

This is evidence for correct Slurm execution, retry, integrity-checked
collection, and numerical agreement for the two recorded work units. It is not
a performance or scaling result, a general scheduler adapter, automatic model
partitioning, or validation of MOVES or NONROAD scientific accuracy.
