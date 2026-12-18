"""Direct and one-transfer journey planning."""

from public_transport_planner.models import (
    JourneyLeg,
    JourneyQuery,
    JourneyResult,
    JourneySelectionKey,
    Network,
    Trip,
)


def find_direct_journeys(
    network: Network, query: JourneyQuery
) -> tuple[JourneyResult, ...]:
    """Return matching direct journeys, ordered by the selection key."""
    network.validate_query(query)

    candidates = [
        result
        for trip in network.iter_trips_from(query.origin_stop_id)
        if (result := _direct_result_for_trip(query, trip)) is not None
    ]
    candidates.sort(key=_selection_key)
    return tuple(candidates)


def find_direct_journey(network: Network, query: JourneyQuery) -> JourneyResult:
    """Return the earliest-arriving direct journey for ``query``.

    When no direct service exists, the result records the query ID and reason.
    """
    candidates = find_direct_journeys(network, query)
    if candidates:
        return candidates[0]

    origin = network.get_stop(query.origin_stop_id)
    destination = network.get_stop(query.destination_stop_id)
    return JourneyResult.no_journey(
        query.query_id,
        (
            f"no direct service from {origin.name!r} to {destination.name!r} "
            f"at or after {query.requested_departure_text}"
        ),
    )


def find_journeys(network: Network, query: JourneyQuery) -> tuple[JourneyResult, ...]:
    """Return matching direct and one-transfer journeys by selection key."""
    candidates = list(find_direct_journeys(network, query))
    candidates.extend(find_one_transfer_journeys(network, query))
    candidates.sort(key=_selection_key)
    return tuple(candidates)


def find_journey(network: Network, query: JourneyQuery) -> JourneyResult:
    """Return the earliest-arriving direct or one-transfer journey.

    When no service exists, the result records the query ID and reason.
    """
    candidates = find_journeys(network, query)
    if candidates:
        return candidates[0]

    origin = network.get_stop(query.origin_stop_id)
    destination = network.get_stop(query.destination_stop_id)
    return JourneyResult.no_journey(
        query.query_id,
        (
            f"no direct or one-transfer service from {origin.name!r} to "
            f"{destination.name!r} at or after "
            f"{query.requested_departure_text}"
        ),
    )


def find_one_transfer_journeys(
    network: Network, query: JourneyQuery
) -> tuple[JourneyResult, ...]:
    """Return valid one-transfer journeys, ordered by the selection key."""
    network.validate_query(query)
    if query.origin_stop_id == query.destination_stop_id:
        return ()

    candidates = [
        result
        for first_trip in network.trips
        for result in _one_transfer_results_for_first_trip(network, query, first_trip)
    ]
    candidates.sort(key=_selection_key)
    return tuple(candidates)


def _one_transfer_results_for_first_trip(
    network: Network, query: JourneyQuery, first_trip: Trip
) -> tuple[JourneyResult, ...]:
    """Build every valid one-transfer result using ``first_trip`` first."""
    origin_index = first_trip.index_of(query.origin_stop_id)
    if origin_index is None:
        return ()
    board = first_trip.stop_times[origin_index]
    if board.departure < query.requested_departure:
        return ()

    results: list[JourneyResult] = []
    for interchange_time in first_trip.stop_times[origin_index + 1 :]:
        interchange_stop_id = interchange_time.stop_id
        if interchange_stop_id == query.destination_stop_id:
            continue

        earliest_second_departure = (
            interchange_time.arrival + network.transfer_buffer_at(interchange_stop_id)
        )

        for second_trip in network.trips:
            if second_trip.trip_id == first_trip.trip_id:
                continue
            interchange_index = second_trip.index_of(interchange_stop_id)
            destination_index = second_trip.index_of(query.destination_stop_id)
            if (
                interchange_index is None
                or destination_index is None
                or interchange_index >= destination_index
            ):
                continue

            second_board = second_trip.stop_times[interchange_index]
            second_alight = second_trip.stop_times[destination_index]
            if second_board.departure < earliest_second_departure:
                continue

            results.append(
                JourneyResult.from_legs(
                    query.query_id,
                    (
                        JourneyLeg(
                            trip_id=first_trip.trip_id,
                            route_id=first_trip.route_id,
                            board_stop_id=query.origin_stop_id,
                            alight_stop_id=interchange_stop_id,
                            departure=board.departure,
                            arrival=interchange_time.arrival,
                        ),
                        JourneyLeg(
                            trip_id=second_trip.trip_id,
                            route_id=second_trip.route_id,
                            board_stop_id=interchange_stop_id,
                            alight_stop_id=query.destination_stop_id,
                            departure=second_board.departure,
                            arrival=second_alight.arrival,
                        ),
                    ),
                )
            )

    return tuple(results)


def _direct_result_for_trip(query: JourneyQuery, trip: Trip) -> JourneyResult | None:
    """Build a direct result for ``trip``, or return ``None`` if ineligible."""
    origin_index = trip.index_of(query.origin_stop_id)
    destination_index = trip.index_of(query.destination_stop_id)
    if (
        origin_index is None
        or destination_index is None
        or origin_index >= destination_index
    ):
        return None

    board = trip.stop_times[origin_index]
    alight = trip.stop_times[destination_index]
    if board.departure < query.requested_departure:
        return None

    leg = JourneyLeg(
        trip_id=trip.trip_id,
        route_id=trip.route_id,
        board_stop_id=query.origin_stop_id,
        alight_stop_id=query.destination_stop_id,
        departure=board.departure,
        arrival=alight.arrival,
    )
    return JourneyResult.from_legs(query.query_id, (leg,))


def _selection_key(result: JourneyResult) -> JourneySelectionKey:
    """Return the documented selection key for an already-found result."""
    key = result.selection_key
    if key is None:
        raise ValueError("a no-journey result cannot be ranked")
    return key
