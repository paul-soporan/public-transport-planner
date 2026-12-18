"""Focused tests for the domain model."""

from collections.abc import Callable

import pytest

from public_transport_planner.ids import RouteId, StopId, TripId
from public_transport_planner.models import (
    LAST_MINUTE_OF_DAY,
    MAX_STOPS,
    DomainValidationError,
    JourneyLeg,
    JourneyQuery,
    JourneyResult,
    Network,
    Route,
    Stop,
    StopTime,
    Trip,
    format_time_of_day,
    parse_time_of_day,
)

type InvalidFactory = Callable[[], object]


def default_stops() -> tuple[Stop, ...]:
    return (
        Stop(StopId("S1"), "Central"),
        Stop(StopId("S2"), "Market"),
        Stop(StopId("S3"), "University"),
    )


def default_route() -> Route:
    return Route(RouteId("R1"), "Line 1", (StopId("S1"), StopId("S2"), StopId("S3")))


def default_trip() -> Trip:
    return Trip(
        TripId("T1"),
        RouteId("R1"),
        (
            StopTime(StopId("S1"), 480, 480),
            StopTime(StopId("S2"), 490, 492),
            StopTime(StopId("S3"), 500, 500),
        ),
    )


def default_network() -> Network:
    return Network(default_stops(), (default_route(),), (default_trip(),))


def direct_leg(
    trip_id: str = "T1",
    departure: int = 480,
    arrival: int = 500,
) -> JourneyLeg:
    return JourneyLeg(
        trip_id=TripId(trip_id),
        route_id=RouteId("R1"),
        board_stop_id=StopId("S1"),
        alight_stop_id=StopId("S3"),
        departure=departure,
        arrival=arrival,
    )


def transfer_result(query_id: str = "Q1") -> JourneyResult:
    return JourneyResult.from_legs(
        query_id,
        (
            JourneyLeg(
                TripId("T1"), RouteId("R1"), StopId("S1"), StopId("S2"), 480, 490
            ),
            JourneyLeg(
                TripId("T2"), RouteId("R1"), StopId("S2"), StopId("S3"), 500, 510
            ),
        ),
    )


@pytest.fixture
def iteration_network() -> Network:
    stops = (
        Stop(StopId("S1"), "Central"),
        Stop(StopId("S2"), "Market"),
        Stop(StopId("S3"), "University"),
    )
    route = Route(RouteId("R1"), "Line 1", (StopId("S1"), StopId("S2")))
    trips = (
        Trip(
            TripId("T_LATE"),
            RouteId("R1"),
            (StopTime(StopId("S1"), 490, 490), StopTime(StopId("S2"), 500, 500)),
        ),
        Trip(
            TripId("T_EARLY"),
            RouteId("R1"),
            (StopTime(StopId("S1"), 480, 480), StopTime(StopId("S2"), 490, 490)),
        ),
        Trip(
            TripId("T_TIE"),
            RouteId("R1"),
            (StopTime(StopId("S1"), 490, 490), StopTime(StopId("S2"), 505, 505)),
        ),
    )
    return Network(stops, (route,), trips)


def test_parse_boundaries_and_format_round_trip() -> None:
    assert parse_time_of_day("00:00") == 0
    assert parse_time_of_day("23:59") == LAST_MINUTE_OF_DAY
    assert format_time_of_day(0) == "00:00"
    assert format_time_of_day(LAST_MINUTE_OF_DAY) == "23:59"
    assert parse_time_of_day(format_time_of_day(492)) == 492


@pytest.mark.parametrize(
    "text",
    [
        "24:00",
        "23:60",
        "8:05",
        "08:5",
        "08:00:00",
        " 08:00",
        "08:00 ",
        "08-00",
        "",
    ],
)
def test_rejects_non_strict_or_out_of_day_times(text: str) -> None:
    with pytest.raises(DomainValidationError):
        parse_time_of_day(text)


def test_parse_rejects_non_string() -> None:
    with pytest.raises(DomainValidationError):
        parse_time_of_day(480)


@pytest.mark.parametrize("minutes", [-1, 24 * 60])
def test_format_rejects_out_of_range_minutes(minutes: int) -> None:
    with pytest.raises(DomainValidationError):
        format_time_of_day(minutes)


