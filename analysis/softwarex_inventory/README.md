# 2017 BC1060 inventory

This analysis uses the packaged BC1060 agricultural production and equipment
tables. It combines NONROAD NR08a, FPEAM's fugitive-dust and direct-factor
calculations, and MOVES 5.0.1 running-exhaust rates generated with FPEAM.
It retains CO2 and CO2-equivalent as distinct outputs.

## Run components

Use the repository's Pixi environment. Supply a short, fresh NONROAD work
path because the native program limits file paths to 60 characters. File
paths, database access, and executable settings go in a NONROAD INI. The
tested runtime uses the EPA NR08a data tree, a native executable built with
`make FLGS='-O2 -fallow-argument-mismatch'`, and the
`nrsourceusetype` and `nrhprangebin` tables from `movesdb20241112`.
Use `FPEAM_NONROAD_DB_PASS` for the password.

Prepare the scenario-specific tables described in
[Coverage assumptions](COVERAGE_ASSUMPTIONS.md). Point the NONROAD INI's
`nonroad_equipment` field to the generated crosswalk. Pass the generated
input directory to each component and to inventory assembly. The dust run
uses the generated field-dust table, which adds tillage factors for
soybeans, barley, cotton, oats, rice, and grain sorghum from the EPA
method and the repository's cropland soil data.

```sh
pixi run python analysis/softwarex_inventory/prepare_coverage_inputs.py /tmp/bc-inputs
for mode in base neutral adjusted; do
    env PYTHONPATH=src pixi run python analysis/softwarex_inventory/run_component.py \
        "$mode" --output /tmp/inventory-components --coverage-inputs /tmp/bc-inputs
done
env PYTHONPATH=src pixi run python analysis/softwarex_inventory/run_component.py \
    dust --output /tmp/inventory-components --coverage-inputs /tmp/bc-inputs
env PYTHONPATH=src pixi run python analysis/softwarex_inventory/run_component.py \
    nonroad --output /tmp/inventory-components --coverage-inputs /tmp/bc-inputs \
    --nonroad-config /tmp/nonroad.ini
```

The NONROAD runner audits the population, messages, options, and output for
each case before collecting results. It records empty cases only when the
native messages identify missing population and the activity has no mapped
equipment. Supported cases with missing, empty, or invalid results fail the
analysis. The optional `pilot` argument runs the packaged reference data.

## Reuse transport rates and assemble

Use the MOVES5 rate extract supplied with the case-study reproduction inputs. To
recreate it, select `version == "moves5"`, `process_id == 1`, and
`fuel_type == 2` from `downstream_outcomes.parquet`.
Keep `fips`, `version`, `process_id`, `fuel_type`, `month`,
`endpoint`, and `average_rate_per_distance_g_per_mi_process1_only`.
The retained rate sums 13 hourly terms and already includes the road-specific
weekday VMT fractions. The inventory assumes uniform travel across those
hours and equal allocation across the four seasons. It applies the rates to
record-level farm-gate trip estimates on a fixed 20-mile route and assigns
truck emissions to the production county. The rates describe the 2020
vehicle fleet applied to the 2017 activity scenario.

```sh
env PYTHONPATH=src pixi run python analysis/softwarex_inventory/assemble_inventory.py \
    --rates /tmp/moves5-rates.csv --run-directory /tmp/inventory-components \
    --coverage-inputs /tmp/bc-inputs \
    --output-directory output/inventory
```

The analysis retains the static direct factors except for corn fertilizer
ammonia, which uses the county-adjusted provider. The assembly script checks
the provider against its configured reference conditions. Counties lacking
context retain that reference rate. The combined table sums module masses by
county and pollutant before adding feedstock rows for any normalization.
The map shows two pollutant totals for the modeled sources. The revised
scenario covers all modeled crops with documented payload assumptions.
Equipment without a defensible mapping remains outside the NONROAD
estimate. The truck component omits emissions outside the
modeled window and processes other than running exhaust.

For the payload sensitivity, prepare inputs at `--payload-scale 0.8` and
`--payload-scale 1.2` and rerun dust using each table. The sensitivity script
expects the input folders `coverage_inputs`, `coverage_low`, and
`coverage_high` inside its work directory, with the central dust run in
`coverage/dust` and the low and high dust runs in their respective input folders.
