"""Focused tests for JSON timetable loading, saving and validation."""

import json
from pathlib import Path
from typing import Any

import pytest

from public_transport_planner.ids import StopId, TripId
from public_transport_planner.models import MAX_STOPS, DomainValidationError, Network
from public_transport_planner.timetable_io import (
    TimetableValidationError,
    load_network,
    network_from_dict,
    network_to_dict,
    save_network,
)


def minimal_payload() -> dict[str, Any]:
    """Return a small valid document that tests can mutate."""
    return {
        "transfer_buffer_minutes": 0,
        "stops": [
            {"id": "S1", "name": "Central"},
            {"id": "S2", "name": "Market"},
        ],
        "routes": [
            {"id": "R1", "name": "Line 1", "stop_ids": ["S1", "S2"]},
        ],
        "trips": [
            {
                "id": "T1",
                "route_id": "R1",
                "stop_times": [
                    {
                        "stop_id": "S1",
                        "arrival": "08:00",
                        "departure": "08:00",
                    },
                    {
                        "stop_id": "S2",
                        "arrival": "08:10",
                        "departure": "08:10",
                    },
                ],
            }
        ],
    }


def assert_invalid(
    payload: object,
    *,
    expected_path: str | None = None,
    match: str | None = None,
) -> None:
    with pytest.raises(TimetableValidationError, match=match) as raised:
        network_from_dict(payload, source="inline.json")
    error = raised.value
    assert error.source == "inline.json"
    if expected_path is not None:
        assert error.path == expected_path


def test_sample_loads_expected_structure(sample_network: Network) -> None:
    assert [stop.stop_id for stop in sample_network.stops] == [
        "S1",
        "S2",
        "S3",
        "S4",
        "S5",
        "S6",
        "S7",
    ]
    assert [route.route_id for route in sample_network.routes] == ["R1", "R2", "R3"]
    assert [trip.trip_id for trip in sample_network.trips] == [
        "T1",
        "T2",
        "T3",
        "T4",
        "T5",
        "T6",
    ]
    assert sample_network.default_transfer_buffer_minutes == 0
    assert sample_network.get_stop(StopId("S1")).transfer_buffer_minutes is None
    assert sample_network.get_stop(StopId("S3")).transfer_buffer_minutes == 3
    assert sample_network.get_trip(TripId("T1")).departure_at(StopId("S1")) == 8 * 60
    assert sample_network.get_trip(TripId("T1")).arrival_at(StopId("S3")) == 8 * 60 + 20


def test_sample_supports_direct_transfer_and_no_service_cases(
    sample_network: Network,
) -> None:
    assert any(
        trip.serves_between(StopId("S1"), StopId("S3")) for trip in sample_network.trips
    )
    assert any(
        trip.serves_between(StopId("S1"), StopId("S5")) for trip in sample_network.trips
    )

    first = sample_network.get_trip(TripId("T1"))
    second = sample_network.get_trip(TripId("T5"))
    first_arrival = first.arrival_at(StopId("S3"))
    second_departure = second.departure_at(StopId("S3"))
    assert first_arrival is not None
    assert second_departure is not None
    assert second_departure >= (
        first_arrival + sample_network.transfer_buffer_at(StopId("S3"))
    )
    assert first.serves_between(StopId("S1"), StopId("S3"))
    assert second.serves_between(StopId("S3"), StopId("S7"))

    museum_trips = [trip for trip in sample_network.trips if trip.serves(StopId("S7"))]
    assert museum_trips
    for trip in museum_trips:
        assert trip.stop_ids[-1] == "S7"
    assert not any(
        trip.serves_between(StopId("S7"), StopId("S1")) for trip in sample_network.trips
    )


def test_load_save_load_preserves_domain_values(
    sample_network: Network,
    tmp_path: Path,
) -> None:
    saved_path = tmp_path / "network.json"
    save_network(sample_network, saved_path)
    reloaded = load_network(saved_path)

    assert (
        reloaded.default_transfer_buffer_minutes
        == sample_network.default_transfer_buffer_minutes
    )
    assert reloaded.stops == sample_network.stops
    assert reloaded.routes == sample_network.routes
    assert reloaded.trips == sample_network.trips
    assert reloaded == sample_network


def test_saved_json_is_stable_and_readable(
    sample_network: Network,
    tmp_path: Path,
) -> None:
    first_path = tmp_path / "first.json"
    second_path = tmp_path / "second.json"
    save_network(sample_network, first_path)
    save_network(load_network(first_path), second_path)

    first_text = first_path.read_text(encoding="utf-8")
    second_text = second_path.read_text(encoding="utf-8")

    assert first_text == second_text
    assert first_text.endswith("\n")

    document = json.loads(first_text)
    assert list(document) == [
        "transfer_buffer_minutes",
        "stops",
        "routes",
        "trips",
    ]
    assert "transfer_buffer_minutes" not in document["stops"][0]
    assert document["stops"][2]["transfer_buffer_minutes"] == 3
    assert document["trips"][0]["stop_times"][0] == {
        "stop_id": "S1",
        "arrival": "08:00",
        "departure": "08:00",
    }


