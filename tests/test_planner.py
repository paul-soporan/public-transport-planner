"""Focused tests for direct and one-transfer journey search."""

import pytest

from public_transport_planner.ids import RouteId, StopId, TripId
from public_transport_planner.models import (
    LAST_MINUTE_OF_DAY,
    DomainValidationError,
    JourneyQuery,
    JourneyResult,
    Network,
    Route,
    Stop,
    StopTime,
    Trip,
)
from public_transport_planner.planner import (
    _selection_key,
    find_direct_journey,
    find_direct_journeys,
    find_journey,
    find_journeys,
    find_one_transfer_journeys,
)


def make_trip(
    trip_id: str,
    route_id: str,
    stop_times: tuple[tuple[str, int, int], ...],
) -> Trip:
    """Build a trip from ``(stop_id, arrival, departure)`` tuples."""
    return Trip(
        TripId(trip_id),
        RouteId(route_id),
        tuple(
            StopTime(StopId(stop_id), arrival, departure)
            for stop_id, arrival, departure in stop_times
        ),
    )


def make_network() -> Network:
    """Build a small network with forward, reverse and partial services."""
    stops = (
        Stop(StopId("A"), "Alpha"),
        Stop(StopId("B"), "Bravo"),
        Stop(StopId("C"), "Charlie"),
        Stop(StopId("D"), "Delta"),
    )
    routes = (
        Route(RouteId("R_FORWARD"), "Forward", (StopId("A"), StopId("B"), StopId("C"))),
        Route(RouteId("R_REVERSE"), "Reverse", (StopId("C"), StopId("B"), StopId("A"))),
        Route(RouteId("R_AB"), "A to B", (StopId("A"), StopId("B"))),
        Route(RouteId("R_BC"), "B to C", (StopId("B"), StopId("C"))),
    )
    trips = (
        make_trip(
            "T_EARLY",
            "R_FORWARD",
            (("A", 470, 470), ("B", 475, 476), ("C", 485, 485)),
        ),
        make_trip(
            "T_ON_TIME",
            "R_FORWARD",
            (("A", 480, 480), ("B", 490, 491), ("C", 500, 500)),
        ),
        make_trip(
            "T_LATER",
            "R_FORWARD",
            (("A", 510, 510), ("B", 520, 521), ("C", 530, 530)),
        ),
        make_trip(
            "T_NIGHT",
            "R_FORWARD",
            (("A", 1430, 1430), ("B", 1435, 1436), ("C", 1439, 1439)),
        ),
        make_trip(
            "T_AB",
            "R_AB",
            (("A", 485, 485), ("B", 495, 495)),
        ),
        make_trip(
            "T_BC",
            "R_BC",
            (("B", 485, 485), ("C", 495, 495)),
        ),
        make_trip(
            "T_REVERSE",
            "R_REVERSE",
            (("C", 540, 540), ("B", 550, 551), ("A", 560, 560)),
        ),
    )
    return Network(stops, routes, trips)


def make_transfer_network() -> Network:
    """Build a network with direct, one-transfer and unreachable options."""
    stops = (
        Stop(StopId("A"), "Alpha"),
        Stop(StopId("B"), "Bravo"),
        Stop(StopId("C"), "Charlie"),
        Stop(StopId("D"), "Delta"),
        Stop(StopId("E"), "Echo"),
    )
    routes = (
        Route(RouteId("R_AC"), "A to C", (StopId("A"), StopId("C"))),
        Route(RouteId("R_AE"), "A to E", (StopId("A"), StopId("E"))),
        Route(RouteId("R_AB"), "A to B", (StopId("A"), StopId("B"))),
        Route(RouteId("R_BC"), "B to C", (StopId("B"), StopId("C"))),
        Route(RouteId("R_BD"), "B to D", (StopId("B"), StopId("D"))),
    )
    trips = (
        make_trip(
            "T_DIRECT_AC",
            "R_AC",
            (("A", 480, 480), ("C", 540, 540)),
        ),
        make_trip(
            "T_DIRECT_AE",
            "R_AE",
            (("A", 480, 480), ("E", 510, 510)),
        ),
        make_trip(
            "T_FIRST_AB",
            "R_AB",
            (("A", 480, 480), ("B", 500, 500)),
        ),
        make_trip(
            "T_SECOND_BC",
            "R_BC",
            (("B", 510, 510), ("C", 530, 530)),
        ),
        make_trip(
            "T_SECOND_BD",
            "R_BD",
            (("B", 510, 510), ("D", 530, 530)),
        ),
    )
    return Network(stops, routes, trips)