def test_stop_without_override_uses_default_buffer() -> None:
    stop = Stop(StopId("S1"), "Central")
    assert stop.transfer_buffer_minutes is None
    assert stop.effective_transfer_buffer() == 0
    assert stop.effective_transfer_buffer(3) == 3


def test_stop_override_wins_over_default() -> None:
    stop = Stop(StopId("S2"), "Market", 7)
    assert stop.effective_transfer_buffer(3) == 7


def test_stop_with_transfer_buffer_returns_validated_copy() -> None:
    original = Stop(StopId("S2"), "Market")
    updated = original.with_transfer_buffer(7)

    assert original.transfer_buffer_minutes is None
    assert updated.stop_id == original.stop_id
    assert updated.name == original.name
    assert updated.transfer_buffer_minutes == 7
    assert (
        Stop(StopId("S2"), "Market", 4).with_transfer_buffer(0).transfer_buffer_minutes
        == 0
    )
    with pytest.raises(DomainValidationError):
        original.with_transfer_buffer(-1)
    assert original.transfer_buffer_minutes is None


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(lambda: Stop(StopId(""), "Central"), id="empty-id"),
        pytest.param(lambda: Stop(StopId("S1"), "   "), id="blank-name"),
        pytest.param(lambda: Stop(StopId("S1"), "Central", -1), id="negative-buffer"),
        pytest.param(lambda: Stop(StopId("S1"), "Central", True), id="boolean-buffer"),
        pytest.param(
            lambda: Stop(StopId("S1"), "Central").effective_transfer_buffer(-1),
            id="negative-default-buffer",
        ),
        pytest.param(
            lambda: Stop(123, "Central"),  # type: ignore[arg-type]
            id="non-string-id",
        ),
    ],
)
def test_rejects_invalid_stop_fields(build: InvalidFactory) -> None:
    with pytest.raises(DomainValidationError):
        build()


def test_route_preserves_order_and_reports_direction() -> None:
    route = default_route()
    assert route.stop_ids == ("S1", "S2", "S3")
    assert route.index_of(StopId("S2")) == 1
    assert route.index_of(StopId("S9")) is None
    assert route.serves(StopId("S3"))
    assert route.serves_between(StopId("S1"), StopId("S3"))
    assert not route.serves_between(StopId("S3"), StopId("S1"))
    assert not route.serves_between(StopId("S1"), StopId("S9"))


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(
            lambda: Route(RouteId("R1"), "Line 1", (StopId("S1"),)),
            id="single-stop",
        ),
        pytest.param(
            lambda: Route(RouteId("R1"), "Line 1", (StopId("S1"), StopId("S1"))),
            id="repeated-stop",
        ),
        pytest.param(
            lambda: Route(RouteId("R1"), "Line 1", (StopId("S1"), StopId(""))),
            id="invalid-stop-id",
        ),
        pytest.param(
            lambda: Route(RouteId(""), "Line 1", (StopId("S1"), StopId("S2"))),
            id="empty-route-id",
        ),
        pytest.param(
            lambda: Route("R1", "Line 1", "S1S2"),  # type: ignore[arg-type]
            id="string-stop-ids",
        ),
        pytest.param(
            lambda: Route("R1", "Line 1", 123),  # type: ignore[arg-type]
            id="non-iterable-stop-ids",
        ),
    ],
)
def test_rejects_short_duplicate_or_empty_route(build: InvalidFactory) -> None:
    with pytest.raises(DomainValidationError):
        build()


def test_accepts_same_day_boundaries_and_zero_dwell() -> None:
    assert StopTime(StopId("S1"), 0, 0).dwell_minutes == 0
    last_stop_time = StopTime(StopId("S1"), LAST_MINUTE_OF_DAY, LAST_MINUTE_OF_DAY)
    assert last_stop_time.dwell_minutes == 0


