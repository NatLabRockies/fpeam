# SPDX-License-Identifier: LicenseRef-FPEAM
"""Scientific invariants shared by FPEAM calculation modules."""

from importlib.resources import files as package_files

from configobj import ConfigObjError
import pytest

from FPEAM.EngineModules.Module import Module


def test_module_rejects_invalid_nested_configuration(tmp_path):
    """Nested schema failures must stop execution rather than only emit a log."""
    module = Module.__new__(Module)
    module.__name__ = "moves"
    module._configspec = str(package_files("FPEAM").joinpath("configs/moves.spec"))

    with pytest.raises(ConfigObjError, match="malformed config for moves"):
        Module.config.fset(
            module,
            {
                "scenario_name": "invalid-month",
                "project_path": str(tmp_path),
                "moves_timespan": {"month": "13,"},
            },
        )


def test_conversion_factors_preserve_reciprocal_unit_relationships():
    """Conversion factors map one source unit to the named target unit."""
    conversions = Module._set_conversions()

    assert conversions["ton"]["pound"] == pytest.approx(2000.0)
    assert conversions["tonne"]["ton"] == pytest.approx(1.10231131)
    assert conversions["mile"]["kilometer"] * conversions["kilometer"]["mile"] == pytest.approx(
        1.0, rel=1e-5
    )
    assert conversions["gram"]["pound"] == pytest.approx(0.002204623)
    assert conversions["gram"]["ton"] * conversions["ton"]["pound"] == pytest.approx(
        conversions["gram"]["pound"], rel=1e-4
    )
