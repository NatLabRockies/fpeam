# SPDX-License-Identifier: LicenseRef-FPEAM
"""Execution-boundary tests for the optional MOVES adapter."""

import os
import importlib
import subprocess
from types import SimpleNamespace

import pytest
import pandas as pd


moves_module = importlib.import_module("FPEAM.EngineModules.MOVES")


def test_unix_command_uses_configured_java_environment(tmp_path, monkeypatch):
    captured = {}
    moves_home = tmp_path / "MOVES"
    moves_home.mkdir()

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured.update(kwargs)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(moves_module, "_IS_WINDOWS", False)
    monkeypatch.setattr(moves_module, "_HOMEBREW_PREFIX", "/opt/homebrew")
    monkeypatch.delenv("JAVA_HOME", raising=False)
    monkeypatch.setenv("PATH", "/usr/bin")
    monkeypatch.setattr(moves_module.subprocess, "run", fake_run)

    moves_module._run_moves_command("-r", "/work/county.mrs", str(moves_home), "unused", timeout=73)

    java_home = "/opt/homebrew/opt/openjdk@17/libexec/openjdk.jdk/Contents/Home"
    assert captured["command"][0] == os.path.join(java_home, "bin", "java")
    assert captured["command"][-2:] == ["-r", "/work/county.mrs"]
    assert captured["cwd"] == str(moves_home)
    assert captured["timeout"] == 73
    assert captured["env"]["JAVA_HOME"] == java_home
    assert captured["env"]["PATH"].startswith(os.path.join(java_home, "bin") + os.pathsep)


def test_linux_command_discovers_java_from_path_without_homebrew(tmp_path, monkeypatch):
    captured = {}
    moves_home = tmp_path / "MOVES"
    moves_home.mkdir()

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured.update(kwargs)
        return SimpleNamespace(returncode=0)

    java_exe = "/usr/lib/jvm/java-17-openjdk-amd64/bin/java"
    monkeypatch.setattr(moves_module, "_IS_WINDOWS", False)
    monkeypatch.setattr(moves_module, "_HOMEBREW_PREFIX", "")
    monkeypatch.delenv("JAVA_HOME", raising=False)
    monkeypatch.setenv("PATH", "/usr/bin")
    monkeypatch.setattr(moves_module.shutil, "which", lambda *_args, **_kwargs: java_exe)
    monkeypatch.setattr(moves_module.subprocess, "run", fake_run)

    moves_module._run_moves_command("-r", "/work/county.mrs", str(moves_home), "unused")

    assert captured["command"][0] == java_exe
    assert captured["env"]["JAVA_HOME"] == "/usr/lib/jvm/java-17-openjdk-amd64"
    assert captured["env"]["PATH"].startswith("/usr/lib/jvm/java-17-openjdk-amd64/bin" + os.pathsep)


def test_unix_run_can_start_an_integrated_worker(tmp_path, monkeypatch):
    captured = {}
    moves_home = tmp_path / "MOVES"
    moves_home.mkdir()

    def fake_run(command, **kwargs):
        captured["command"] = command
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(moves_module, "_IS_WINDOWS", False)
    monkeypatch.setattr(moves_module, "_HOMEBREW_PREFIX", "")
    monkeypatch.setenv("JAVA_HOME", "/opt/java17")
    monkeypatch.setattr(moves_module.subprocess, "run", fake_run)

    moves_module._run_moves_command(
        "-r",
        "/work/county.mrs",
        str(moves_home),
        "unused",
        worker_config="/work/WorkerConfiguration.txt",
    )

    assert captured["command"][-3:] == [
        "-workerconfig=/work/WorkerConfiguration.txt",
        "-r",
        "/work/county.mrs",
    ]


def test_unix_run_exposes_nondefault_database_port_to_native_generator(tmp_path, monkeypatch):
    moves_home = tmp_path / "MOVES"
    moves_home.mkdir()
    port_file = moves_home / "MySQL.txt"
    port_file.write_text("3306\n", encoding="utf-8")
    observed = {}

    def fake_run(_command, **_kwargs):
        observed["port"] = port_file.read_text(encoding="utf-8")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(moves_module, "_IS_WINDOWS", False)
    monkeypatch.setattr(moves_module, "_HOMEBREW_PREFIX", "")
    monkeypatch.setenv("JAVA_HOME", "/opt/java17")
    monkeypatch.setattr(moves_module.subprocess, "run", fake_run)

    moves_module._run_moves_command(
        "-r",
        "/work/county.mrs",
        str(moves_home),
        "unused",
        database_port=43306,
    )

    assert observed["port"] == "43306\n"
    assert port_file.read_text(encoding="utf-8") == "3306\n"