def test_network_to_dict_omits_absent_optional_override(
    sample_network: Network,
) -> None:
    document: Any = network_to_dict(sample_network)

    stops = document["stops"]
    assert isinstance(stops, list)
    assert "transfer_buffer_minutes" not in stops[0]
    assert stops[2]["transfer_buffer_minutes"] == 3


def test_invalid_json_syntax_reports_source(tmp_path: Path) -> None:
    broken_path = tmp_path / "broken.json"
    broken_path.write_text("{not json", encoding="utf-8")

    with pytest.raises(TimetableValidationError, match="invalid JSON") as raised:
        load_network(broken_path)

    error = raised.value
    assert error.source == str(broken_path)
    assert error.path is None


def test_non_utf8_file_reports_source(tmp_path: Path) -> None:
    bad_path = tmp_path / "bad.json"
    bad_path.write_bytes(b"\xff\xfe\x00")

    with pytest.raises(TimetableValidationError, match="not valid UTF-8") as raised:
        load_network(bad_path)

    assert raised.value.source == str(bad_path)
    assert raised.value.path is None


def test_unreadable_path_reports_source(tmp_path: Path) -> None:
    with pytest.raises(TimetableValidationError, match="could not read file") as raised:
        load_network(tmp_path)

    assert raised.value.source == str(tmp_path)
    assert raised.value.path is None


def test_missing_file_reports_source(tmp_path: Path) -> None:
    missing_path = tmp_path / "missing.json"

    with pytest.raises(TimetableValidationError, match="file not found") as raised:
        load_network(missing_path)

    assert raised.value.source == str(missing_path)


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param([], id="array-root"),
        pytest.param({}, id="empty-object"),
        pytest.param(
            {"stops": {}, "routes": [], "trips": []},
            id="stops-object",
        ),
        pytest.param(
            {"stops": [], "routes": "not an array", "trips": []},
            id="routes-string",
        ),
        pytest.param(
            {"stops": [], "routes": [], "trips": None},
            id="trips-null",
        ),
    ],
)
def test_rejects_invalid_root_and_array_shapes(payload: object) -> None:
    assert_invalid(payload)


def test_rejects_unknown_root_field() -> None:
    payload = minimal_payload()
    payload["extra"] = 1
    assert_invalid(payload, expected_path="$")


def test_rejects_missing_stop_field() -> None:
    payload = minimal_payload()
    del payload["stops"][0]["name"]
    assert_invalid(payload, expected_path="stops[0]")


def test_rejects_unknown_stop_field() -> None:
    payload = minimal_payload()
    payload["stops"][0]["colour"] = "red"
    assert_invalid(payload, expected_path="stops[0]")


def test_rejects_unknown_stop_time_field() -> None:
    payload = minimal_payload()
    payload["trips"][0]["stop_times"][1]["seconds"] = 0
    assert_invalid(
        payload,
        expected_path="trips[0].stop_times[1]",
    )


def test_rejects_invalid_time_with_json_path() -> None:
    payload = minimal_payload()
    payload["trips"][0]["stop_times"][1]["arrival"] = "8:10"
    assert_invalid(
        payload,
        expected_path="trips[0].stop_times[1].arrival",
        match="HH:MM",
    )


def test_rejects_boolean_transfer_buffer() -> None:
    payload = minimal_payload()
    payload["stops"][0]["transfer_buffer_minutes"] = True
    assert_invalid(
        payload,
        expected_path="stops[0].transfer_buffer_minutes",
    )


def test_rejects_negative_default_transfer_buffer() -> None:
    payload = minimal_payload()
    payload["transfer_buffer_minutes"] = -1
    assert_invalid(
        payload,
        expected_path="$.transfer_buffer_minutes",
    )


def test_rejects_non_string_stop_name() -> None:
    payload = minimal_payload()
    payload["stops"][0]["name"] = 123
    assert_invalid(payload, expected_path="stops[0].name")


def test_rejects_blank_stop_id() -> None:
    payload = minimal_payload()
    payload["stops"][0]["id"] = "   "
    assert_invalid(payload, expected_path="stops[0].id")


def test_rejects_short_route_stop_ids() -> None:
    payload = minimal_payload()
    payload["routes"][0]["stop_ids"] = ["S1"]
    assert_invalid(
        payload,
        expected_path="routes[0].stop_ids",
        match="at least two",
    )


