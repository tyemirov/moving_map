"""Weather station records become rows for the database loader."""

import pytest

from scripts.parse_stations import read_stations


def station_record(station_id="US000000001", state="KS", description="TOPEKA"):
    return f"{station_id:<11} {39.5:8.4f} {-98.5:9.4f} {100.0:6.1f} {state:<2} {description}\n"


@pytest.fixture
def parse(tmp_path):
    def parse_records(*records):
        source = tmp_path / "stations.txt"
        source.write_text("".join(records))
        return list(read_stations(source))

    return parse_records


def test_station_without_distance_keeps_full_description(parse):
    assert parse(station_record()) == [{
        "station_id": "US000000001", "latitude": 39.5, "longitude": -98.5, "elevation": 100.0, "state": "KS",
        "location_description": "TOPEKA", "distance": None, "direction": None,
    }]


def test_distance_and_direction_are_separated_from_description(parse):
    (station,) = parse(station_record(description="TOPEKA 5.2 NNW"))
    assert (station["location_description"], station["distance"], station["direction"]) == ("TOPEKA", 5.2, "NNW")


def test_station_without_a_description_has_no_text(parse):
    assert parse(station_record(description=""))[0]["location_description"] is None


def test_stations_outside_the_united_states_are_excluded(parse):
    assert parse(station_record(station_id="CA000000001")) == []


def test_station_without_a_state_is_excluded(parse):
    assert parse(station_record(state="")) == []


def test_description_drops_separators_and_is_limited_to_100_characters(parse):
    (station,) = parse(station_record(description='A,"B" ' + "C" * 200))
    assert station["location_description"] == "AB " + "C" * 97