def make_three_stop_network(trips: tuple[Trip, ...]) -> Network:
    """Build an A/B/C network with direct, first-leg and second-leg routes."""
    stops = (
        Stop(StopId("A"), "Alpha"),
        Stop(StopId("B"), "Bravo"),
        Stop(StopId("C"), "Charlie"),
    )
    routes = (
        Route(RouteId("R_AC"), "A to C", (StopId("A"), StopId("C"))),
        Route(RouteId("R_AB"), "A to B", (StopId("A"), StopId("B"))),
        Route(RouteId("R_BC"), "B to C", (StopId("B"), StopId("C"))),
    )
    return Network(stops, routes, trips)


def make_two_transfer_network() -> Network:
    """Build A -> B -> C -> D services that require two transfers."""
    stops = (
        Stop(StopId("A"), "Alpha"),
        Stop(StopId("B"), "Bravo"),
        Stop(StopId("C"), "Charlie"),
        Stop(StopId("D"), "Delta"),
    )
    routes = (
        Route(RouteId("R_AB"), "A to B", (StopId("A"), StopId("B"))),
        Route(RouteId("R_BC"), "B to C", (StopId("B"), StopId("C"))),
        Route(RouteId("R_CD"), "C to D", (StopId("C"), StopId("D"))),
    )
    trips = (
        make_trip(
            "T_AB",
            "R_AB",
            (("A", 480, 480), ("B", 490, 490)),
        ),
        make_trip(
            "T_BC",
            "R_BC",
            (("B", 500, 500), ("C", 510, 510)),
        ),
        make_trip(
            "T_CD",
            "R_CD",
            (("C", 520, 520), ("D", 530, 530)),
        ),
    )
    return Network(stops, routes, trips)


def make_connection_network(
    *,
    first_departure: int = 480,
    first_arrival: int = 500,
    second_departure: int = 510,
    second_arrival: int | None = None,
    second_destination: str = "C",
    buffer_minutes: int = 0,
) -> Network:
    """Build an A -> B -> destination network with configurable timings."""
    stops = (
        Stop(StopId("A"), "Alpha"),
        Stop(StopId("B"), "Bravo", transfer_buffer_minutes=buffer_minutes),
        Stop(StopId("C"), "Charlie"),
        Stop(StopId("D"), "Delta"),
    )
    routes = (
        Route(RouteId("R_AB"), "A to B", (StopId("A"), StopId("B"))),
        Route(RouteId("R_BC"), "B to C", (StopId("B"), StopId("C"))),
        Route(RouteId("R_BD"), "B to D", (StopId("B"), StopId("D"))),
    )
    if second_arrival is None:
        second_arrival = second_departure + 10
    second_route_id = "R_BC" if second_destination == "C" else "R_BD"
    trips = (
        make_trip(
            "T_FIRST",
            "R_AB",
            (
                ("A", first_departure, first_departure),
                ("B", first_arrival, first_arrival),
            ),
        ),
        make_trip(
            "T_SECOND",
            second_route_id,
            (
                ("B", second_departure, second_departure),
                (second_destination, second_arrival, second_arrival),
            ),
        ),
    )
    return Network(stops, routes, trips)


@pytest.fixture
def network() -> Network:
    return make_network()


@pytest.fixture
def transfer_network() -> Network:
    return make_transfer_network()


def test_finds_direct_options_with_structured_leg_details(
    network: Network,
) -> None:
    options = find_direct_journeys(
        network, JourneyQuery("Q1", StopId("A"), StopId("C"), 480)
    )

    assert [result.trip_ids for result in options] == [
        ("T_ON_TIME",),
        ("T_LATER",),
        ("T_NIGHT",),
    ]

    first = options[0]
    assert first.found
    assert first.query_id == "Q1"
    assert first.transfer_count == 0
    assert first.departure == 480
    assert first.arrival == 500

    leg = first.legs[0]
    assert leg.trip_id == "T_ON_TIME"
    assert leg.route_id == "R_FORWARD"
    assert leg.board_stop_id == "A"
    assert leg.alight_stop_id == "C"
    assert leg.departure == 480
    assert leg.arrival == 500