def test_builds_from_hhmm() -> None:
    stop_time = StopTime.from_hhmm(StopId("S1"), "08:00", "08:05")
    assert stop_time.arrival == 480
    assert stop_time.departure == 485
    assert stop_time.dwell_minutes == 5


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(
            lambda: StopTime(StopId("S1"), 10, 9),
            id="reversed-times",
        ),
        pytest.param(
            lambda: StopTime(StopId("S1"), -1, 0),
            id="negative-arrival",
        ),
        pytest.param(
            lambda: StopTime(StopId("S1"), 0, 24 * 60),
            id="out-of-day-departure",
        ),
        pytest.param(
            lambda: StopTime(StopId("S1"), True, 0),
            id="boolean-arrival",
        ),
        pytest.param(
            lambda: StopTime(StopId(""), 0, 0),
            id="empty-stop-id",
        ),
    ],
)
def test_rejects_reversed_or_out_of_day_times(build: InvalidFactory) -> None:
    with pytest.raises(DomainValidationError):
        build()


def test_trip_behaviour_and_deterministic_stop_order() -> None:
    trip = default_trip()
    route = default_route()
    assert trip.stop_ids == ("S1", "S2", "S3")
    assert trip.first_departure == 480
    assert trip.last_arrival == 500
    assert trip.departure_at(StopId("S2")) == 492
    assert trip.arrival_at(StopId("S2")) == 490
    assert trip.departure_at(StopId("S9")) is None
    assert trip.serves_between(StopId("S1"), StopId("S2"))
    assert not trip.serves_between(StopId("S2"), StopId("S1"))
    assert trip.follows_route(route)


def test_allows_zero_travel_and_dwell_times() -> None:
    trip = Trip(
        TripId("T1"),
        RouteId("R1"),
        (
            StopTime(StopId("S1"), 480, 480),
            StopTime(StopId("S2"), 480, 480),
        ),
    )
    assert trip.last_arrival == 480


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(
            lambda: Trip(
                TripId("T1"),
                RouteId("R1"),
                (StopTime(StopId("S1"), 480, 480),),
            ),
            id="fewer-than-two-stops",
        ),
        pytest.param(
            lambda: Trip(
                TripId("T1"),
                RouteId("R1"),
                (
                    StopTime(StopId("S1"), 480, 480),
                    StopTime(StopId("S1"), 490, 490),
                ),
            ),
            id="repeated-stop",
        ),
        pytest.param(
            lambda: Trip(
                TripId("T1"),
                RouteId("R1"),
                (
                    StopTime(StopId("S1"), 480, 490),
                    StopTime(StopId("S2"), 485, 495),
                ),
            ),
            id="non-chronological",
        ),
        pytest.param(
            lambda: Trip("T1", "R1", ("not a stop time",)),  # type: ignore[arg-type]
            id="non-stop-time-item",
        ),
    ],
)
def test_rejects_too_few_duplicate_or_non_chronological_stop_times(
    build: InvalidFactory,
) -> None:
    with pytest.raises(DomainValidationError):
        build()


def test_valid_network_sorts_records_but_preserves_route_order() -> None:
    stops = (
        Stop(StopId("S3"), "University"),
        Stop(StopId("S1"), "Central"),
        Stop(StopId("S2"), "Market", 5),
    )
    routes = (
        Route(RouteId("R2"), "Line 2", (StopId("S2"), StopId("S3"))),
        Route(RouteId("R1"), "Line 1", (StopId("S1"), StopId("S2"))),
    )
    trips = (
        Trip(
            TripId("T2"),
            RouteId("R2"),
            (StopTime(StopId("S2"), 520, 520), StopTime(StopId("S3"), 530, 530)),
        ),
        Trip(
            TripId("T1"),
            RouteId("R1"),
            (StopTime(StopId("S1"), 480, 480), StopTime(StopId("S2"), 490, 490)),
        ),
    )

    network = Network(stops, routes, trips, default_transfer_buffer_minutes=2)

    assert [stop.stop_id for stop in network.stops] == ["S1", "S2", "S3"]
    assert [route.route_id for route in network.routes] == ["R1", "R2"]
    assert [trip.trip_id for trip in network.trips] == ["T1", "T2"]
    assert network.get_route(RouteId("R2")).stop_ids == ("S2", "S3")
    assert network.get_trip(TripId("T1")).stop_ids == ("S1", "S2")
    assert network.stops_for_route(RouteId("R2")) == (stops[2], stops[0])
    assert [trip.trip_id for trip in network.trips_for_route(RouteId("R1"))] == ["T1"]
    assert network.route_for_trip(network.get_trip(TripId("T2"))).route_id == "R2"
    assert network.transfer_buffer_at(StopId("S1")) == 2
    assert network.transfer_buffer_at(StopId("S2")) == 5


