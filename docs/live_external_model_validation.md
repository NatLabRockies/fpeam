# Live external-model validation

This record documents bounded, end-to-end FPEAM runs with the separately
distributed MOVES and NONROAD models. It supports only the combinations and
input cases below. It does not make the external models part of the FPEAM
distribution. A later section records bounded Slurm execution on Kestrel; that
evidence does not establish general HPC deployment, performance, or scaling.

Local-host validation date: 2026-10-01. Kestrel qualification date:
2026-10-03.

## Software under test

The live-run wheel was built from the `softwarex-submission` worktree based on
FPEAM commit `57a99db16b052de01a53d446915d42371023a9a2`, including the
portable-adapter changes described in this record. A subsequent packaging
audit found that the then-current broad package-data glob could admit an
ignored local configuration file. That wheel was removed rather than retained
as a distributable artifact. The defect did not change the adapter source or
live-run results, but it makes that wheel unsuitable as a release artifact.

The package-data declaration now uses an explicit public-file allowlist. A
replacement wheel built from a clean projection of the tracked worktree has
SHA-256 digest
`d3b807b7ef129e03992c5e30d5a114587860da872cb79061aeb401af469766f1`
and excludes the local configuration. It has passed the package metadata and
unit-test gates, but it was not the artifact used for the live runs. The final
release revision must therefore repeat the live cases or be shown to contain
the same adapter source before these results are carried into release metadata.

MOVES used a source tree derived from the EPA `MOVES5.0.1` tag at commit
`6305ff09be1507bbc7a96d688abd0b13fddc54ce`. That tree has one additional
change that visits Go map values in a deterministic order when accumulating
floating-point base-rate terms. The change affects summation order, not model
equations, and is disclosed because the tested tree is not byte-identical to
the EPA tag. The default input database was `movesdb20241112`.

NONROAD used the `NR08a` Fortran source and data tree distributed with the EPA
MOVES repository. The sorted source-tree digest was
`b1e85df0020dd1ac4e60f39d7e9b6e95faf137ba4ee9a6fe495c5d1e0585968a`
on both hosts. Each host compiled that same source natively.

## Qualification cases

### MOVES

The MOVES case used FPEAM's packaged 2017 BC1060 sample production table,
packaged loss factors and truck capacities, a fixed 20-mile short-haul
distance, source type 61, HPMS vehicle type 60, and one representative county
for Virginia (`moves_by_state = True`). It requested January, weekday day type
5, hour 8, and FPEAM's current pollutant/process set. FPEAM generated and
retrieved 782 MOVES work bundles, read the resulting `rateperdistance` and
`ratepervehicle` tables, applied its transportation calculation and unit
conversion, and wrote the common module-result schema.

Linux used one embedded worker and three additional local workers. macOS began
with that arrangement and added three local workers while processing the same
queue. This is local concurrency only; it is not a distributed scheduler or
HPC test.

### NONROAD

The NONROAD case used the packaged 2017 BC1060 sample production and equipment
tables with the current FPEAM irrigation and equipment mappings. FPEAM created
the allocation, population, and option files, invoked the native executable
once for each of 15 option files, parsed the model output, converted units, and
wrote the common module-result schema.

## Environments and executable identities

| Model | Host environment | Runtime dependencies | Native executable SHA-256 |
| --- | --- | --- | --- |
| MOVES | macOS 15.7.3 (24G419), arm64; Python 3.14.6 | OpenJDK 17.0.19; MariaDB 10.11.18 | generator `17e06ecb02a8a0c2b70c93db2fa3d78866d678d12df15575d775fbdbb8c54b6a`; calculator `04c75e428106bec6bcdf2784250525dcf8b3d2f3a9b42152b5d206e16e90c9df` |
| MOVES | SUSE Linux Enterprise Server 15 SP7, x86_64; Python 3.14.7 | OpenJDK 17; MariaDB 10.11.13 | generator `a4703042c5aa120aa0613719da3b3c0638d97bab4f08dfdecce7560347ceba7c`; calculator `38ccd34430c50267c4a34c8196f8ec50d9ddb68a68c0ac2fb0f90b17784f78ba` |
| NONROAD | macOS 15.7.3 (24G419), arm64; Python 3.14.6 | GNU Fortran 15.3.0; MariaDB 10.11.18 | `2f1d2be3bdabf9a5d52e7fb428514dab736ca40028c70cd9ad7f0035c5067413` |
| NONROAD | SUSE Linux Enterprise Server 15 SP7, x86_64; Python 3.14.7 | GNU Fortran 16.2.0; MariaDB 10.11.13 | `b61953a35fb5aa3bcba4c5b77d45efa0054f87f6ef41d98980c264367aeda908` |

## Results