def test_origin_and_destination_filtering(network: Network) -> None:
    a_to_c = find_direct_journeys(
        network, JourneyQuery("Q1", StopId("A"), StopId("C"), 480)
    )
    a_to_c_trip_ids = {result.trip_ids for result in a_to_c}

    # T_BC serves the destination but never the origin.
    assert ("T_BC",) not in a_to_c_trip_ids
    # T_AB serves the origin but never the destination.
    assert ("T_AB",) not in a_to_c_trip_ids
    assert a_to_c

    a_to_b = find_direct_journeys(
        network, JourneyQuery("Q2", StopId("A"), StopId("B"), 480)
    )
    a_to_b_trip_ids = {result.trip_ids for result in a_to_b}

    assert ("T_AB",) in a_to_b_trip_ids
    assert ("T_BC",) not in a_to_b_trip_ids
    assert all(result.legs[0].alight_stop_id == "B" for result in a_to_b)


def test_departure_time_filtering(network: Network) -> None:
    options = find_direct_journeys(
        network, JourneyQuery("Q1", StopId("A"), StopId("C"), 481)
    )

    assert [result.trip_ids for result in options] == [
        ("T_LATER",),
        ("T_NIGHT",),
    ]


def test_departure_exactly_at_requested_time_is_eligible(network: Network) -> None:
    query = JourneyQuery("Q1", StopId("A"), StopId("C"), 480)

    options = find_direct_journeys(network, query)
    assert ("T_ON_TIME",) in [result.trip_ids for result in options]

    best = find_direct_journey(network, query)
    assert best.trip_ids == ("T_ON_TIME",)
    assert best.departure == 480


def test_reverse_direction_requires_a_separate_trip(network: Network) -> None:
    forward = find_direct_journeys(
        network, JourneyQuery("Q1", StopId("A"), StopId("C"), 540)
    )
    assert ("T_REVERSE",) not in [result.trip_ids for result in forward]

    backward = find_direct_journeys(
        network, JourneyQuery("Q2", StopId("C"), StopId("A"), 540)
    )
    assert [result.trip_ids for result in backward] == [("T_REVERSE",)]
    leg = backward[0].legs[0]
    assert leg.board_stop_id == "C"
    assert leg.alight_stop_id == "A"
    assert leg.departure == 540
    assert leg.arrival == 560


def test_no_matching_service_returns_empty_or_no_journey(network: Network) -> None:
    query = JourneyQuery("Q1", StopId("A"), StopId("D"), 480)

    assert find_direct_journeys(network, query) == ()

    result = find_direct_journey(network, query)
    assert result.is_no_journey
    assert not result.found
    assert result.query_id == "Q1"
    assert result.departure is None
    assert result.arrival is None
    assert result.reason is not None
    assert "no direct service" in result.reason


def test_same_day_boundary_is_respected(network: Network) -> None:
    last_trip = find_direct_journeys(
        network, JourneyQuery("Q1", StopId("A"), StopId("C"), 1430)
    )
    assert [result.trip_ids for result in last_trip] == [("T_NIGHT",)]
    assert last_trip[0].arrival == LAST_MINUTE_OF_DAY

    after_last_departure = find_direct_journeys(
        network,
        JourneyQuery("Q2", StopId("A"), StopId("C"), LAST_MINUTE_OF_DAY),
    )
    assert after_last_departure == ()


@pytest.mark.parametrize(
    "query",
    [
        pytest.param(
            JourneyQuery("Q1", StopId("UNKNOWN"), StopId("C"), 480),
            id="unknown-origin",
        ),
        pytest.param(
            JourneyQuery("Q2", StopId("A"), StopId("UNKNOWN"), 480),
            id="unknown-destination",
        ),
    ],
)
def test_unknown_stop_query_is_rejected(
    network: Network,
    query: JourneyQuery,
) -> None:
    with pytest.raises(DomainValidationError):
        find_direct_journeys(network, query)


def test_direct_only_result_is_returned(transfer_network: Network) -> None:
    query = JourneyQuery("Q1", StopId("A"), StopId("E"), 480)

    options = find_journeys(transfer_network, query)
    assert [result.trip_ids for result in options] == [("T_DIRECT_AE",)]

    best = find_journey(transfer_network, query)
    assert best.trip_ids == ("T_DIRECT_AE",)
    assert best.transfer_count == 0
    assert best.arrival == 510