def test_rejects_repeating_route_stop_ids() -> None:
    payload = minimal_payload()
    payload["routes"][0]["stop_ids"] = ["S1", "S1"]
    assert_invalid(
        payload,
        expected_path="routes[0].stop_ids[1]",
        match="repeats stop",
    )


def test_rejects_short_trip_stop_times() -> None:
    payload = minimal_payload()
    payload["trips"][0]["stop_times"] = payload["trips"][0]["stop_times"][:1]
    assert_invalid(
        payload,
        expected_path="trips[0].stop_times",
        match="at least two",
    )


def test_rejects_repeating_trip_stop_ids() -> None:
    payload = minimal_payload()
    payload["trips"][0]["stop_times"][1]["stop_id"] = "S1"
    assert_invalid(
        payload,
        expected_path="trips[0].stop_times[1].stop_id",
        match="repeats stop",
    )


@pytest.mark.parametrize(
    ("target", "expected_path"),
    [
        pytest.param(
            "public_transport_planner.timetable_io.Stop",
            "stops[0]",
            id="stop",
        ),
        pytest.param(
            "public_transport_planner.timetable_io.Route",
            "routes[0]",
            id="route",
        ),
        pytest.param(
            "public_transport_planner.timetable_io.Network",
            "$",
            id="network",
        ),
    ],
)
def test_constructor_errors_are_wrapped_with_json_paths(
    target: str,
    expected_path: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raise_domain_error(*args: object, **kwargs: object) -> None:
        raise DomainValidationError("boom")

    monkeypatch.setattr(target, raise_domain_error)
    assert_invalid(
        minimal_payload(),
        expected_path=expected_path,
        match="boom",
    )


def test_network_to_dict_rejects_non_network() -> None:
    with pytest.raises(TypeError):
        network_to_dict(object())  # type: ignore[arg-type]


def test_rejects_duplicate_stop_id() -> None:
    payload = minimal_payload()
    payload["stops"].append({"id": "S1", "name": "Duplicate"})
    assert_invalid(
        payload,
        expected_path="stops[2].id",
        match="duplicate stop id",
    )


def test_rejects_duplicate_route_id() -> None:
    payload = minimal_payload()
    payload["routes"].append(
        {"id": "R1", "name": "Duplicate", "stop_ids": ["S1", "S2"]}
    )
    assert_invalid(
        payload,
        expected_path="routes[1].id",
        match="duplicate route id",
    )


def test_rejects_duplicate_trip_id() -> None:
    payload = minimal_payload()
    duplicate_trip = payload["trips"][0]
    payload["trips"].append(duplicate_trip)
    assert_invalid(
        payload,
        expected_path="trips[1].id",
        match="duplicate trip id",
    )


def test_rejects_route_referencing_unknown_stop() -> None:
    payload = minimal_payload()
    payload["routes"][0]["stop_ids"][1] = "S9"
    assert_invalid(
        payload,
        expected_path="routes[0].stop_ids[1]",
    )


def test_rejects_trip_referencing_unknown_route() -> None:
    payload = minimal_payload()
    payload["trips"][0]["route_id"] = "R9"
    assert_invalid(
        payload,
        expected_path="trips[0].route_id",
    )


def test_rejects_trip_stop_time_referencing_unknown_stop() -> None:
    payload = minimal_payload()
    payload["trips"][0]["stop_times"][1]["stop_id"] = "S9"
    assert_invalid(
        payload,
        expected_path="trips[0].stop_times[1].stop_id",
    )


def test_rejects_trip_stop_order_mismatch() -> None:
    payload = minimal_payload()
    payload["routes"][0]["stop_ids"] = ["S2", "S1"]
    assert_invalid(
        payload,
        expected_path="trips[0].stop_times",
    )


def test_rejects_arrival_before_previous_stop_time() -> None:
    payload = minimal_payload()
    payload["trips"][0]["stop_times"][1]["arrival"] = "07:50"
    assert_invalid(payload, expected_path="trips[0]")


def test_rejects_departure_before_arrival() -> None:
    payload = minimal_payload()
    payload["trips"][0]["stop_times"][1]["departure"] = "08:05"
    assert_invalid(
        payload,
        expected_path="trips[0].stop_times[1]",
    )


def test_rejects_more_than_twenty_stops() -> None:
    payload = {
        "stops": [
            {"id": f"S{index:02d}", "name": f"Stop {index}"}
            for index in range(MAX_STOPS + 1)
        ],
        "routes": [],
        "trips": [],
    }
    assert_invalid(
        payload,
        expected_path="stops",
        match=rf"at most {MAX_STOPS} stops",
    )
