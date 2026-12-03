# FPEAM Architecture

## Overview

FPEAM calculates spatially explicit emissions inventories from biomass feedstock production and transportation. It is structured as a central orchestrator (`FPEAM` class) that assembles shared inputs, configures independent emission modules, runs them, and merges results.

## Package layout

```
src/FPEAM/
├── __init__.py             # Public surface re-exports: FPEAM, Data, IO, utils, EngineModules
├── FPEAM.py                # Orchestrator class
├── Data.py                 # Data container classes (subclass pd.DataFrame)
├── IO.py                   # CSV loading, config loading, resource path helper
├── utils.py                # Logger factory, configure_logging(), config validator, filepath validator
├── Router.py               # Shortest-path routing on a county road graph (networkx + scipy)
├── Interfaces.py           # Stub interfaces for external models (InMAP, BenMAP, Polysys)
├── Figures.py              # Stub figure module
├── EngineModules/
│   ├── __init__.py         # Re-exports all four modules
│   ├── EmissionFactors.py  # Static emission-factor calculations
│   ├── FugitiveDust.py     # On-farm and on-road particulate matter
│   ├── MOVES.py            # EPA MOVES wrapper (on-road transportation)
│   └── NONROAD.py          # EPA NONROAD wrapper (on-farm equipment)
├── configs/
│   ├── *.spec              # Annotated config schema (configobj format)
│   └── *.ini               # Default config values
├── data/
│   ├── equipment/          # Equipment use rate tables
│   ├── inputs/             # Reference data (emission factors, silt, FIPS maps, …)
│   ├── outputs/            # Example/golden outputs (tracked in git)
│   └── production/         # Example production scenarios
├── gui/                    # Legacy PyQt5 GUI (see GUI section below)
└── scripts/
    └── fpeam.py            # CLI entrypoint
```

## Data flow

```
run_config.ini
      │
      ▼
 FPEAM.__init__
  ├── load Equipment, Production, FeedstockLossFactors, TruckCapacity
  ├── (optionally) build Router from transportation graph + node locations
  └── configure each requested module (EmissionFactors, FugitiveDust, MOVES, NONROAD)
         │
         ▼
 FPEAM.run()
  ├── EmissionFactors.run()   → results DataFrame (lb pollutant / row)
  ├── FugitiveDust.run()      → results DataFrame
  ├── MOVES.run()             → results DataFrame (requires MOVES + MySQL)
  └── NONROAD.run()           → results DataFrame (requires NONROAD + MySQL)
         │
         ▼
 FPEAM.collect()
  ├── stack module results
  ├── apply feedstock loss factors to production quantities
  └── merge with production to enable normalisation
         │
         ▼
 FPEAM.summarize()
  └── write per-region, per-module, and normalised CSVs to project_path
```

## Key classes

### `Data` (`Data.py`)

Thin subclass of `pd.DataFrame`. Each concrete subclass (`Equipment`, `Production`, `EmissionFactor`, `ResourceDistribution`, etc.) declares a `COLUMNS` tuple that drives type-casting and optional backfill.  
`__init__` validates after load; raises `RuntimeError` naming the subclass and source on failure.

### `Module` (`EngineModules/Module.py`)

Abstract base for all engine modules. Handles config loading (merges defaults from bundled `.ini`, validates against bundled `.spec`), unit conversions dict, and a standard `run()`/`save()`/`__enter__`/`__exit__` contract.

### `FPEAM` (`FPEAM.py`)

Orchestrator. Owns shared datasets, the joblib memory cache (temp dir), and the router. `collect()` is the most important post-processing step: it merges module results with production data and applies loss factors to derive delivered feedstock quantities.

### `Router` (`Router.py`)

Wraps a `networkx.Graph` built from a county road edge table. `get_route(start, end)` finds the shortest path between two lat/lon points (nearest-node snapping via `scipy.spatial.cKDTree`) and returns VMT by county and road class.

