"""Domain models and validation for the Public Transport Planner."""

import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from typing import NamedTuple

from public_transport_planner.ids import RouteId, StopId, TripId

MAX_STOPS = 20
MAX_TRANSFERS = 1

FIRST_MINUTE_OF_DAY = 0
LAST_MINUTE_OF_DAY = 23 * 60 + 59

_TIME_OF_DAY_PATTERN = re.compile(r"(?P<hour>[0-9]{2}):(?P<minute>[0-9]{2})")


class DomainValidationError(ValueError):
    """Raised when a domain object violates an invariant."""


def parse_time_of_day(text: object) -> int:
    """Convert a strict ``HH:MM`` time to minutes after midnight."""
    if not isinstance(text, str):
        raise DomainValidationError(f"expected HH:MM text, got {type(text).__name__}")

    match = _TIME_OF_DAY_PATTERN.fullmatch(text)
    if match is None:
        raise DomainValidationError(f"expected HH:MM, got {text!r}")

    hour = int(match["hour"])
    minute = int(match["minute"])
    if hour > 23 or minute > 59:
        raise DomainValidationError(
            f"time must be between 00:00 and 23:59, got {text!r}"
        )
    return hour * 60 + minute


def format_time_of_day(minutes: int) -> str:
    """Convert minutes after midnight to a zero-padded ``HH:MM`` string."""
    _validate_minute(minutes, "minutes")
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _require_text(value: object, field_name: str) -> str:
    if not isinstance(value, str):
        raise DomainValidationError(
            f"{field_name} must be a string, got {type(value).__name__}"
        )
    if not value.strip():
        raise DomainValidationError(f"{field_name} must not be blank")
    return value


