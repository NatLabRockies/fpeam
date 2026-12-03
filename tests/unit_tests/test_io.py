# SPDX-License-Identifier: LicenseRef-FPEAM
"""Tests for FPEAM.IO — load() and load_configs() functions."""

import pandas as pd
import pytest

from FPEAM.IO import load, load_configs
from FPEAM.utils import redact_config


def test_load_configs_uses_environment_database_passwords(tmp_path, monkeypatch):
    config_path = tmp_path / "external-models.ini"
    config_path.write_text(
        "[moves]\n"
        "moves_db_pass = file-moves-password\n"
        "[nonroad]\n"
        "nonroad_db_pass = file-nonroad-password\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("FPEAM_MOVES_DB_PASS", "environment-moves-password")
    monkeypatch.setenv("FPEAM_NONROAD_DB_PASS", "environment-nonroad-password")

    config = load_configs(str(config_path))

    assert config["moves"]["moves_db_pass"] == "environment-moves-password"
    assert config["nonroad"]["nonroad_db_pass"] == "environment-nonroad-password"


def test_load_configs_preserves_file_passwords_without_environment_override(tmp_path, monkeypatch):
    config_path = tmp_path / "external-models.ini"
    config_path.write_text(
        "[moves]\n"
        "moves_db_pass = file-moves-password\n"
        "[nonroad]\n"
        "nonroad_db_pass = file-nonroad-password\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("FPEAM_MOVES_DB_PASS", raising=False)
    monkeypatch.delenv("FPEAM_NONROAD_DB_PASS", raising=False)

    config = load_configs(str(config_path))

    assert config["moves"]["moves_db_pass"] == "file-moves-password"
    assert config["nonroad"]["nonroad_db_pass"] == "file-nonroad-password"


def test_redact_config_hides_nested_secret_values_without_mutating_input():
    config = {
        "moves": {"moves_db_pass": "moves-secret", "moves_database": "movesdb"},
        "service": {"api_token": "token-secret", "user": "analyst"},
    }

    redacted = redact_config(config)

    assert redacted == {
        "moves": {"moves_db_pass": "<redacted>", "moves_database": "movesdb"},
        "service": {"api_token": "<redacted>", "user": "analyst"},
    }
    assert config["moves"]["moves_db_pass"] == "moves-secret"


class TestLoad:
    """Tests for IO.load()."""

    def test_basic_csv(self, tmp_path):
        """load() reads a well-formed CSV into a DataFrame with typed columns."""
        csv = tmp_path / "sample.csv"
        csv.write_text("feedstock,rate\ncorn grain,1.5\nwheat straw,0.8\n")
        df = load(str(csv), columns={"feedstock": str, "rate": float})
        assert list(df.columns) == ["feedstock", "rate"]
        assert len(df) == 2
        assert df["rate"].dtype == float

    def test_missing_file_raises(self):
        """load() raises FileNotFoundError for a non-existent path."""
        with pytest.raises((FileNotFoundError, IOError, OSError)):
            load("/does/not/exist.csv", columns={"col": str})

    def test_missing_columns_raises(self, tmp_path):
        """load() raises ValueError naming the missing columns."""
        csv = tmp_path / "partial.csv"
        csv.write_text("feedstock,rate\ncorn grain,1.5\n")
        with pytest.raises(ValueError, match="activity"):
            load(str(csv), columns={"feedstock": str, "rate": float, "activity": str})

    def test_extra_columns_ignored(self, tmp_path):
        """Columns present in the file but not in 'columns' dict are not loaded."""
        csv = tmp_path / "extra.csv"
        csv.write_text("feedstock,rate,extra_col\ncorn grain,1.5,junk\n")
        df = load(str(csv), columns={"feedstock": str, "rate": float})
        assert "extra_col" not in df.columns
        assert len(df) == 1

    def test_nan_handling(self, tmp_path):
        """load() returns NaN for blank cells in float columns."""
        csv = tmp_path / "nulls.csv"
        csv.write_text("feedstock,rate\ncorn grain,\nwheat straw,0.8\n")
        df = load(str(csv), columns={"feedstock": str, "rate": float})
        assert pd.isna(df.loc[0, "rate"])
        assert df.loc[1, "rate"] == 0.8
