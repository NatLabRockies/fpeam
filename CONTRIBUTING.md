# Contributing to FPEAM

FPEAM welcomes reproducible bug reports, documentation corrections, tests,
and focused software improvements. Open an issue before starting a change that
alters scientific behavior, public interfaces, configuration contracts, or
dependencies so that its scope and validation can be agreed in advance.

## Development setup

Install the locked environment from the repository root:

```bash
pixi install --locked
```

Create a focused branch from the current development base. Keep unrelated
changes separate and add or update tests before changing behavior.

Run the local checks before requesting review:

```bash
pixi run format-check
pixi run lint
pixi run test
pixi run coverage
pixi run python -m build --sdist --wheel
```

The coverage policy treats the supported submission core, MOVES adapter, and
NONROAD adapter as separate tiers. The legacy GUI and retired maintenance
scripts are reported but do not dilute the supported-core threshold.

Pull requests should explain the problem, the chosen approach, scientific or
data implications, validation performed, and any remaining limitations. Do
not include credentials, restricted data, generated run outputs, or software
from external models whose licenses do not permit redistribution.

## Scientific and data changes

A change to an equation, factor, default, or source dataset must cite its
source and record units, transformations, assumptions, and expected numerical
effects. Include a small deterministic fixture where possible. New empirical
results should identify the exact FPEAM revision and input-data versions used.

## Reporting problems

Use the [issue tracker](https://github.com/NatLabRockies/fpeam/issues) for
reproducible defects and feature requests. Include the FPEAM version, operating
system, Python version, command, redacted configuration, and the smallest input
that demonstrates the problem. Report security concerns through the private
channel described in [SECURITY.md](SECURITY.md).

By participating, contributors agree to follow the
[code of conduct](CODE_OF_CONDUCT.md).
