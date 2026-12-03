# SPDX-License-Identifier: LicenseRef-FPEAM
"""Contract tests that execute FPEAM's MOVES XML writers directly."""

from pathlib import Path

import pytest
from lxml import etree

from FPEAM.EngineModules.MOVES import MOVES


def _moves_xml_stub(tmp_path, version, db_port=3306):
    moves = MOVES.__new__(MOVES)
    moves.year = 2020
    moves.month = [1, 7]
    moves.day = 5
    moves.beginning_hour = 8
    moves.ending_hour = 9
    moves.moves_version = version
    moves.db_host = "localhost"
    moves.db_port = db_port
    moves.moves_output_db = "fpeam_output"
    moves.fuel_supply_fuel_type_id = ("2",)
    moves.polname = {"NOX": "Oxides of Nitrogen"}
    moves.polkey = {"NOX": "3"}
    moves.prockey = {"NOX": ["1"]}
    moves.procname = {"1": "Running Exhaust"}
    moves.roaddict = {
        "1": "Off-Network",
        "2": "Rural Restricted Access",
        "3": "Rural Unrestricted Access",
        "4": "Urban Restricted Access",
        "5": "Urban Unrestricted Access",
    }
    moves.save_path_importfiles = str(tmp_path / "import_files")
    moves.save_path_runspecfiles = str(tmp_path / "run_specs")
    moves.save_path_nationalinputs = str(tmp_path / "national_inputs")
    for directory in (
        moves.save_path_importfiles,
        moves.save_path_runspecfiles,
        moves.save_path_nationalinputs,
    ):
        Path(directory).mkdir(parents=True)

    county = tmp_path / "county_inputs"
    county.mkdir()
    moves.agedistfilename = str(county / "01001_age.csv")
    moves.fuelsupply_filename = str(county / "01001_fuelsup.csv")
    moves.fuelformulation_filename = str(county / "01001_fuelform.csv")
    moves.fuelusage_filename = str(county / "01001_fuelusage.csv")
    moves.avft_filename = str(tmp_path / "national_inputs" / "avft.csv")
    moves.met_filename = str(county / "01001_met.csv")
    moves.roadtypevmt_filename = str(county / "01001_roadtype.csv")
    moves.sourcetype_filename = str(county / "01001_sourcetype.csv")
    moves.vmt_filename = str(county / "01001_hpms.csv")
    return moves


@pytest.mark.parametrize(
    ("version", "zone_tag", "generic_table", "has_ramp"),
    [
        ("MOVES3", "zoneMonthHour", "agecategory", True),
        ("MOVES5.0.1", "zonemonthhour", "activitytype", False),
    ],
)
def test_import_writer_emits_version_specific_contract(
    tmp_path, version, zone_tag, generic_table, has_ramp
):
    moves = _moves_xml_stub(tmp_path, version)

    moves._create_xml_import("01001")

    root = etree.parse(moves.xmlimport_filename).getroot()
    importer = root.find("importer")
    assert importer is not None
    assert importer.get("mode") == "county"
    assert importer.find(zone_tag) is not None
    assert (importer.find("rampfraction") is not None) is has_ramp
    assert importer.findtext("generic/parts/anytable/tablename") == generic_table
    assert root.find(".//geographicselection").get("key") == "01001"
    assert root.find(".//databaseselection").get("databasename") == (
        f"fips_01001_2020_{version.replace('.', '_')}_in"
    )


@pytest.mark.parametrize(("version", "skip_validation"), [("MOVES3", False), ("MOVES5.0.1", True)])
def test_runspec_writer_emits_version_specific_contract(tmp_path, version, skip_validation):
    moves = _moves_xml_stub(tmp_path, version)

    moves._create_xml_runspec("01001")

    root = etree.parse(moves.runspec_filename).getroot()
    assert root.tag == "runspec"
    assert root.get("version") == version
    assert root.find(".//geographicselection").get("key") == "01001"
    assert root.find("outputdatabase").get("databasename") == "fpeam_output"
    assert (root.find("skipdomaindatabasevalidation") is not None) is skip_validation
    assert root.find("lookuptableflags").get("scenarioid") == "01001_2020_1_7_5"


def test_xml_writers_leave_native_port_to_mysql_port_file(tmp_path):
    moves = _moves_xml_stub(tmp_path, "MOVES5.0.1", db_port=43306)

    moves._create_xml_import("01001")
    moves._create_xml_runspec("01001")

    import_root = etree.parse(moves.xmlimport_filename).getroot()
    runspec_root = etree.parse(moves.runspec_filename).getroot()
    assert import_root.find(".//databaseselection").get("servername") == "localhost"
    assert runspec_root.find("outputdatabase").get("servername") == "localhost"
    assert runspec_root.find("scaleinputdatabase").get("servername") == "localhost"
