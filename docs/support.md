# FPEAM support and verification policy

This document defines the functionality FPEAM intends to support for its next
research-software release and records the evidence currently available for each
claim. It is deliberately narrower than the set of files retained in the
repository.

The matrix is current as of 2026-10-03. A platform or module is not considered
release-qualified merely because its code imports or an experimental workflow
has used it successfully.

## Classification

- **Submission core:** maintained functionality that must pass the documented
  reviewer workflow and release gate.
- **Optional external integration:** maintained only with the named external
  model and prerequisites; requires a dated live-integration record in addition
  to repository tests.
- **Bounded live qualification:** the documented release adapter completed a
  named external-model case, but the result applies only to the recorded model
  version, host classes, and input domain.
- **Legacy:** retained for reference or compatibility with historical studies;
  not part of the supported reviewer workflow.
- **Experimental:** shipped code whose behavior or installation contract is not
  yet strong enough for a release-support claim.

## Current support matrix

| Surface | Classification for the next release | Current evidence | Required before publication |
| --- | --- | --- | --- |
| Python API and `fpeam` CLI | Submission core | The current clean tracked-tree wheel was installed on macOS arm64 and Linux x86_64 on 2026-10-01; `fpeam --version` and the bundled database-free example passed and produced all expected nonempty tables on both systems. Linux/macOS artifact gates are configured | Confirm both platform jobs on the public release revision and freeze the supported Python matrix |
| EmissionFactors, including dynamic providers | Submission core | Unit and integration tests; current national ammonia application | Public ammonia reproduction package, installed-artifact test, and documented input/output contracts |
| FugitiveDust | Submission core | Unit tests on the current macOS/Linux test paths | Portable example and stronger schema/numerical regression coverage |
| Router | Submission core | Deterministic unit tests; disconnected routes now fail with coordinates, snapped nodes, and corrective guidance | Verify the portable reviewer example; document the road-only graph limitation for island origins |
| Result collection and summarization | Submission core | Integration tests and historical applications; issue #192 now retains missing-factor feedstocks at 0% loss with a warning | Add installed CLI and output-schema checks; regenerate publication outputs after the behavior change |
| MOVES adapter | Optional external integration; bounded live qualification on macOS arm64 and Linux x86_64 | Direct contract and numerical tests plus a dated end-to-end MOVES 5.0.1-derived case on both platforms; each run completed 782 work bundles and produced the expected nonempty FPEAM result | Repeat on the release revision; keep the exact MOVES revision, database, native-binary, and input-domain limits with every support claim |
| NONROAD adapter | Optional external integration; bounded native qualification on macOS arm64 and Linux x86_64 | Direct contract and numerical tests plus a dated end-to-end NR08a case built from the same EPA Fortran source on both platforms; all 240 result rows were positive and cross-platform differences were below `1e-6` relative | Repeat on the release revision; broaden compiler/equipment coverage before claiming general equivalence because EPA reports near-zero results from some Linux `gfortran` builds |
| Slurm execution of isolated Linux work units | Bounded live qualification on NLR Kestrel; general scheduler deployment remains experimental | On 2026-10-03, two pre-partitioned MOVES/NONROAD work units ran through a Slurm array; a controlled MOVES failure, rejected incomplete collection, retry, complete collection, output-integrity checks, and comparison with local-Linux baselines passed. The repository includes the thin qualification harness and machine-readable evidence | Repeat on the release revision. Do not infer scaling, automatic partitioning, scheduler submission, or distributed-lock guarantees from this bounded record |
| InMAP county export | Experimental | Code path exists and the county-boundary resource is present in the clean wheel, but the installed export has not been exercised | Test the installed export and define its output contract, or document the feature as unsupported |
| PyQt5 GUI | Legacy | Historical Windows GUI; no current CI or end-to-end verification | No publication blocker while clearly labeled legacy and excluded from current-functionality claims |

## Platform claim rules

The submission core targets Python 3.11 or newer. The exact current wheel and
database-free example have been exercised on Linux x86_64 and macOS arm64 in
locked Pixi environments. Public release-revision checks remain a submission
gate. EPA provides the external models' established Windows workflows. This
release's new adapter evidence is for macOS and Linux; a current-revision FPEAM
Windows rerun is not part of the dated record.

For MOVES and NONROAD, four layers must be reported separately:

1. FPEAM configuration and input generation;
2. invocation of the external executable and database;
3. FPEAM postprocessing and collection; and
4. scheduler or distributed-worker orchestration.

Success at one layer is not evidence that every layer or every FPEAM module is
portable. Each live record must name the FPEAM revision, Python environment,
operating system, external-model version, database version, configuration,
entry point, outputs checked, numerical tolerance, and run date.

The bundled road graph cannot connect every county-centroid pair. In the 2040
HHHE production data, the Dukes County, Massachusetts (25007), to Essex County,
Massachusetts (25009), pair is the sole disconnected unique route: the origin
snaps to the Martha's Vineyard road component, which has no road edge to the
mainland. Both county identifiers are valid. FPEAM now reports this condition
explicitly instead of exposing a graph-library exception. Analyses requiring
that movement must provide an appropriate multimodal route representation or
disable routing and document an explicit fixed-distance assumption.

## Reviewer workflow boundary

The SoftwareX reviewer workflow will not require MOVES, NONROAD, private
databases, or restricted project data. It will exercise the Python API/CLI and
submission-core modules with public data, including a bounded version of the
national ammonia application. The full public application configuration,
derived outputs, and a reduced reviewer dataset may be distributed with the
paper or a versioned data archive.

MOVES and NONROAD are documented as optional external integrations and receive
separate live verification in
[`live_external_model_validation.md`](live_external_model_validation.md).
The dated Kestrel record separately establishes correct Slurm execution and
collection for two isolated, pre-partitioned work units. It does not establish
performance scaling or a general distributed scheduler.

## Legacy GUI policy

The files under `src/FPEAM/gui/` remain available as a historical interface,
but the GUI is unmaintained, is not tested by CI, and is excluded from current
functionality and portability claims. New work and reviewer instructions use
the Python API or `fpeam` command-line entry point. Historical screenshots and
field descriptions do not establish current support.

## Getting help

Use the repository's GitHub issue tracker for reproducible defects and feature
requests. Include the FPEAM revision, operating system, Python version, command,
redacted configuration, and the smallest input that reproduces the behavior.
Never include database passwords, access tokens, private data, or restricted
model outputs in an issue.