def test_network_with_stop_returns_updated_copy_preserving_other_data() -> None:
    original = Network(
        default_stops(),
        (default_route(),),
        (default_trip(),),
        default_transfer_buffer_minutes=2,
    )
    updated_stop = original.get_stop(StopId("S2")).with_transfer_buffer(5)
    updated = original.with_stop(updated_stop)

    assert updated is not original
    assert updated.get_stop(StopId("S2")) == updated_stop
    assert updated.get_stop(StopId("S1")) == original.get_stop(StopId("S1"))
    assert tuple(stop.stop_id for stop in updated.stops) == ("S1", "S2", "S3")
    assert updated.routes == original.routes
    assert updated.trips == original.trips
    assert updated.default_transfer_buffer_minutes == 2
    assert updated.transfer_buffer_at(StopId("S1")) == 2
    assert updated.transfer_buffer_at(StopId("S2")) == 5
    assert original.get_stop(StopId("S2")).transfer_buffer_minutes is None


def test_network_with_stop_rejects_unknown_stop() -> None:
    with pytest.raises(DomainValidationError):
        default_network().with_stop(Stop(StopId("S9"), "Unknown"))


@pytest.mark.parametrize("updated_stop", [object(), "S1"])
def test_network_with_stop_rejects_non_stop(updated_stop: object) -> None:
    with pytest.raises(DomainValidationError):
        default_network().with_stop(updated_stop)  # type: ignore[arg-type]


def test_rejects_more_than_twenty_distinct_stops() -> None:
    twenty_stops = tuple(
        Stop(StopId(f"S{index:02d}"), f"Stop {index}") for index in range(MAX_STOPS)
    )
    network = Network(twenty_stops, (), ())
    assert len(network.stops) == MAX_STOPS

    too_many_stops = (*twenty_stops, Stop(StopId("S20"), "Stop 20"))
    with pytest.raises(DomainValidationError):
        Network(too_many_stops, (), ())


def test_rejects_duplicate_stop_id() -> None:
    stops = (Stop(StopId("S1"), "Central"), Stop(StopId("S1"), "Other"))
    with pytest.raises(DomainValidationError):
        Network(stops, (), ())


def test_rejects_duplicate_route_id() -> None:
    stops = (Stop(StopId("S1"), "Central"), Stop(StopId("S2"), "Market"))
    route = Route(RouteId("R1"), "Line 1", (StopId("S1"), StopId("S2")))
    with pytest.raises(DomainValidationError):
        Network(stops, (route, route), ())


def test_rejects_duplicate_trip_id() -> None:
    stops = (Stop(StopId("S1"), "Central"), Stop(StopId("S2"), "Market"))
    route = Route(RouteId("R1"), "Line 1", (StopId("S1"), StopId("S2")))
    trip = Trip(
        TripId("T1"),
        RouteId("R1"),
        (StopTime(StopId("S1"), 480, 480), StopTime(StopId("S2"), 490, 490)),
    )
    with pytest.raises(DomainValidationError):
        Network(stops, (route,), (trip, trip))


def test_rejects_route_with_unknown_stop() -> None:
    stops = (Stop(StopId("S1"), "Central"), Stop(StopId("S2"), "Market"))
    with pytest.raises(DomainValidationError):
        Network(
            stops,
            (Route(RouteId("R1"), "Line 1", (StopId("S1"), StopId("S9"))),),
            (),
        )


def test_rejects_trip_with_unknown_route() -> None:
    stops = (Stop(StopId("S1"), "Central"), Stop(StopId("S2"), "Market"))
    route = Route(RouteId("R1"), "Line 1", (StopId("S1"), StopId("S2")))
    trip_with_unknown_route = Trip(
        TripId("T1"),
        RouteId("R9"),
        (StopTime(StopId("S1"), 480, 480), StopTime(StopId("S2"), 490, 490)),
    )
    with pytest.raises(DomainValidationError):
        Network(stops, (route,), (trip_with_unknown_route,))


