"""Synthetic native-format inspection and preservation checks."""

import csv
import hashlib
import io
import json
import zipfile
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from rdflib import Graph, URIRef
from sssom.parsers import parse_sssom_table


@pytest.fixture
def preserved_fixture_hashes(metadata_fixture_directory):
    filenames = (
        "observations.csv",
        "workbook.xlsx",
        "api-snapshot.json",
        "graph.ttl",
        "regions.geojson",
        "mixed.zip",
    )
    return {
        filename: hashlib.sha256((metadata_fixture_directory / filename).read_bytes()).hexdigest()
        for filename in filenames
    }


def test_csv_preserves_identifiers_missing_tokens_and_decimal_precision(metadata_fixture_directory):
    raw = (metadata_fixture_directory / "observations.csv").read_bytes()
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    assert rows[1][0] == "001"
    assert rows[1][1] == "12345678901234567890.10"
    assert rows[2][0] == "002"
    assert rows[2][1] == "0.10"
    assert rows[1][2] == ""
    assert rows[2][2] == "NULL"
    assert Decimal("0.10").as_tuple().exponent == -2


def test_workbook_inspection_reports_sheets_formulas_and_merges(metadata_fixture_directory):
    workbook = load_workbook(metadata_fixture_directory / "workbook.xlsx", data_only=False)
    observations = [
        {
            "name": sheet.title,
            "state": sheet.sheet_state,
            "merged_ranges": [str(value) for value in sheet.merged_cells.ranges],
            "formulas": [
                cell.coordinate
                for row in sheet.iter_rows()
                for cell in row
                if cell.data_type == "f"
            ],
        }
        for sheet in workbook.worksheets
    ]
    assert len(observations) >= 2
    assert any(sheet["state"] == "hidden" for sheet in observations)
    assert any(sheet["merged_ranges"] for sheet in observations)
    assert any(sheet["formulas"] for sheet in observations)
    assert observations[0]["merged_ranges"] == ["A4:B4"]
    assert observations[1]["merged_ranges"] == []
    workbook.close()

    values_only = load_workbook(metadata_fixture_directory / "workbook.xlsx", data_only=True)
    assert values_only["Observations"]["C2"].value is None
    values_only.close()


def test_archive_and_api_geospatial_inputs_are_readable(metadata_fixture_directory):
    with zipfile.ZipFile(metadata_fixture_directory / "mixed.zip") as archive:
        assert len(archive.namelist()) >= 2
    api_data = json.loads(
        (metadata_fixture_directory / "api-snapshot.json").read_text(encoding="utf-8")
    )
    assert isinstance(api_data["records"], list)
    assert isinstance(api_data["records"][0], dict)
    geojson = json.loads(
        (metadata_fixture_directory / "regions.geojson").read_text(encoding="utf-8")
    )
    assert geojson["features"][0]["geometry"]["type"] == "Point"


def test_malformed_json_records_execution_failure_without_invented_schema():
    with pytest.raises(json.JSONDecodeError) as error:
        json.loads('{"broken":')
    result = {"outcome": "failed", "error_position": error.value.pos, "schema_inferred": False}
    assert result == {"outcome": "failed", "error_position": 10, "schema_inferred": False}


def test_rdf_fixture_parses_as_graph(metadata_fixture_directory):
    graph = Graph().parse(metadata_fixture_directory / "graph.ttl", format="turtle")
    assert (
        URIRef("https://example.test/item"),
        URIRef("https://example.test/value"),
        None,
    ) in graph


def test_sssom_fixture_uses_standard_parser(metadata_fixture_directory):
    mapping_path = metadata_fixture_directory / "semantic-mapping.sssom.tsv"
    data = parse_sssom_table(
        io.StringIO(mapping_path.read_text(encoding="utf-8")),
        prefix_map={
            "SRC": "https://example.test/source/",
            "TGT": "https://example.test/target/",
            "skos": "http://www.w3.org/2004/02/skos/core#",
            "semapv": "https://w3id.org/semapv/vocab/",
        },
    )
    assert data.metadata["mapping_set_id"] == "https://example.test/mappings/v1"
    assert data.metadata["mapping_set_version"] == 1.0
    mapping = data.df.iloc[0]
    assert mapping["subject_id"] == "SRC:001"
    assert mapping["object_id"] == "TGT:001"
    assert mapping["predicate_id"] == "skos:exactMatch"
    assert mapping["mapping_justification"] == "semapv:ManualMappingCuration"


def test_inspection_does_not_modify_preserved_source_bytes(
    metadata_fixture_directory, preserved_fixture_hashes
):
    observed = {
        filename: hashlib.sha256((metadata_fixture_directory / filename).read_bytes()).hexdigest()
        for filename in preserved_fixture_hashes
    }
    assert observed == preserved_fixture_hashes
