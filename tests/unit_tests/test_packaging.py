# SPDX-License-Identifier: LicenseRef-FPEAM
"""Packaging metadata contracts for the supported release artifact."""

import runpy
from pathlib import Path

import setuptools

from FPEAM import FPEAM


def _setup_metadata(monkeypatch):
    captured = {}

    def capture_setup(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(setuptools, "setup", capture_setup)
    runpy.run_path(str(Path(__file__).parents[2] / "setup.py"), run_name="__main__")
    return captured


def test_release_metadata_matches_supported_runtime(monkeypatch):
    metadata = _setup_metadata(monkeypatch)

    assert metadata["version"] == FPEAM.__version__
    assert metadata["python_requires"] == ">=3.11"
    assert metadata["url"] == "https://github.com/NatLabRockies/fpeam"
    assert metadata["license"] == "FPEAM License"
    assert metadata["license_files"] == ["LICENSE.md"]
    assert not any(item.startswith("License ::") for item in metadata["classifiers"])
    assert "Operating System :: OS Independent" in metadata["classifiers"]
    assert "Programming Language :: Python :: 3.11" in metadata["classifiers"]


def test_legacy_gui_is_not_a_core_dependency(monkeypatch):
    metadata = _setup_metadata(monkeypatch)

    assert not any(
        requirement.lower().startswith("pyqt") for requirement in metadata["install_requires"]
    )
    assert metadata["extras_require"]["gui"] == ["PyQt5>=5.15"]


def test_console_scripts_include_model_and_worker_entry_points(monkeypatch):
    metadata = _setup_metadata(monkeypatch)

    assert metadata["entry_points"]["console_scripts"] == [
        "fpeam = FPEAM.scripts.fpeam:main",
        "fpeam-work = FPEAM.work_units:main",
    ]


def test_inmap_boundary_resource_is_included(monkeypatch):
    metadata = _setup_metadata(monkeypatch)

    packaged_files = set(metadata["package_data"]["FPEAM"])
    expected_boundary_files = {
        "data/inputs/tl_2019_us_county/tl_2019_us_county.cpg",
        "data/inputs/tl_2019_us_county/tl_2019_us_county.dbf",
        "data/inputs/tl_2019_us_county/tl_2019_us_county.prj",
        "data/inputs/tl_2019_us_county/tl_2019_us_county.shp",
        "data/inputs/tl_2019_us_county/tl_2019_us_county.shp.ea.iso.xml",
        "data/inputs/tl_2019_us_county/tl_2019_us_county.shp.iso.xml",
        "data/inputs/tl_2019_us_county/tl_2019_us_county.shx",
    }

    assert expected_boundary_files.issubset(packaged_files)


def test_package_data_uses_an_explicit_allowlist(monkeypatch):
    metadata = _setup_metadata(monkeypatch)

    packaged_files = metadata["package_data"]["FPEAM"]

    assert packaged_files
    assert not any("*" in path or "?" in path or "[" in path for path in packaged_files)
    assert "data/inputs/tl_2019_us_county/Untitled.ipynb" not in packaged_files
    assert not any(path.startswith("data/outputs/full_run_") for path in packaged_files)


def test_local_config_is_excluded_from_distribution_metadata(monkeypatch):
    metadata = _setup_metadata(monkeypatch)
    packaged_files = set(metadata["package_data"]["FPEAM"])
    expected_configs = {
        "configs/bc1060.ini",
        "configs/btsnext_test.ini",
        "configs/emissionfactors.ini",
        "configs/example.ini",
        "configs/fpeam.ini",
        "configs/fugitivedust.ini",
        "configs/moves.ini",
        "configs/nonroad.ini",
        "configs/run_config.ini",
    }

    assert expected_configs.issubset(packaged_files)
    assert "configs/*.ini" not in packaged_files
    assert "configs/local.ini" not in packaged_files


def test_data_directories_are_declared_packages(monkeypatch):
    metadata = _setup_metadata(monkeypatch)

    expected = {
        "FPEAM.configs",
        "FPEAM.data",
        "FPEAM.data.equipment",
        "FPEAM.data.inputs",
        "FPEAM.data.inputs.tl_2019_us_county",
        "FPEAM.data.outputs",
        "FPEAM.data.production",
        "FPEAM.schemas",
    }
    assert expected.issubset(metadata["packages"])


def test_release_policy_and_citation_files_are_present():
    repository_root = Path(__file__).parents[2]

    for relative_path in (
        "CITATION.cff",
        "CODE_OF_CONDUCT.md",
        "CONTRIBUTING.md",
        "GOVERNANCE.md",
        "LICENSE.md",
        "SECURITY.md",
    ):
        assert (repository_root / relative_path).is_file(), relative_path


def test_license_preserves_the_fpeam_terms_and_copyright():
    repository_root = Path(__file__).parents[2]
    license_text = (repository_root / "LICENSE.md").read_text(encoding="utf-8")

    assert "Redistribution and use in source and binary forms" in license_text
    assert "Copyright (c) 2018 Alliance for Sustainable Energy, LLC; Noah Fisher" in license_text
    assert "The entire corresponding source code" in license_text
    assert "prior written consent of Alliance" in license_text