def test_rejects_trip_with_unknown_stop() -> None:
    stops = (Stop(StopId("S1"), "Central"), Stop(StopId("S2"), "Market"))
    route = Route(RouteId("R1"), "Line 1", (StopId("S1"), StopId("S2")))
    trip_with_unknown_stop = Trip(
        TripId("T1"),
        RouteId("R1"),
        (StopTime(StopId("S1"), 480, 480), StopTime(StopId("S9"), 490, 490)),
    )
    with pytest.raises(DomainValidationError):
        Network(stops, (route,), (trip_with_unknown_stop,))


def test_rejects_trip_stop_order_that_differs_from_route() -> None:
    stops = (
        Stop(StopId("S1"), "Central"),
        Stop(StopId("S2"), "Market"),
        Stop(StopId("S3"), "University"),
    )
    route = Route(RouteId("R1"), "Line 1", (StopId("S1"), StopId("S2")))
    reversed_trip = Trip(
        TripId("T1"),
        RouteId("R1"),
        (StopTime(StopId("S2"), 480, 480), StopTime(StopId("S1"), 490, 490)),
    )
    with pytest.raises(DomainValidationError):
        Network(stops, (route,), (reversed_trip,))


def test_rejects_trip_with_stop_not_on_route() -> None:
    stops = (
        Stop(StopId("S1"), "Central"),
        Stop(StopId("S2"), "Market"),
        Stop(StopId("S3"), "University"),
    )
    route = Route(RouteId("R1"), "Line 1", (StopId("S1"), StopId("S2")))
    extra_stop_trip = Trip(
        TripId("T1"),
        RouteId("R1"),
        (
            StopTime(StopId("S1"), 480, 480),
            StopTime(StopId("S2"), 490, 490),
            StopTime(StopId("S3"), 500, 500),
        ),
    )
    with pytest.raises(DomainValidationError):
        Network(stops, (route,), (extra_stop_trip,))


def test_rejects_negative_default_transfer_buffer() -> None:
    with pytest.raises(DomainValidationError):
        Network(default_stops(), (default_route(),), (default_trip(),), -1)


def test_lookup_returns_matching_records_and_none_when_missing() -> None:
    network = default_network()
    assert network.get_stop(StopId("S1")).name == "Central"
    assert network.find_stop(StopId("S9")) is None
    assert network.get_route(RouteId("R1")).name == "Line 1"
    assert network.find_route(RouteId("R9")) is None
    assert network.get_trip(TripId("T1")).route_id == "R1"
    assert network.find_trip(TripId("T9")) is None


@pytest.mark.parametrize(
    "lookup",
    [
        pytest.param(lambda network: network.get_stop(StopId("S9")), id="stop"),
        pytest.param(lambda network: network.get_route(RouteId("R9")), id="route"),
        pytest.param(lambda network: network.get_trip(TripId("T9")), id="trip"),
        pytest.param(
            lambda network: network.transfer_buffer_at(StopId("S9")),
            id="transfer-buffer",
        ),
    ],
)
def test_getters_raise_for_unknown_ids(
    lookup: Callable[[Network], object],
) -> None:
    with pytest.raises(DomainValidationError):
        lookup(default_network())


def test_validate_query_accepts_known_stops_and_returns_query() -> None:
    network = default_network()
    valid_query = JourneyQuery("Q1", StopId("S1"), StopId("S3"), 480)
    assert network.validate_query(valid_query) is valid_query


@pytest.mark.parametrize(
    "query",
    [
        pytest.param(
            JourneyQuery("Q2", StopId("S9"), StopId("S3"), 480),
            id="unknown-origin",
        ),
        pytest.param(
            JourneyQuery("Q3", StopId("S1"), StopId("S9"), 480),
            id="unknown-destination",
        ),
        pytest.param("not a query", id="non-query"),
    ],
)
def test_validate_query_rejects_invalid_queries(query: object) -> None:
    with pytest.raises(DomainValidationError):
        default_network().validate_query(query)  # type: ignore[arg-type]


