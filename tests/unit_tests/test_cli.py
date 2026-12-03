# SPDX-License-Identifier: LicenseRef-FPEAM
"""End-to-end tests for the supported command-line reviewer workflow."""

from pathlib import Path
import tomllib

import pandas as pd

from FPEAM.scripts.fpeam import main


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def test_builtin_example_writes_reviewable_outputs(tmp_path, caplog):
    output_dir = tmp_path / "results"

    exit_code = main(["--example", str(output_dir)])

    assert exit_code == 0
    expected = {
        "fpeam_example_raw.csv",
        "fpeam_example_total_emissions_by_module.csv",
        "fpeam_example_total_emissions_by_production_region.csv",
        "fpeam_example_normalized_total_emissions_by_production_region.csv",
    }
    assert expected.issubset({path.name for path in output_dir.iterdir()})

    raw = pd.read_csv(output_dir / "fpeam_example_raw.csv")
    assert not raw.empty
    assert set(raw["module"]) == {"emission factors"}
    assert (raw["pollutant_amount"] >= 0).all()
    assert "config has extra value" not in caplog.text


def test_version_option_reports_package_version(capsys):
    exit_code = main(["--version"])

    assert exit_code == 0
    assert capsys.readouterr().out.strip().startswith("FPEAM ")


def test_example_config_is_packaged():
    from importlib.resources import files

    config = files("FPEAM").joinpath("configs/example.ini")
    assert Path(str(config)).is_file()


def test_softwarex_reviewer_task_runs_source_package():
    pixi_config = tomllib.loads((REPOSITORY_ROOT / "pixi.toml").read_text(encoding="utf-8"))

    command = pixi_config["tasks"]["softwarex-reviewer"]

    assert "PYTHONPATH=src" in command
    assert "analysis/softwarex_ammonia/reviewer/run_config.ini" in command
    assert "analysis/softwarex_ammonia/reviewer/emissionfactors.ini" in command