def test_unix_command_propagates_nonzero_exit(tmp_path, monkeypatch):
    moves_home = tmp_path / "MOVES"
    moves_home.mkdir()
    monkeypatch.setattr(moves_module, "_IS_WINDOWS", False)
    monkeypatch.setattr(
        moves_module.subprocess, "run", lambda *_args, **_kwargs: SimpleNamespace(returncode=9)
    )

    with pytest.raises(subprocess.CalledProcessError) as excinfo:
        moves_module._run_moves_command("-i", "county.mrs", str(moves_home), "unused")

    assert excinfo.value.returncode == 9
    assert "-i county.mrs" in str(excinfo.value.cmd)


def test_windows_command_propagates_nonzero_exit(tmp_path, monkeypatch):
    moves_path = tmp_path / "MOVES"
    moves_path.mkdir()
    monkeypatch.setattr(moves_module, "_IS_WINDOWS", True)
    monkeypatch.setattr(moves_module.os, "system", lambda _command: 5)

    with pytest.raises(subprocess.CalledProcessError) as excinfo:
        moves_module._run_moves_command("-r", r"C:\\runs\\county.mrs", "unused", str(moves_path))

    assert excinfo.value.returncode == 5
    assert "MOVESCommandLine -r" in str(excinfo.value.cmd)


def test_homebrew_prefix_prefers_environment(monkeypatch):
    monkeypatch.setenv("HOMEBREW_PREFIX", "/custom/brew")
    monkeypatch.setattr(
        moves_module.subprocess,
        "check_output",
        lambda *_args, **_kwargs: pytest.fail("brew should not be called"),
    )

    assert moves_module._get_homebrew_prefix() == "/custom/brew"


def test_homebrew_prefix_does_not_probe_brew_on_linux(monkeypatch):
    monkeypatch.delenv("HOMEBREW_PREFIX", raising=False)
    monkeypatch.setattr(moves_module.platform, "system", lambda: "Linux")
    monkeypatch.setattr(
        moves_module.subprocess,
        "check_output",
        lambda *_args, **_kwargs: pytest.fail("brew should not be called on Linux"),
    )

    assert moves_module._get_homebrew_prefix() == ""


def test_scenario_identifier_is_stable():
    assert moves_module.MOVES._make_scenario_id(2020, 5, [1, 7], "01001") == "01001_2020_1_7_5"


@pytest.mark.parametrize(
    ("version", "has_fuel_subtype"), [("MOVES5.0.1", True), ("MOVES2014b", False)]
)
def test_output_database_schema_covers_required_result_tables(version, has_fuel_subtype):
    moves = moves_module.MOVES.__new__(moves_module.MOVES)
    cursor = type(
        "RecordingCursor",
        (),
        {
            "statements": [],
            "execute": lambda self, sql: self.statements.append(sql),
            "close": lambda self: None,
        },
    )()
    moves.conn = type("Connection", (), {"cursor": lambda self: cursor})()
    moves.moves_output_db = "fpeam_output"
    moves.moves_version = version

    moves._create_output_database()

    statements = "\n".join(cursor.statements)
    assert "CREATE DATABASE IF NOT EXISTS fpeam_output" in statements
    for table in ("movesactivityoutput", "movesoutput", "rateperdistance", "ratepervehicle"):
        assert f"`{table}`" in statements
    activity_statement = next(sql for sql in cursor.statements if "`movesactivityoutput`" in sql)
    assert ("fuelSubTypeID" in activity_statement) is has_fuel_subtype


def test_vmt_fraction_requires_a_complete_distribution():
    moves = moves_module.MOVES.__new__(moves_module.MOVES)
    valid = {"rural": 0.4, "urban": 0.6}

    moves.vmt_fraction = valid
    assert moves.vmt_fraction == valid

    with pytest.raises(ValueError, match="sum to 1.0"):
        moves.vmt_fraction = {"rural": 0.4, "urban": 0.5}


def test_cached_result_lookup_returns_fips_strings(monkeypatch):
    moves = moves_module.MOVES.__new__(moves_module.MOVES)
    moves.moves_output_db = "fpeam_output"
    moves.year = 2020
    moves.month = [1, 7]
    moves.day = 5
    moves.conn = object()
    seen = []

    def fake_read_sql(query, connection):
        seen.append((query, connection))
        if "rateperdistance" in query.lower():
            return pd.DataFrame({"fips": ["01001", "06075"]})
        if "ratepervehicle" in query.lower():
            return pd.DataFrame({"fips": ["01001"]})
        raise AssertionError(f"Unexpected cache query: {query}")

    monkeypatch.setattr(moves_module.pd, "read_sql", fake_read_sql)

    assert moves._get_cached_results() == ["01001"]
    assert len(seen) == 2
    assert all("yearID = 2020" in query for query, _connection in seen)
    assert all("monthID IN (1, 7)" in query for query, _connection in seen)
    assert all(connection is moves.conn for _query, connection in seen)