def test_iter_trips_from_orders_by_departure_then_trip_id(
    iteration_network: Network,
) -> None:
    trips = list(iteration_network.iter_trips_from(StopId("S1")))

    assert [trip.trip_id for trip in trips] == ["T_EARLY", "T_LATE", "T_TIE"]
    assert [trip.departure_at(StopId("S1")) for trip in trips] == [480, 490, 490]


def test_iter_trips_from_known_stop_without_trips_is_empty(
    iteration_network: Network,
) -> None:
    assert list(iteration_network.iter_trips_from(StopId("S3"))) == []


def test_iter_trips_from_unknown_stop_is_rejected(
    iteration_network: Network,
) -> None:
    with pytest.raises(DomainValidationError):
        list(iteration_network.iter_trips_from(StopId("S9")))


def test_accepts_same_day_boundaries() -> None:
    first = JourneyQuery("Q1", StopId("S1"), StopId("S3"), 0)
    last = JourneyQuery("Q2", StopId("S1"), StopId("S3"), LAST_MINUTE_OF_DAY)
    assert first.requested_departure_text == "00:00"
    assert last.requested_departure_text == "23:59"


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(
            lambda: JourneyQuery("", StopId("S1"), StopId("S3"), 480),
            id="empty-query-id",
        ),
        pytest.param(
            lambda: JourneyQuery("Q1", StopId(" "), StopId("S3"), 480),
            id="blank-origin",
        ),
        pytest.param(
            lambda: JourneyQuery("Q1", StopId("S1"), StopId(""), 480),
            id="empty-destination",
        ),
        pytest.param(
            lambda: JourneyQuery("Q1", StopId("S1"), StopId("S3"), -1),
            id="negative-departure",
        ),
        pytest.param(
            lambda: JourneyQuery("Q1", StopId("S1"), StopId("S3"), 24 * 60),
            id="out-of-day-departure",
        ),
    ],
)
def test_rejects_invalid_query_fields(build: InvalidFactory) -> None:
    with pytest.raises(DomainValidationError):
        build()


def test_valid_leg_behaviour_and_same_day_boundaries() -> None:
    leg = direct_leg(departure=0, arrival=0)
    assert leg.duration_minutes == 0
    assert (
        JourneyLeg(
            TripId("T1"),
            RouteId("R1"),
            StopId("S1"),
            StopId("S2"),
            0,
            LAST_MINUTE_OF_DAY,
        ).duration_minutes
        == LAST_MINUTE_OF_DAY
    )


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(
            lambda: JourneyLeg(
                TripId("T1"), RouteId("R1"), StopId("S1"), StopId("S1"), 480, 490
            ),
            id="same-board-and-alight-stop",
        ),
        pytest.param(
            lambda: JourneyLeg(
                TripId("T1"), RouteId("R1"), StopId("S1"), StopId("S3"), 500, 490
            ),
            id="arrival-before-departure",
        ),
        pytest.param(
            lambda: JourneyLeg(
                TripId("T1"), RouteId("R1"), StopId("S1"), StopId("S3"), -1, 490
            ),
            id="negative-departure",
        ),
        pytest.param(
            lambda: JourneyLeg(
                TripId(""), RouteId("R1"), StopId("S1"), StopId("S3"), 480, 490
            ),
            id="empty-trip-id",
        ),
    ],
)
def test_rejects_invalid_leg_data(build: InvalidFactory) -> None:
    with pytest.raises(DomainValidationError):
        build()


def test_direct_result_reports_journey_values() -> None:
    result = JourneyResult.from_legs("Q1", (direct_leg(),))
    assert result.found
    assert not result.is_no_journey
    assert result.transfer_count == 0
    assert result.departure == 480
    assert result.arrival == 500
    assert result.trip_ids == ("T1",)
    assert result.selection_key == (500, 0, 480, ("T1",))


def test_explicit_no_journey_result() -> None:
    result = JourneyResult.no_journey("Q1", "no service after 08:00")
    assert not result.found
    assert result.is_no_journey
    assert result.query_id == "Q1"
    assert result.transfer_count == 0
    assert result.departure is None
    assert result.arrival is None
    assert result.selection_key is None
    assert result.reason is not None
    assert "no service" in result.reason
    assert "08:00" in result.reason