def _require_integer(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise DomainValidationError(
            f"{field_name} must be an integer, got {type(value).__name__}"
        )
    return value


def _validate_minute(value: object, field_name: str) -> int:
    minutes = _require_integer(value, field_name)
    if not FIRST_MINUTE_OF_DAY <= minutes <= LAST_MINUTE_OF_DAY:
        raise DomainValidationError(
            f"{field_name} must be between 00:00 and 23:59, got {minutes}"
        )
    return minutes


def _as_tuple(values: Iterable[object], field_name: str) -> tuple[object, ...]:
    if isinstance(values, (str, bytes)):
        raise DomainValidationError(
            f"{field_name} must be iterable, not a string or bytes"
        )
    try:
        return tuple(values)
    except TypeError as exc:
        raise DomainValidationError(f"{field_name} must be iterable") from exc


def _as_records[T](
    values: Iterable[object], expected_type: type[T], field_name: str
) -> tuple[T, ...]:
    records: list[T] = []
    for index, record in enumerate(_as_tuple(values, field_name)):
        if not isinstance(record, expected_type):
            raise DomainValidationError(
                f"{field_name}[{index}] must be a {expected_type.__name__}, "
                f"got {type(record).__name__}"
            )
        records.append(record)
    return tuple(records)


def _as_stop_id_sequence(
    values: Iterable[object], field_name: str
) -> tuple[StopId, ...]:
    identifiers: list[StopId] = []
    seen: set[StopId] = set()
    for index, value in enumerate(_as_tuple(values, field_name)):
        identifier = StopId(_require_text(value, f"{field_name}[{index}]"))
        if identifier in seen:
            raise DomainValidationError(
                f"{field_name} contains duplicate identifier {identifier!r}"
            )
        seen.add(identifier)
        identifiers.append(identifier)
    return tuple(identifiers)


@dataclass(frozen=True, slots=True)
class Stop:
    """A named stopping place with an optional transfer-buffer override."""

    stop_id: StopId
    name: str
    transfer_buffer_minutes: int | None = None

    def __post_init__(self) -> None:
        _require_text(self.stop_id, "Stop.stop_id")
        _require_text(self.name, "Stop.name")
        if self.transfer_buffer_minutes is not None:
            buffer_minutes = _require_integer(
                self.transfer_buffer_minutes,
                "Stop.transfer_buffer_minutes",
            )
            if buffer_minutes < 0:
                raise DomainValidationError(
                    "Stop.transfer_buffer_minutes must not be negative"
                )

    def effective_transfer_buffer(self, default_minutes: int = 0) -> int:
        """Return this stop's override, or the supplied network default."""
        default = _require_integer(default_minutes, "default_minutes")
        if default < 0:
            raise DomainValidationError("default_minutes must not be negative")
        if self.transfer_buffer_minutes is not None:
            return self.transfer_buffer_minutes
        return default

    def with_transfer_buffer(self, minutes: int) -> Stop:
        """Return a copy of this stop with a new transfer-buffer override."""
        return replace(self, transfer_buffer_minutes=minutes)


@dataclass(frozen=True, slots=True)
class Route:
    """An ordered sequence of at least two distinct stop identifiers."""

    route_id: RouteId
    name: str
    stop_ids: tuple[StopId, ...]

    def __post_init__(self) -> None:
        _require_text(self.route_id, "Route.route_id")
        _require_text(self.name, "Route.name")
        stop_ids = _as_stop_id_sequence(self.stop_ids, "Route.stop_ids")
        if len(stop_ids) < 2:
            raise DomainValidationError(
                "Route.stop_ids must contain at least two stops"
            )
        object.__setattr__(self, "stop_ids", stop_ids)

    def index_of(self, stop_id: StopId) -> int | None:
        """Return the position of ``stop_id`` in this route, if present."""
        try:
            return self.stop_ids.index(stop_id)
        except ValueError:
            return None

    def serves(self, stop_id: StopId) -> bool:
        """Return whether this route includes ``stop_id``."""
        return self.index_of(stop_id) is not None

    def serves_between(
        self, origin_stop_id: StopId, destination_stop_id: StopId
    ) -> bool:
        """Return whether the origin precedes the destination on this route."""
        origin_index = self.index_of(origin_stop_id)
        destination_index = self.index_of(destination_stop_id)
        return (
            origin_index is not None
            and destination_index is not None
            and origin_index < destination_index
        )


@dataclass(frozen=True, slots=True)
class StopTime:
    """One scheduled arrival and departure at a stop on a trip."""

    stop_id: StopId
    arrival: int
    departure: int

    def __post_init__(self) -> None:
        _require_text(self.stop_id, "StopTime.stop_id")
        arrival = _validate_minute(self.arrival, "StopTime.arrival")
        departure = _validate_minute(self.departure, "StopTime.departure")
        if departure < arrival:
            raise DomainValidationError(
                f"StopTime.departure ({format_time_of_day(departure)}) must not "
                f"be earlier than arrival ({format_time_of_day(arrival)})"
            )

    @classmethod
    def from_hhmm(cls, stop_id: StopId, arrival: str, departure: str) -> StopTime:
        """Build a stop time from strict ``HH:MM`` strings."""
        return cls(
            stop_id=stop_id,
            arrival=parse_time_of_day(arrival),
            departure=parse_time_of_day(departure),
        )

    @property
    def dwell_minutes(self) -> int:
        """Return the scheduled dwell time at this stop."""
        return self.departure - self.arrival


@dataclass(frozen=True, slots=True)
class Trip:
    """One scheduled run over a route's ordered stop sequence."""

    trip_id: TripId
    route_id: RouteId
    stop_times: tuple[StopTime, ...]

    def __post_init__(self) -> None:
        _require_text(self.trip_id, "Trip.trip_id")
        _require_text(self.route_id, "Trip.route_id")
        stop_times = _as_records(self.stop_times, StopTime, "Trip.stop_times")
        if len(stop_times) < 2:
            raise DomainValidationError(
                "Trip.stop_times must contain at least two records"
            )

        seen_stop_ids: set[StopId] = set()
        previous_departure: int | None = None
        for index, stop_time in enumerate(stop_times):
            if stop_time.stop_id in seen_stop_ids:
                raise DomainValidationError(
                    f"Trip.stop_times contains duplicate stop "
                    f"{stop_time.stop_id!r} at index {index}"
                )
            seen_stop_ids.add(stop_time.stop_id)

            if (
                previous_departure is not None
                and stop_time.arrival < previous_departure
            ):
                raise DomainValidationError(
                    f"Trip.stop_times[{index}].arrival "
                    f"({format_time_of_day(stop_time.arrival)}) must not be "
                    f"earlier than the previous departure "
                    f"({format_time_of_day(previous_departure)})"
                )
            previous_departure = stop_time.departure

        object.__setattr__(self, "stop_times", stop_times)

    @property
    def stop_ids(self) -> tuple[StopId, ...]:
        """Return the ordered stop identifiers served by this trip."""
        return tuple(stop_time.stop_id for stop_time in self.stop_times)

    @property
    def first_departure(self) -> int:
        """Return the departure time from the first stop."""
        return self.stop_times[0].departure

    @property
    def last_arrival(self) -> int:
        """Return the arrival time at the final stop."""
        return self.stop_times[-1].arrival

    def index_of(self, stop_id: StopId) -> int | None:
        """Return the position of ``stop_id`` in this trip, if present."""
        for index, stop_time in enumerate(self.stop_times):
            if stop_time.stop_id == stop_id:
                return index
        return None

    def serves(self, stop_id: StopId) -> bool:
        """Return whether this trip calls at ``stop_id``."""
        return self.index_of(stop_id) is not None

    def stop_time_at(self, stop_id: StopId) -> StopTime | None:
        """Return this trip's stop-time record for ``stop_id``, if present."""
        index = self.index_of(stop_id)
        if index is None:
            return None
        return self.stop_times[index]

    def departure_at(self, stop_id: StopId) -> int | None:
        """Return the departure time at ``stop_id``, if served."""
        stop_time = self.stop_time_at(stop_id)
        return None if stop_time is None else stop_time.departure

    def arrival_at(self, stop_id: StopId) -> int | None:
        """Return the arrival time at ``stop_id``, if served."""
        stop_time = self.stop_time_at(stop_id)
        return None if stop_time is None else stop_time.arrival

    def serves_between(
        self, origin_stop_id: StopId, destination_stop_id: StopId
    ) -> bool:
        """Return whether this trip travels from origin to destination."""
        origin_index = self.index_of(origin_stop_id)
        destination_index = self.index_of(destination_stop_id)
        return (
            origin_index is not None
            and destination_index is not None
            and origin_index < destination_index
        )

    def follows_route(self, route: Route) -> bool:
        """Return whether this trip serves exactly the route's stop sequence."""
        return self.stop_ids == route.stop_ids


@dataclass(frozen=True, slots=True)
class JourneyQuery:
    """A request to travel between two stops from a given departure time."""

    query_id: str
    origin_stop_id: StopId
    destination_stop_id: StopId
    requested_departure: int

    def __post_init__(self) -> None:
        _require_text(self.query_id, "JourneyQuery.query_id")
        _require_text(self.origin_stop_id, "JourneyQuery.origin_stop_id")
        _require_text(
            self.destination_stop_id,
            "JourneyQuery.destination_stop_id",
        )
        _validate_minute(
            self.requested_departure,
            "JourneyQuery.requested_departure",
        )

    @property
    def requested_departure_text(self) -> str:
        """Return the requested departure as an ``HH:MM`` string."""
        return format_time_of_day(self.requested_departure)


@dataclass(frozen=True, slots=True)
class JourneyLeg:
    """One scheduled trip segment within a journey result."""

    trip_id: TripId
    route_id: RouteId
    board_stop_id: StopId
    alight_stop_id: StopId
    departure: int
    arrival: int

    def __post_init__(self) -> None:
        _require_text(self.trip_id, "JourneyLeg.trip_id")
        _require_text(self.route_id, "JourneyLeg.route_id")
        _require_text(self.board_stop_id, "JourneyLeg.board_stop_id")
        _require_text(self.alight_stop_id, "JourneyLeg.alight_stop_id")
        departure = _validate_minute(self.departure, "JourneyLeg.departure")
        arrival = _validate_minute(self.arrival, "JourneyLeg.arrival")
        if self.board_stop_id == self.alight_stop_id:
            raise DomainValidationError(
                "JourneyLeg.board_stop_id and alight_stop_id must be different"
            )
        if arrival < departure:
            raise DomainValidationError(
                "JourneyLeg.arrival must not be earlier than departure on the same day"
            )

    @property
    def duration_minutes(self) -> int:
        """Return the scheduled duration of this leg in minutes."""
        return self.arrival - self.departure


class JourneySelectionKey(NamedTuple):
    """Ranking key for a found journey.

    Journeys are ordered by earliest arrival, then fewest transfers, then
    latest departure, and finally lexicographically by trip IDs.
    """

    arrival: int
    transfer_count: int
    departure: int
    trip_ids: tuple[TripId, ...]


@dataclass(frozen=True, slots=True)
class JourneyResult:
    """A found journey or an explicit no-journey result for one query.

    A found result has one leg (direct) or two legs (one transfer). A
    no-journey result has no legs, a non-empty reason and keeps the query ID so
    sequential and multiprocessing batches stay aligned.
    """

    query_id: str
    legs: tuple[JourneyLeg, ...] = ()
    reason: str | None = None

    def __post_init__(self) -> None:
        _require_text(self.query_id, "JourneyResult.query_id")
        legs = _as_records(self.legs, JourneyLeg, "JourneyResult.legs")
        if len(legs) > 1 + MAX_TRANSFERS:
            raise DomainValidationError(
                f"JourneyResult supports at most {MAX_TRANSFERS} transfer "
                f"({1 + MAX_TRANSFERS} legs), got {len(legs)} legs"
            )

        reason = self.reason
        if reason is not None:
            reason = _require_text(reason, "JourneyResult.reason")

        if not legs:
            if reason is None:
                raise DomainValidationError(
                    "JourneyResult with no legs must carry a no-journey reason"
                )
        else:
            if reason is not None:
                raise DomainValidationError(
                    "JourneyResult with legs must not also carry a no-journey reason"
                )
            self._validate_connection(legs)

        object.__setattr__(self, "legs", legs)
        object.__setattr__(self, "reason", reason)

    @staticmethod
    def _validate_connection(legs: tuple[JourneyLeg, ...]) -> None:
        if len(legs) == 1:
            return

        first, second = legs
        if first.alight_stop_id != second.board_stop_id:
            raise DomainValidationError(
                "One-transfer legs must meet at the same interchange stop"
            )
        if second.departure < first.arrival:
            raise DomainValidationError(
                "The second leg must depart at or after the first leg arrives"
            )
        if first.trip_id == second.trip_id:
            raise DomainValidationError(
                "A one-transfer journey must use two different trips"
            )
        if first.board_stop_id == second.alight_stop_id:
            raise DomainValidationError(
                "A one-transfer journey must have different origin and "
                "destination stops"
            )

    @classmethod
    def no_journey(cls, query_id: str, reason: str) -> JourneyResult:
        """Build an explicit no-journey result for ``query_id``."""
        return cls(query_id=query_id, legs=(), reason=reason)

    @classmethod
    def from_legs(cls, query_id: str, legs: Sequence[JourneyLeg]) -> JourneyResult:
        """Build a found journey result from its ordered legs."""
        return cls(query_id=query_id, legs=tuple(legs))

    @property
    def found(self) -> bool:
        """Return whether this result contains a journey."""
        return bool(self.legs)

    @property
    def is_no_journey(self) -> bool:
        """Return whether this result is an explicit no-journey marker."""
        return not self.legs

    @property
    def transfer_count(self) -> int:
        """Return the number of transfers in the selected journey."""
        return max(len(self.legs) - 1, 0)

    @property
    def departure(self) -> int | None:
        """Return the first departure time, or ``None`` for no journey."""
        return self.legs[0].departure if self.legs else None

    @property
    def arrival(self) -> int | None:
        """Return the final arrival time, or ``None`` for no journey."""
        return self.legs[-1].arrival if self.legs else None

    @property
    def trip_ids(self) -> tuple[TripId, ...]:
        """Return the ordered trip identifiers in this journey."""
        return tuple(leg.trip_id for leg in self.legs)

    @property
    def selection_key(self) -> JourneySelectionKey | None:
        """Return the documented earliest-arrival tie-break key.

        The key is ``(arrival, transfer_count, departure, trip_ids)``. A
        no-journey result has no selection key.
        """
        if not self.legs:
            return None
        return JourneySelectionKey(
            arrival=self.legs[-1].arrival,
            transfer_count=self.transfer_count,
            departure=self.legs[0].departure,
            trip_ids=self.trip_ids,
        )


@dataclass(frozen=True, slots=True)
class Network:
    """A validated same-day timetable.

    Stops, routes and trips are stored in identity order so construction and
    iteration are deterministic regardless of input order. The meaningful
    order inside ``Route.stop_ids`` and ``Trip.stop_times`` is preserved.
    """

    stops: tuple[Stop, ...]
    routes: tuple[Route, ...]
    trips: tuple[Trip, ...]
    default_transfer_buffer_minutes: int = 0

    _stops_by_id: dict[StopId, Stop] = field(init=False, repr=False, compare=False)
    _routes_by_id: dict[RouteId, Route] = field(init=False, repr=False, compare=False)
    _trips_by_id: dict[TripId, Trip] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        stops = _as_records(self.stops, Stop, "Network.stops")
        routes = _as_records(self.routes, Route, "Network.routes")
        trips = _as_records(self.trips, Trip, "Network.trips")

        default_buffer = _require_integer(
            self.default_transfer_buffer_minutes,
            "Network.default_transfer_buffer_minutes",
        )
        if default_buffer < 0:
            raise DomainValidationError(
                "Network.default_transfer_buffer_minutes must not be negative"
            )

        stops_by_id = self._index_records(stops, "stop", lambda stop: stop.stop_id)
        routes_by_id = self._index_records(
            routes, "route", lambda route: route.route_id
        )
        trips_by_id = self._index_records(trips, "trip", lambda trip: trip.trip_id)

        if len(stops_by_id) > MAX_STOPS:
            raise DomainValidationError(
                f"Network supports at most {MAX_STOPS} distinct stops, got "
                f"{len(stops_by_id)}"
            )

        ordered_stops = tuple(
            sorted(stops_by_id.values(), key=lambda stop: stop.stop_id)
        )
        ordered_routes = tuple(
            sorted(routes_by_id.values(), key=lambda route: route.route_id)
        )
        ordered_trips = tuple(
            sorted(trips_by_id.values(), key=lambda trip: trip.trip_id)
        )

        for route in ordered_routes:
            for position, stop_id in enumerate(route.stop_ids):
                if stop_id not in stops_by_id:
                    raise DomainValidationError(
                        f"Route {route.route_id!r} references unknown stop "
                        f"{stop_id!r} at position {position}"
                    )

        for trip in ordered_trips:
            trip_route = routes_by_id.get(trip.route_id)
            if trip_route is None:
                raise DomainValidationError(
                    f"Trip {trip.trip_id!r} references unknown route {trip.route_id!r}"
                )

            for position, stop_time in enumerate(trip.stop_times):
                if stop_time.stop_id not in stops_by_id:
                    raise DomainValidationError(
                        f"Trip {trip.trip_id!r} stop_times[{position}] "
                        f"references unknown stop {stop_time.stop_id!r}"
                    )

            if not trip.follows_route(trip_route):
                raise DomainValidationError(
                    f"Trip {trip.trip_id!r} stop order must exactly match "
                    f"route {trip_route.route_id!r}: expected "
                    f"{trip_route.stop_ids!r}, got {trip.stop_ids!r}"
                )

        object.__setattr__(self, "stops", ordered_stops)
        object.__setattr__(self, "routes", ordered_routes)
        object.__setattr__(self, "trips", ordered_trips)
        object.__setattr__(self, "_stops_by_id", stops_by_id)
        object.__setattr__(self, "_routes_by_id", routes_by_id)
        object.__setattr__(self, "_trips_by_id", trips_by_id)

    @staticmethod
    def _index_records[T, K: str](
        records: tuple[T, ...],
        kind: str,
        key: Callable[[T], K],
    ) -> dict[K, T]:
        index: dict[K, T] = {}
        for record in records:
            identifier = key(record)
            if identifier in index:
                raise DomainValidationError(
                    f"duplicate {kind} identifier {identifier!r}"
                )
            index[identifier] = record
        return index

    def find_stop(self, stop_id: StopId) -> Stop | None:
        """Return the stop with ``stop_id``, or ``None`` if absent."""
        return self._stops_by_id.get(stop_id)

    def get_stop(self, stop_id: StopId) -> Stop:
        """Return the stop with ``stop_id`` or raise a validation error."""
        stop = self.find_stop(stop_id)
        if stop is None:
            raise DomainValidationError(f"unknown stop id {stop_id!r}")
        return stop

    def find_route(self, route_id: RouteId) -> Route | None:
        """Return the route with ``route_id``, or ``None`` if absent."""
        return self._routes_by_id.get(route_id)

    def get_route(self, route_id: RouteId) -> Route:
        """Return the route with ``route_id`` or raise a validation error."""
        route = self.find_route(route_id)
        if route is None:
            raise DomainValidationError(f"unknown route id {route_id!r}")
        return route

    def find_trip(self, trip_id: TripId) -> Trip | None:
        """Return the trip with ``trip_id``, or ``None`` if absent."""
        return self._trips_by_id.get(trip_id)

    def get_trip(self, trip_id: TripId) -> Trip:
        """Return the trip with ``trip_id`` or raise a validation error."""
        trip = self.find_trip(trip_id)
        if trip is None:
            raise DomainValidationError(f"unknown trip id {trip_id!r}")
        return trip

    def route_for_trip(self, trip: Trip) -> Route:
        """Return the route served by ``trip``."""
        return self.get_route(trip.route_id)

    def stops_for_route(self, route_id: RouteId) -> tuple[Stop, ...]:
        """Return the route's stops in scheduled order."""
        route = self.get_route(route_id)
        return tuple(self.get_stop(stop_id) for stop_id in route.stop_ids)

    def trips_for_route(self, route_id: RouteId) -> tuple[Trip, ...]:
        """Return the route's trips in deterministic trip-ID order."""
        self.get_route(route_id)
        return tuple(trip for trip in self.trips if trip.route_id == route_id)

    def iter_trips_from(self, stop_id: StopId) -> Iterator[Trip]:
        """Yield trips calling at ``stop_id`` in scheduled-departure order.

        Trips are ordered by their departure time at ``stop_id`` and then by
        trip ID, so the order is deterministic even when several trips leave
        at the same minute. An unknown ``stop_id`` raises
        :class:`DomainValidationError`; a known stop with no scheduled trips
        yields nothing.
        """
        self.get_stop(stop_id)
        departures: list[tuple[int, TripId, Trip]] = []
        for trip in self.trips:
            stop_time = trip.stop_time_at(stop_id)
            if stop_time is not None:
                departures.append((stop_time.departure, trip.trip_id, trip))
        departures.sort(key=lambda departure: (departure[0], departure[1]))
        for _, _, trip in departures:
            yield trip

    def transfer_buffer_at(self, stop_id: StopId) -> int:
        """Return the effective transfer buffer at ``stop_id``.

        A stop-level override wins over the network default.
        """
        stop = self.get_stop(stop_id)
        return stop.effective_transfer_buffer(self.default_transfer_buffer_minutes)

    def with_stop(self, updated_stop: Stop) -> Network:
        """Return a new network with an existing stop replaced.

        ``updated_stop`` must be a :class:`Stop` whose ID already exists in the
        network. Routes, trips and the default transfer buffer are preserved.
        """
        if not isinstance(updated_stop, Stop):
            raise DomainValidationError(
                f"updated_stop must be a Stop, got {type(updated_stop).__name__}"
            )
        if self.find_stop(updated_stop.stop_id) is None:
            raise DomainValidationError(f"unknown stop id {updated_stop.stop_id!r}")
        stops = tuple(
            updated_stop if stop.stop_id == updated_stop.stop_id else stop
            for stop in self.stops
        )
        return Network(
            stops=stops,
            routes=self.routes,
            trips=self.trips,
            default_transfer_buffer_minutes=self.default_transfer_buffer_minutes,
        )

    def validate_query(self, query: JourneyQuery) -> JourneyQuery:
        """Return ``query`` after checking both referenced stops exist."""
        if not isinstance(query, JourneyQuery):
            raise DomainValidationError(
                f"query must be a JourneyQuery, got {type(query).__name__}"
            )
        self.get_stop(query.origin_stop_id)
        self.get_stop(query.destination_stop_id)
        return query
