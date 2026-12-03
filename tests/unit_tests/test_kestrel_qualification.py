# SPDX-License-Identifier: LicenseRef-FPEAM
"""Contracts for the reproducible Kestrel qualification case."""

import importlib.util
import json
from pathlib import Path
import sys

from configobj import ConfigObj


_SCRIPT = Path(__file__).parents[2] / "validation" / "kestrel" / "prepare.py"
_VALIDATION_ROOT = _SCRIPT.parent


def _load_script():
    spec = importlib.util.spec_from_file_location("kestrel_qualification", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_prepare_writes_two_isolated_password_free_work_units(tmp_path):
    qualification = _load_script()
    root = tmp_path / "qualification"

    artifacts = qualification.prepare(
        root=root,
        account="test-allocation",
        fpeam_revision="0123456789abcdef",
        moves_revision="6305ff09be1507bbc7a96d688abd0b13fddc54ce",
    )

    payload = json.loads(artifacts.plan.read_text(encoding="utf-8"))
    assert payload["metadata"] == {
        "account": "test-allocation",
        "fpeam_revision": "0123456789abcdef",
        "input_case": "packaged-2017-bc1060",
        "moves_database": "movesdb20241112",
        "moves_revision": "6305ff09be1507bbc7a96d688abd0b13fddc54ce",
        "scheduler": "Slurm",
        "site": "Kestrel",
    }
    assert [unit["unit_id"] for unit in payload["units"]] == [
        "moves-bc1060-2017",
        "nonroad-bc1060-2017",
    ]
    assert all(unit["command"][0] == sys.executable for unit in payload["units"])
    assert payload["units"][0]["resources"] == ["database:moves-bc1060-2017"]
    assert payload["units"][1]["resources"] == ["database:nonroad-bc1060-2017"]

    moves_config = artifacts.moves_config.read_text(encoding="utf-8")
    nonroad_config = artifacts.nonroad_config.read_text(encoding="utf-8")
    combined = artifacts.plan.read_text(encoding="utf-8") + moves_config + nonroad_config
    assert "moves_db_pass" not in combined
    assert "nonroad_db_pass" not in combined
    assert "/tmp/fpeam-kestrel-moves" in moves_config
    assert "/tmp/fpeam-moves-data" in moves_config
    assert "/tmp/fpeam-nonroad" in nonroad_config
    assert "/tmp/nr" in nonroad_config
    assert ConfigObj(str(artifacts.nonroad_config))["nonroad"]["irrigated_feedstock_names"] == [
        "corn grain"
    ]
    assert ConfigObj(str(artifacts.moves_config))["moves"]["moves_timespan"]["month"] == ["1"]
    assert "month = 1," in moves_config
    assert "beginning_hour = 8" in moves_config
    assert "ending_hour = 8" in moves_config
    nonroad_message = "/tmp/nr/nonroad_kestrel_2017/MESSAGES/VA_f0_t0_a0.msg"
    assert len(nonroad_message) <= 60


def test_prepare_rejects_nonrevision_identifiers(tmp_path):
    qualification = _load_script()

    for revision in ("", "main", "abc/123", "g" * 40):
        try:
            qualification.prepare(
                root=tmp_path / revision.replace("/", "-"),
                account="test-allocation",
                fpeam_revision=revision,
                moves_revision="6305ff09be1507bbc7a96d688abd0b13fddc54ce",
            )
        except ValueError as exc:
            assert "revision" in str(exc)
        else:
            raise AssertionError(f"accepted nonrevision identifier: {revision!r}")


def test_slurm_jobs_keep_compute_off_login_nodes_and_credentials_out_of_source():
    setup = (_VALIDATION_ROOT / "setup.sbatch").read_text(encoding="utf-8")
    array = (_VALIDATION_ROOT / "run-array.sbatch").read_text(encoding="utf-8")
    collection = (_VALIDATION_ROOT / "collect.sbatch").read_text(encoding="utf-8")

    for script in (setup, array, collection):
        assert "#SBATCH --account=" not in script
        assert "${FPEAM_QUALIFICATION_ROOT:?" in script
        assert "FPEAM_MOVES_DB_PASS=moves" not in script
        assert "FPEAM_NONROAD_DB_PASS=moves" not in script
    for script in (setup, array):
        assert "module load apptainer" in script
        assert "unset LD_PRELOAD" in script
    assert "python -m FPEAM.work_units execute-index" not in array
    assert "-m FPEAM.work_units" in array
    assert "execute-index" in array
    assert "#SBATCH --exclusive" in array
    assert "FPEAM_QUALIFICATION_FAIL_MOVES" in array
    assert "FPEAM_QUALIFICATION_FORCE" in array
    assert 'force_args+=("--force")' in array
    assert "input-evidence/${SLURM_ARRAY_JOB_ID}_${SLURM_ARRAY_TASK_ID}" in array
    for input_directory in (
        "county_inputs",
        "national_inputs",
        "import_files",
        "run_specs",
    ):
        assert f'"${{moves_data}}/{input_directory}"' in array
    assert "MANIFEST.sha256" in array
    for setting in (
        "defaultServerName",
        "executionServerName",
        "outputServerName",
        "workerServerName",
    ):
        assert f"{setting} = 127.0.0.1\n" in array
    assert "ant/bin/ant -f build.xml compileall" in setup
    assert "MOVESCommandLine.class" in setup
    assert "module load go/1.22.0" in setup
    assert "go build -trimpath -o externalcalculatorlinux64 externalcalculatorgo.go" in setup
    assert (
        "go build -trimpath -mod=vendor -o externalgeneratorlinux64 externalgenerator.go" in setup
    )
    assert "mariadb-10.11.13-movesdb20241112-lctn1" in setup
    assert "mariadb-10.11.13-movesdb20241112-lctn1" in array
    assert setup.count("--lower-case-table-names=1") == 2
    assert array.count("--lower-case-table-names=1") == 1
    assert '[[ "${rateperdistance_rows}" == "2543" ]]' in array
    assert '[[ "${ratepervehicle_rows}" == "43" ]]' in array
    assert "mariadb-install-db" in setup
    assert "movesdb20241112.sql" in setup
    assert "-m FPEAM.work_units collect" in collection
    assert "FPEAM_EXPECT_COLLECTION" in collection
    assert "--summary" in collection