def test_one_transfer_result_can_beat_a_direct_option(
    transfer_network: Network,
) -> None:
    query = JourneyQuery("Q1", StopId("A"), StopId("C"), 480)

    transfer_options = find_one_transfer_journeys(transfer_network, query)
    assert [result.trip_ids for result in transfer_options] == [
        ("T_FIRST_AB", "T_SECOND_BC")
    ]

    options = find_journeys(transfer_network, query)
    assert [result.trip_ids for result in options] == [
        ("T_FIRST_AB", "T_SECOND_BC"),
        ("T_DIRECT_AC",),
    ]

    best = find_journey(transfer_network, query)
    assert best.trip_ids == ("T_FIRST_AB", "T_SECOND_BC")
    assert best.transfer_count == 1
    assert best.departure == 480
    assert best.arrival == 530

    first_leg, second_leg = best.legs
    assert first_leg.board_stop_id == "A"
    assert first_leg.alight_stop_id == "B"
    assert second_leg.board_stop_id == "B"
    assert second_leg.alight_stop_id == "C"
    assert first_leg.arrival <= second_leg.departure
    for leg in best.legs:
        assert transfer_network.find_trip(leg.trip_id) is not None
        assert transfer_network.find_route(leg.route_id) is not None
        assert transfer_network.find_stop(leg.board_stop_id) is not None
        assert transfer_network.find_stop(leg.alight_stop_id) is not None


def test_direct_wins_when_it_arrives_before_transfer_option() -> None:
    network = make_three_stop_network(
        (
            make_trip(
                "T_DIRECT",
                "R_AC",
                (("A", 480, 480), ("C", 520, 520)),
            ),
            make_trip(
                "T_FIRST",
                "R_AB",
                (("A", 480, 480), ("B", 500, 500)),
            ),
            make_trip(
                "T_SECOND",
                "R_BC",
                (("B", 510, 510), ("C", 530, 530)),
            ),
        )
    )
    query = JourneyQuery("Q1", StopId("A"), StopId("C"), 480)

    options = find_journeys(network, query)
    assert [result.trip_ids for result in options] == [
        ("T_DIRECT",),
        ("T_FIRST", "T_SECOND"),
    ]

    best = find_journey(network, query)
    assert best.trip_ids == ("T_DIRECT",)
    assert best.arrival == 520


def test_one_transfer_result_when_no_direct_exists(
    transfer_network: Network,
) -> None:
    query = JourneyQuery("Q1", StopId("A"), StopId("D"), 480)

    assert find_direct_journeys(transfer_network, query) == ()
    best = find_journey(transfer_network, query)
    assert best.trip_ids == ("T_FIRST_AB", "T_SECOND_BD")
    assert best.transfer_count == 1
    assert best.arrival == 530


def test_no_possible_transfer_returns_no_journey(
    transfer_network: Network,
) -> None:
    query = JourneyQuery("Q1", StopId("B"), StopId("E"), 480)

    assert find_journeys(transfer_network, query) == ()
    result = find_journey(transfer_network, query)
    assert result.is_no_journey
    assert result.query_id == "Q1"
    assert result.reason is not None
    assert "no direct or one-transfer service" in result.reason


def test_two_transfer_chain_is_not_offered() -> None:
    network = make_two_transfer_network()
    query = JourneyQuery("Q1", StopId("A"), StopId("D"), 480)

    assert find_journeys(network, query) == ()
    result = find_journey(network, query)
    assert result.is_no_journey
    assert result.query_id == "Q1"
    assert result.reason is not None
    assert "no direct or one-transfer service" in result.reason


def test_same_origin_and_destination_has_no_transfer_journey(
    transfer_network: Network,
) -> None:
    query = JourneyQuery("Q1", StopId("A"), StopId("A"), 480)

    assert find_one_transfer_journeys(transfer_network, query) == ()
    assert find_journey(transfer_network, query).is_no_journey


def test_no_journey_result_cannot_be_ranked() -> None:
    result = JourneyResult.no_journey("Q1", "no service")

    with pytest.raises(ValueError, match="cannot be ranked"):
        _selection_key(result)


def test_one_transfer_first_leg_respects_requested_departure() -> None:
    network = make_connection_network()
    at_departure = JourneyQuery("Q1", StopId("A"), StopId("C"), 480)
    after_departure = JourneyQuery("Q2", StopId("A"), StopId("C"), 481)

    assert find_journey(network, at_departure).trip_ids == ("T_FIRST", "T_SECOND")
    assert find_one_transfer_journeys(network, after_departure) == ()
    assert find_journey(network, after_departure).is_no_journey


