"""Weather station records become CSV rows for the database loader."""

import csv

import pytest

from scripts.parse_stations import parse_stations_file


def station_record(station_id="US000000001", state="KS", description="TOPEKA"):
    return f"{station_id:<11} {39.5:8.4f} {-98.5:9.4f} {100.0:6.1f} {state:<2} {description}\n"


@pytest.fixture
def parse(tmp_path):
    def parse_records(*records):
        source = tmp_path / "stations.txt"
        output = tmp_path / "stations.csv"
        source.write_text("".join(records))
        parse_stations_file(source, output)
        with output.open(newline="") as rows:
            return list(csv.reader(rows))

    return parse_records


def test_station_without_distance_keeps_full_description(parse):
    assert parse(station_record()) == [
        ["US000000001", "39.5000", "-98.5000", "100.0", "KS", "TOPEKA", "", ""]
    ]


def test_distance_and_direction_are_separated_from_description(parse):
    assert parse(station_record(description="TOPEKA 5.2 NNW"))[0][5:] == ["TOPEKA", "5.2", "NNW"]


def test_stations_outside_the_united_states_are_excluded(parse):
    assert parse(station_record(station_id="CA000000001")) == []


def test_station_without_a_state_is_excluded(parse):
    assert parse(station_record(state="")) == []


def test_description_drops_separators_and_is_limited_to_100_characters(parse):
    description = parse(station_record(description='A,"B" ' + "C" * 200))[0][5]
    assert description == "AB " + "C" * 97
