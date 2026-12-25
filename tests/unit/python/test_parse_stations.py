"""Weather station records become rows for the database loader."""

import pytest

from scripts.parse_stations import read_stations


def station_record(station_id="US000000001", state="KS", description="TOPEKA", latitude="39.5000",
                   longitude="-98.5000", elevation="100.0"):
    return f"{station_id:<11} {latitude:>8} {longitude:>9} {elevation:>6} {state:<2} {description}\n"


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


def test_an_unknown_elevation_is_a_missing_value(parse):
    (station,) = parse(station_record(elevation="-999.9"))
    assert station["elevation"] is None


def test_station_without_a_description_has_no_text(parse):
    assert parse(station_record(description=""))[0]["location_description"] is None


def test_stations_outside_the_united_states_are_excluded(parse, caplog):
    assert parse(station_record(station_id="CA000000001", state="")) == []
    assert caplog.messages == []


@pytest.mark.parametrize(
    ("missing", "message"),
    [({"state": ""}, "no state"), ({"latitude": "", "elevation": ""}, "no latitude, elevation")],
)
def test_an_incomplete_station_is_skipped_and_reported(parse, caplog, missing, message):
    stations = parse(station_record(), station_record(station_id="US000000002", **missing))
    assert [station["station_id"] for station in stations] == ["US000000001"]
    assert caplog.messages == [f"Skipped station US000000002 on line 2 of stations.txt: {message}"]


@pytest.mark.parametrize(
    ("invalid", "message"),
    [
        ({"latitude": "north"}, "Invalid latitude 'north' of station US000000001 on line 1 of stations.txt"),
        ({"latitude": "90.5"}, "Invalid latitude '90.5'"),
        ({"longitude": "-180.5"}, "Invalid longitude '-180.5'"),
        ({"elevation": "nan"}, "Invalid elevation 'nan'"),
    ],
)
def test_an_invalid_number_stops_the_load(parse, invalid, message):
    with pytest.raises(ValueError, match=message):
        parse(station_record(**invalid))


def test_description_drops_separators_and_is_limited_to_100_characters(parse):
    (station,) = parse(station_record(description='A,"B" ' + "C" * 200))
    assert station["location_description"] == "AB " + "C" * 97