def test_accepts_valid_one_transfer_result() -> None:
    result = transfer_result()
    assert result.found
    assert result.transfer_count == 1
    assert result.departure == 480
    assert result.arrival == 510
    assert result.trip_ids == ("T1", "T2")
    assert result.selection_key == (510, 1, 480, ("T1", "T2"))


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(lambda: JourneyResult("Q1"), id="missing-legs"),
        pytest.param(
            lambda: JourneyResult("Q1", (direct_leg(),), "unexpected reason"),
            id="no-journey-with-reason",
        ),
        pytest.param(
            lambda: JourneyResult.from_legs(
                "Q1",
                (
                    direct_leg("T1"),
                    direct_leg("T2"),
                    direct_leg("T3"),
                ),
            ),
            id="three-legs",
        ),
    ],
)
def test_rejects_invalid_result_shapes(build: InvalidFactory) -> None:
    with pytest.raises(DomainValidationError):
        build()


@pytest.mark.parametrize(
    "legs",
    [
        pytest.param(
            (
                JourneyLeg(
                    TripId("T1"),
                    RouteId("R1"),
                    StopId("S1"),
                    StopId("S2"),
                    480,
                    490,
                ),
                JourneyLeg(
                    TripId("T2"),
                    RouteId("R1"),
                    StopId("S3"),
                    StopId("S4"),
                    500,
                    510,
                ),
            ),
            id="disjoint-stops",
        ),
        pytest.param(
            (
                JourneyLeg(
                    TripId("T1"),
                    RouteId("R1"),
                    StopId("S1"),
                    StopId("S2"),
                    480,
                    500,
                ),
                JourneyLeg(
                    TripId("T2"),
                    RouteId("R1"),
                    StopId("S2"),
                    StopId("S3"),
                    499,
                    510,
                ),
            ),
            id="second-leg-departs-too-early",
        ),
        pytest.param(
            (
                JourneyLeg(
                    TripId("T1"),
                    RouteId("R1"),
                    StopId("S1"),
                    StopId("S2"),
                    480,
                    490,
                ),
                JourneyLeg(
                    TripId("T1"),
                    RouteId("R1"),
                    StopId("S2"),
                    StopId("S3"),
                    500,
                    510,
                ),
            ),
            id="same-trip-on-both-legs",
        ),
        pytest.param(
            (
                JourneyLeg(
                    TripId("T1"),
                    RouteId("R1"),
                    StopId("S1"),
                    StopId("S2"),
                    480,
                    490,
                ),
                JourneyLeg(
                    TripId("T2"),
                    RouteId("R1"),
                    StopId("S2"),
                    StopId("S1"),
                    500,
                    510,
                ),
            ),
            id="return-to-origin",
        ),
    ],
)
def test_rejects_invalid_transfer_connection(
    legs: tuple[JourneyLeg, JourneyLeg],
) -> None:
    with pytest.raises(DomainValidationError):
        JourneyResult.from_legs("Q1", legs)


def test_selection_key_uses_arrival_then_documented_tie_breaks() -> None:
    direct = JourneyResult.from_legs("Q1", (direct_leg("T9", 480, 510),))
    transfer = transfer_result()

    direct_key = direct.selection_key
    transfer_key = transfer.selection_key
    assert direct.arrival == transfer.arrival
    assert direct_key is not None
    assert transfer_key is not None
    assert direct_key < transfer_key

    early_departure = JourneyResult.from_legs("Q1", (direct_leg("T9", 470, 510),))
    late_departure = JourneyResult.from_legs("Q1", (direct_leg("T9", 480, 510),))
    early_departure_key = early_departure.selection_key
    late_departure_key = late_departure.selection_key
    assert early_departure_key is not None
    assert late_departure_key is not None
    assert early_departure_key < late_departure_key

    early_trip_id = JourneyResult.from_legs("Q1", (direct_leg("T1", 480, 510),))
    late_trip_id = JourneyResult.from_legs("Q1", (direct_leg("T2", 480, 510),))
    early_trip_id_key = early_trip_id.selection_key
    late_trip_id_key = late_trip_id.selection_key
    assert early_trip_id_key is not None
    assert late_trip_id_key is not None
    assert early_trip_id_key < late_trip_id_key