## Configuration system

Each module uses `configobj` for hierarchical INI-style configs.

1. Default values come from the bundled `configs/<module>.ini`.
2. The schema (type, range, default) is defined in `configs/<module>.spec`.
3. User-supplied config values override defaults via `ConfigObj.merge()`.
4. Validation runs at module `__init__` time; errors are logged and raise `ConfigObjError`.

The orchestrator reads `run_config.ini` (schema in `run_config.spec`) plus one optional INI per module.

## External dependencies (MOVES and NONROAD)

MOVES and NONROAD must be installed separately and have different portability
boundaries. The FPEAM MOVES adapter has a Windows batch-command path and a
non-Windows Java-command path. The stock adapter has completed bounded live
runs with MOVES 5.0.1 on macOS arm64 and Linux x86_64. The NONROAD adapter
creates and executes batch files on Windows; on POSIX systems it invokes a
configured native NONROAD executable once for each generated options file.
Source-built NONROAD 2008a executables have completed the same bounded FPEAM
case on macOS arm64 and Linux x86_64. Exact environments, checks, and limits are
recorded in [`live_external_model_validation.md`](live_external_model_validation.md).

At a high level, FPEAM:

1. Reads from and writes to a MySQL- or compatible database used by MOVES.
2. Generates input XML files for each MOVES run (one per county/year).
3. Invokes MOVES through the platform-specific command path and reads results
   back from the database.
4. NONROAD uses flat-file inputs/outputs and either the Windows batch path or
   direct native-executable invocation on POSIX systems.

Running FPEAM with only `EmissionFactors` and/or `FugitiveDust` does **not** require MOVES, NONROAD, or MySQL.

See [`support.md`](support.md) for the claim-level platform matrix and live-
verification requirements. A separate dated Kestrel qualification exercised
two isolated work units through a Slurm array, including controlled failure,
retry, collection, and comparison with local-Linux baselines. This is bounded
execution evidence, not a performance, scaling, automatic-partitioning, or
general scheduler claim.

### Work-unit execution boundary

The packaged work-unit contract adds a fifth, optional execution boundary
without changing the calculation modules or the ordinary local command. A
content-addressed plan contains independent FPEAM CLI invocations, explicit
working directories, required outputs, exclusive-resource labels, timeouts, and
non-sensitive metadata. Workers execute exact argument vectors without a shell
and write atomic results with logs and output digests. Collection verifies plan
identity, completeness, exit status, and output integrity.

The local reference runner honors exclusive-resource labels. Slurm and AWS
Batch can map their array indexes to the same canonical unit order through the
worker CLI, but scheduler submission and distributed locking remain backend
responsibilities. Model-aware partitioning must give each concurrent MOVES or
NONROAD unit isolated mutable state. The complete contract and bounded Kestrel
record are documented in [`work_units.md`](work_units.md).

## GUI (legacy)

`src/FPEAM/gui/` contains a PyQt5 GUI (`AllModuleTab.py`) that was developed for Windows and is not exercised by tests or CI. It is present for reference but should be considered unmaintained. Use the CLI (`fpeam` entrypoint) or Python API for current workflows.

## Testing

Tests live in `tests/unit_tests/`. Run with:

```bash
pixi run test
# or
PYTHONPATH=src python -m pytest tests/
```

CI runs on push/PR to `dev` and `master` via `.github/workflows/test.yml`.

Current coverage: `test_data`, `test_io`, `test_emissionfactors`, `test_emissionfactors_extended`, `test_router`, `test_fugitivedust`, `test_region_emission_factors`, `test_provider_interface`, `test_geophysical_context`, `test_ammonia_provider`.

## Dynamic emission-factor providers

See [`docs/emission_factor_providers.md`](emission_factor_providers.md) for the full provider architecture, `AmmoniaFertilizerProvider` documentation, geophysical context schema, and a guide to writing custom providers.
