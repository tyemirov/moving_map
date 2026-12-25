"""The ZIP code and sales tax commands replace their tables and keep them after a failure."""

import shutil
from pathlib import Path

import pytest
from sqlalchemy import insert

from map_database.models import PostalCode, SalesTax, UsZipcode
from sources import SQUARE, write_postal_workbook

FIXTURES = Path(__file__).resolve().parent / "fixtures"
WORKBOOK_URL = "https://postalpro.usps.com/files/zip_locale_detail.xlsx"
MULTIPOLYGON = SQUARE.replace("POLYGON ((", "MULTIPOLYGON(((").replace("))", ")))")


@pytest.fixture
def database(create_database):
    database = create_database()
    database.succeed("prepare")
    return database


@pytest.fixture
def tax_directory(tmp_path):
    directory = tmp_path / "taxes"
    directory.mkdir()
    shutil.copy(FIXTURES / "sales.csv", directory)
    return directory


def add_zip_boundary(database):
    with database.session() as session, session.begin():
        session.execute(insert(UsZipcode).values(gid=1, zcta5ce20="00001", geom=f"SRID=4326;{MULTIPOLYGON}"))


def postal_codes(database):
    return [(row[5], row[6], row[11]) for row in database.rows(PostalCode)]


def test_zip_codes_load_from_a_csv_file_and_survive_an_empty_one(database, tmp_path):
    database.succeed("postal", "--file", FIXTURES / "zip.csv")
    assert postal_codes(database) == [("00001", "Fixtureville", "0000")]
    empty = tmp_path / "empty.csv"
    empty.write_text((FIXTURES / "zip.csv").read_text().splitlines()[0] + "\n")
    assert "No ZIP code records found" in database.fail("postal", "--file", empty)
    assert postal_codes(database) == [("00001", "Fixtureville", "0000")]


def test_zip_codes_load_from_the_official_workbook(database, tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    write_postal_workbook(FIXTURES / "zip.csv", tmp_path, cache)
    database.succeed("postal", "--offline", "--cache", cache, "--url", WORKBOOK_URL)
    database.succeed("postal", "--offline", "--cache", cache, "--url", WORKBOOK_URL)
    assert postal_codes(database) == [("00001", "Fixtureville", "0000")]


def test_the_last_sales_tax_record_wins_and_gets_the_zip_code_shape(database, tax_directory):
    add_zip_boundary(database)
    database.succeed("sales-tax", "--directory", tax_directory)
    records = database.rows(SalesTax)
    assert records == [(1, "KS", "00001", "Fixtureville, County", 0.08, 0.05, 0.03, 0.0, 0.0, 1, MULTIPOLYGON)]

    sales = tax_directory / "sales.csv"
    original = sales.read_text()
    # The database rejects the missing state after it has removed the previous rows.
    for damaged in (original.replace("0.08", "invalid"), original + ",00002,Town,0.06,0.05,0.01,0,0,1\n"):
        sales.write_text(damaged)
        database.fail("sales-tax", "--directory", tax_directory)
        assert database.rows(SalesTax) == records


def test_sales_taxes_need_the_zip_code_boundaries(database, tax_directory):
    assert "us_zipcodes is empty" in database.fail("sales-tax", "--directory", tax_directory)