def test_transfer_connection_exactly_at_buffer_boundary_is_allowed() -> None:
    network = make_connection_network(
        first_arrival=500,
        second_departure=505,
        buffer_minutes=5,
    )
    query = JourneyQuery("Q1", StopId("A"), StopId("C"), 480)

    best = find_journey(network, query)
    assert best.found
    assert best.trip_ids == ("T_FIRST", "T_SECOND")
    assert best.legs[0].arrival == 500
    assert best.legs[1].departure == 505
    assert best.legs[1].departure == (
        best.legs[0].arrival + network.transfer_buffer_at(StopId("B"))
    )


def test_second_trip_departing_before_buffer_boundary_is_rejected() -> None:
    network = make_connection_network(
        first_arrival=500,
        second_departure=504,
        buffer_minutes=5,
    )
    query = JourneyQuery("Q1", StopId("A"), StopId("C"), 480)

    assert find_journeys(network, query) == ()
    assert find_journey(network, query).is_no_journey


def test_second_trip_must_reach_destination() -> None:
    network = make_connection_network(
        first_arrival=500,
        second_departure=510,
        second_destination="D",
    )
    query = JourneyQuery("Q1", StopId("A"), StopId("C"), 480)

    assert find_journeys(network, query) == ()
    assert find_journey(network, query).is_no_journey


def test_two_candidates_with_different_arrivals_select_earliest() -> None:
    network = make_three_stop_network(
        (
            make_trip(
                "T_FIRST",
                "R_AB",
                (("A", 480, 480), ("B", 500, 500)),
            ),
            make_trip(
                "T_SECOND_SLOW",
                "R_BC",
                (("B", 510, 510), ("C", 540, 540)),
            ),
            make_trip(
                "T_SECOND_FAST",
                "R_BC",
                (("B", 520, 520), ("C", 530, 530)),
            ),
        )
    )
    query = JourneyQuery("Q1", StopId("A"), StopId("C"), 480)

    options = find_journeys(network, query)
    assert [result.trip_ids for result in options] == [
        ("T_FIRST", "T_SECOND_FAST"),
        ("T_FIRST", "T_SECOND_SLOW"),
    ]

    best = find_journey(network, query)
    assert best.trip_ids == ("T_FIRST", "T_SECOND_FAST")
    assert best.arrival == 530


def test_equal_arrival_prefers_direct_over_transfer() -> None:
    network = make_three_stop_network(
        (
            make_trip(
                "T_DIRECT",
                "R_AC",
                (("A", 480, 480), ("C", 530, 530)),
            ),
            make_trip(
                "T_FIRST",
                "R_AB",
                (("A", 480, 480), ("B", 500, 500)),
            ),
            make_trip(
                "T_SECOND",
                "R_BC",
                (("B", 510, 510), ("C", 530, 530)),
            ),
        )
    )
    query = JourneyQuery("Q1", StopId("A"), StopId("C"), 480)

    options = find_journeys(network, query)
    assert len(options) == 2
    assert all(result.arrival == 530 for result in options)

    best = find_journey(network, query)
    assert best.trip_ids == ("T_DIRECT",)
    assert best.transfer_count == 0


def test_equal_arrival_prefers_earlier_departure() -> None:
    network = make_three_stop_network(
        (
            make_trip(
                "T_FIRST_EARLY",
                "R_AB",
                (("A", 480, 480), ("B", 500, 500)),
            ),
            make_trip(
                "T_FIRST_LATE",
                "R_AB",
                (("A", 485, 485), ("B", 505, 505)),
            ),
            make_trip(
                "T_SECOND",
                "R_BC",
                (("B", 510, 510), ("C", 530, 530)),
            ),
        )
    )
    query = JourneyQuery("Q1", StopId("A"), StopId("C"), 480)

    options = find_journeys(network, query)
    assert len(options) == 2
    assert all(result.arrival == 530 for result in options)

    best = find_journey(network, query)
    assert best.trip_ids == ("T_FIRST_EARLY", "T_SECOND")
    assert best.departure == 480


def test_equal_arrival_uses_lexicographic_trip_ids() -> None:
    network = make_three_stop_network(
        (
            make_trip(
                "T_FIRST",
                "R_AB",
                (("A", 480, 480), ("B", 500, 500)),
            ),
            make_trip(
                "T_SECOND_B",
                "R_BC",
                (("B", 510, 510), ("C", 530, 530)),
            ),
            make_trip(
                "T_SECOND_A",
                "R_BC",
                (("B", 510, 510), ("C", 530, 530)),
            ),
        )
    )
    query = JourneyQuery("Q1", StopId("A"), StopId("C"), 480)

    best = find_journey(network, query)
    assert best.trip_ids == ("T_FIRST", "T_SECOND_A")
