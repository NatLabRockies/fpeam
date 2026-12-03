# Reproducible county ammonia application

This package reproduces the empirical application reported in the FPEAM
SoftwareX manuscript. It computes a corn-grain nitrogen-fertilizer ammonia
volatilization rate for 2,796 contiguous-U.S. counties with cropland and
complete context data. It also provides a four-county case that runs through
the public FPEAM command line, including configuration loading, the dynamic
emission-factor provider, collection, and summary output.

The application demonstrates deterministic spatial differentiation and the
software path used to calculate it. It is not a validation against measured
ammonia fluxes, an atmospheric model, or the National Emissions Inventory.

## Reproduce the national result

From the repository root:

```bash
pixi install --locked
pixi run python analysis/softwarex_ammonia/run_analysis.py \
  --output-dir analysis/softwarex_ammonia/results \
  --verify
```

The command writes:

- `county_nh3_rates.csv`, one rate per county in lb NH3 per lb nitrogen
  applied; and
- `summary.json`, the reported distribution, production-weighted mean,
  input-domain counts, and exact log-variance decomposition.

The frozen expected outputs are in `expected/`. The verification tolerance for
county rates is a relative tolerance of `1e-12` and an absolute tolerance of
`1e-14`; the JSON summary must match exactly in the locked environment.

At the frozen checkpoint, the application produces 2,796 county rates. Their
median is 0.02470, their mean is 0.02878, and their range is 0.00749 to 0.15743
lb NH3 per lb N. The corn-production-weighted mean over 2,428 producing
counties is 0.0316222, equal to the fertilizer-mix rate because the reference
condition is defined to preserve that mean. This is an internal consistency
check rather than independent validation. Soil pH, temperature, and wind
account for 63.7%, 32.7%, and 3.6%
of the between-county variance of the logged combined correction,
respectively.

## Run the reviewer case through FPEAM

The reviewer fixture contains Champaign County, Illinois (17019); Story County,
Iowa (19169); Sedgwick County, Kansas (20173); and Lancaster County, Nebraska
(31109). From the repository root:

```bash
pixi run softwarex-reviewer
```

The run intentionally emits a warning that corn grain has no farm-gate loss
factor and therefore receives a 0% loss at that stage. It writes the standard
raw output and three FPEAM summary tables. The expected county rates are:

| County FIPS | Rate (lb NH3/lb N) |
| --- | ---: |
| 17019 | 0.032978 |
| 19169 | 0.040322 |
| 20173 | 0.047622 |
| 31109 | 0.034769 |

The reviewer inputs are deterministic subsets of tracked national inputs.
Regenerate them with:

```bash
pixi run python analysis/softwarex_ammonia/provenance/build_reviewer_inputs.py
```

## Regenerate the county context

The archived NOAA normal files, county crosswalk, state-station wind table,
and cropland-masked soil table can regenerate the context table:

```bash
pixi run python \
  analysis/softwarex_ammonia/provenance/build_county_context.py
```

The soil aggregation that preceded this step required large NLR-prepared 1 km
rasters and ran as a batch job on NLR's Kestrel system. The exact algorithm is
recorded in `provenance/aggregate_cropland_soils.py`; the large rasters are not
redistributed here. The resulting county table is included so reviewers do not
need access to Kestrel.

## Regenerate figures

```bash
pixi run python analysis/softwarex_ammonia/make_figures.py
```

The script creates PDF and PNG versions of the map, response-function panels,
and rate distribution in `figures/`. Every reported number is read from the
archived CSV or JSON rather than copied into the plotting code.

## Important interpretation limits

- The fertilizer subtype shares inherited from the 2016 Billion-Ton inputs sum
  to 0.99. FPEAM preserves those shares and treats the unallocated 1% as having
  zero emissions; the analysis emits a warning and does not silently
  renormalize them.
- The base rates and spatial correction functions come from different sources.
  The combined formulation has not been calibrated against flux measurements.
- Soil pH is clamped to the 5.5 to 8.6 domain reported by Zhan et al. (2021).
  The clamp affects 1,078 counties below the lower bound and one county above
  the upper bound. Many eastern values represent mapped, potentially unlimed
  soil rather than current managed-field pH.
- Temperature is not clamped. The warmest growing-season county means extend
  modestly beyond the reported 29 °C input domain.
- Wind is represented by one 2023 annual airport-station value per state, not a
  county or growing-season climatology.
- Precipitation is retained in the context table for provenance but is inert in
  the current provider.
- Only corn grain is evaluated. These results should not be generalized to
  other feedstocks without their activity data and fertilizer mix.

See [SOURCES.md](SOURCES.md) for source versions, transformations, and units,
and `CHECKSUMS.sha256` for the integrity record.