The acceptance checks required a completed FPEAM module status, identical
output keys across platforms, nonempty and positive pollutant results, the
expected regions and pollutant set, and per-row agreement within a relative
tolerance of `1e-6`.

The totals below sum the `pollutant_amount` column only as regression checksums.
They combine different pollutants and are not scientific impact metrics.

| Check | macOS arm64 | Linux x86_64 | Cross-platform result |
| --- | --- | --- | --- |
| MOVES FPEAM rows | 96, all positive | 96, all positive | Identical 96 keys and amounts |
| MOVES database rows | 2,543 distance-rate; 43 per-vehicle-rate | Same | Exact row-count match |
| MOVES total | 333,556.74901147286 lb | 333,556.74901147286 lb | Exact match |
| MOVES output SHA-256 | `bc0957949b5b36a0587c19af4669221086ad8e8bcea796754c1975e793eb33f3` | Same | Byte-identical CSV files |
| NONROAD FPEAM rows | 240, all positive | 240, all positive | Identical 240 keys |
| NONROAD regions | 51101 and 51107 | 51101 and 51107 | Exact match |
| NONROAD pollutants | CO, CO2, NH3, NOx, PM10, PM2.5, SO2, VOC | Same | Exact match |
| NONROAD total | 6,946,542.652393104 lb | 6,946,543.026141548 lb | Difference 0.3737484435 lb |
| NONROAD output SHA-256 | `1e8243d1fe5f07f5a2033e2f0e0f7ab1b5ae5f48b3021da952acc6a33d9076c9` | `5b21858f9355567ae8fd942c00bfbe0ce36f705682470616a32b32c8e7ca248f` | Maximum row difference 0.1200 lb; maximum relative difference `5.19e-7` |

Both NONROAD outputs contain the expected regions and CO, CO2, NH3, NOx,
PM10, PM2.5, SO2, and VOC records. Their sum of absolute row differences is
0.4164152482 lb. The compiled architectures therefore agree for this case
within the stated tolerance; the small numerical differences mean the outputs
are not bit-for-bit identical.

Both MOVES outputs contain the same production and transportation regions
(51101 and 51107) and the same CO, CO2-equivalent, NH3, NOx, PM10, PM2.5, SO2,
and VOC records. Their keys, amounts, totals, and serialized CSV bytes are
identical across the two hosts.

## Bounded Slurm qualification on Kestrel

Immutable FPEAM revision
`91409235ae96069e0401dcb2a9e2e4321dc1b0aa` was archived with SHA-256
`0c29ce43cc3baf0c06ab1f413f01d2c1cc5c9187c4092bba9aa21e7b4d329854`
and staged on NLR's Kestrel system. Its content-addressed plan contained two
pre-partitioned, isolated work units: the bounded MOVES case and the bounded
NONROAD case described above. The Slurm array ran on allocated compute nodes,
not the login node.

The sequence intentionally made the MOVES database unavailable for its first
attempt. The failed result was retained, NONROAD completed, and the collector
rejected the incomplete plan. A dependent job retried MOVES with the isolated
database available, and the final collector accepted both complete results and
their output digests. This exercised scheduling, controlled failure, attempt
history, retry, completeness, and collection rather than merely launching
successful jobs.

The Kestrel outputs were compared with the qualified local-Linux raw outputs at
a relative tolerance of `1e-6`. MOVES had identical 96-row keys, positive
values, and a maximum relative difference of `4.913e-16`; NONROAD had
identical 240-row keys and exact numerical agreement. The work-plan identity,
job records, executable and container hashes, output hashes, collection
summary, comparison statistics, and limitations are preserved in the
[machine-readable evidence record](../validation/kestrel/evidence/2026-10-03/qualification.json).

## Interpretation and limits

- These are bounded regression qualifications, not validations of MOVES or
  NONROAD scientific accuracy and not evidence for every supported model input.
- EPA's NONROAD source README warns that some Linux `gfortran` builds have
  produced near-zero emissions for some equipment types. Every row in this
  case was positive and the two compiler/architecture results agreed within
  `1e-6` relative, but broader equipment-domain and compiler qualification is
  still required before making a general native-NONROAD equivalence claim.
- EPA distributes and supports Windows workflows for these models. A current-
  revision FPEAM Windows rerun was not part of this record, so Windows is an
  upstream platform expectation rather than a new FPEAM qualification result.
- The Kestrel record covers Slurm execution of two pre-partitioned, isolated
  work units. It does not provide automatic model partitioning, a general
  scheduler-submission interface, distributed locks for shared resources, or a
  performance/scaling result.
- The detailed MOVES version-comparison, numerical-equivalence, and scaling
  analyses remain reserved for the related modeling paper and conference work.
