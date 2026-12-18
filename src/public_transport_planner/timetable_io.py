"""JSON loading and saving for timetable networks."""

import json
import os
from pathlib import Path
from typing import NoReturn

from public_transport_planner.ids import RouteId, StopId, TripId
from public_transport_planner.instrumentation import log_timed_calls
from public_transport_planner.models import (
    MAX_STOPS,
    DomainValidationError,
    Network,
    Route,
    Stop,
    StopTime,
    Trip,
    format_time_of_day,
    parse_time_of_day,
)

type JsonObject = dict[str, object]


class TimetableValidationError(DomainValidationError):
    """Raised when a timetable document cannot be read or validated.

    ``source`` is the file or input name when one is available. ``path`` is a
    JSON-style location such as ``trips[2].stop_times[1].arrival``. The rendered
    exception message includes both, followed by the reason.
    """

    def __init__(
        self,
        message: str,
        *,
        source: str | None = None,
        path: str | None = None,
    ) -> None:
        self.source = source
        self.path = path

        location = ": ".join(part for part in (source, path) if part)
        text = f"{location}: {message}" if location else message
        super().__init__(text)


@log_timed_calls
def load_network(path: str | os.PathLike[str]) -> Network:
    """Load and validate a timetable JSON file into a :class:`Network`."""
    source = os.fspath(path)
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise TimetableValidationError("file not found", source=source) from None
    except UnicodeDecodeError as exc:
        raise TimetableValidationError(
            f"file is not valid UTF-8: {exc}", source=source
        ) from exc
    except OSError as exc:
        raise TimetableValidationError(
            f"could not read file: {exc}", source=source
        ) from exc

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise TimetableValidationError(
            f"invalid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})",
            source=source,
        ) from exc

    return network_from_dict(data, source=source)


def network_from_dict(data: object, *, source: str | None = None) -> Network:
    """Validate a decoded JSON document and build a :class:`Network`."""
    root = _require_object(data, "$", source)
    _require_keys(
        root,
        "$",
        source,
        required=("stops", "routes", "trips"),
        optional=("transfer_buffer_minutes",),
    )

    default_buffer = 0
    if "transfer_buffer_minutes" in root:
        default_buffer = _require_non_negative_int(
            root["transfer_buffer_minutes"],
            "$.transfer_buffer_minutes",
            source,
        )

    stops, stops_by_id = _load_stops(root["stops"], source)
    routes, routes_by_id = _load_routes(root["routes"], stops_by_id, source)
    trips = _load_trips(root["trips"], stops_by_id, routes_by_id, source)

    try:
        return Network(
            stops=stops,
            routes=routes,
            trips=trips,
            default_transfer_buffer_minutes=default_buffer,
        )
    except DomainValidationError as exc:
        raise TimetableValidationError(str(exc), source=source, path="$") from exc


def network_to_dict(network: Network) -> JsonObject:
    """Return a JSON-ready representation of ``network``.

    Optional stop overrides are omitted when absent. Times are converted from
    internal minutes to zero-padded ``HH:MM`` strings.
    """
    if not isinstance(network, Network):
        raise TypeError(f"network must be a Network, got {type(network).__name__}")

    stops: list[JsonObject] = []
    for stop in network.stops:
        record: JsonObject = {"id": stop.stop_id, "name": stop.name}
        if stop.transfer_buffer_minutes is not None:
            record["transfer_buffer_minutes"] = stop.transfer_buffer_minutes
        stops.append(record)

    routes: list[JsonObject] = [
        {
            "id": route.route_id,
            "name": route.name,
            "stop_ids": list(route.stop_ids),
        }
        for route in network.routes
    ]

    trips: list[JsonObject] = []
    for trip in network.trips:
        stop_times: list[JsonObject] = [
            {
                "stop_id": stop_time.stop_id,
                "arrival": format_time_of_day(stop_time.arrival),
                "departure": format_time_of_day(stop_time.departure),
            }
            for stop_time in trip.stop_times
        ]
        trips.append(
            {
                "id": trip.trip_id,
                "route_id": trip.route_id,
                "stop_times": stop_times,
            }
        )

    return {
        "transfer_buffer_minutes": network.default_transfer_buffer_minutes,
        "stops": stops,
        "routes": routes,
        "trips": trips,
    }


def save_network(network: Network, path: str | os.PathLike[str]) -> None:
    """Write ``network`` to ``path`` as stable, readable JSON."""
    payload = network_to_dict(network)
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    Path(path).write_text(text, encoding="utf-8")


def _load_stops(
    raw: object,
    source: str | None,
) -> tuple[tuple[Stop, ...], dict[StopId, Stop]]:
    records = _require_list(raw, "stops", source)
    stops: list[Stop] = []
    seen: dict[StopId, str] = {}

    for index, item in enumerate(records):
        path = f"stops[{index}]"
        record = _require_object(item, path, source)
        _require_keys(
            record,
            path,
            source,
            required=("id", "name"),
            optional=("transfer_buffer_minutes",),
        )

        stop_id = StopId(_require_non_empty_string(record["id"], f"{path}.id", source))
        name = _require_non_empty_string(record["name"], f"{path}.name", source)

        transfer_buffer: int | None = None
        if "transfer_buffer_minutes" in record:
            transfer_buffer = _require_non_negative_int(
                record["transfer_buffer_minutes"],
                f"{path}.transfer_buffer_minutes",
                source,
            )

        if stop_id in seen:
            _fail(
                f"duplicate stop id {stop_id!r} (first defined at {seen[stop_id]})",
                source,
                f"{path}.id",
            )
        seen[stop_id] = path

        try:
            stops.append(
                Stop(
                    stop_id=stop_id,
                    name=name,
                    transfer_buffer_minutes=transfer_buffer,
                )
            )
        except DomainValidationError as exc:
            raise TimetableValidationError(str(exc), source=source, path=path) from exc

    if len(stops) > MAX_STOPS:
        _fail(
            f"timetable must contain at most {MAX_STOPS} stops, got {len(stops)}",
            source,
            "stops",
        )

    return tuple(stops), {stop.stop_id: stop for stop in stops}


def _load_routes(
    raw: object,
    stops_by_id: dict[StopId, Stop],
    source: str | None,
) -> tuple[tuple[Route, ...], dict[RouteId, Route]]:
    records = _require_list(raw, "routes", source)
    routes: list[Route] = []
    seen: dict[RouteId, str] = {}

    for index, item in enumerate(records):
        path = f"routes[{index}]"
        record = _require_object(item, path, source)
        _require_keys(
            record,
            path,
            source,
            required=("id", "name", "stop_ids"),
        )

        route_id = RouteId(
            _require_non_empty_string(record["id"], f"{path}.id", source)
        )
        name = _require_non_empty_string(record["name"], f"{path}.name", source)

        raw_stop_ids = _require_list(record["stop_ids"], f"{path}.stop_ids", source)
        stop_ids = tuple(
            StopId(
                _require_non_empty_string(value, f"{path}.stop_ids[{position}]", source)
            )
            for position, value in enumerate(raw_stop_ids)
        )
        if len(stop_ids) < 2:
            _fail(
                "route must contain at least two stop ids",
                source,
                f"{path}.stop_ids",
            )

        positions: dict[StopId, int] = {}
        for position, stop_id in enumerate(stop_ids):
            if stop_id in positions:
                _fail(
                    f"route repeats stop {stop_id!r} "
                    f"(first at position {positions[stop_id]})",
                    source,
                    f"{path}.stop_ids[{position}]",
                )
            positions[stop_id] = position
            if stop_id not in stops_by_id:
                _fail(
                    f"route references unknown stop {stop_id!r}",
                    source,
                    f"{path}.stop_ids[{position}]",
                )

        if route_id in seen:
            _fail(
                f"duplicate route id {route_id!r} (first defined at {seen[route_id]})",
                source,
                f"{path}.id",
            )
        seen[route_id] = path

        try:
            routes.append(Route(route_id=route_id, name=name, stop_ids=stop_ids))
        except DomainValidationError as exc:
            raise TimetableValidationError(str(exc), source=source, path=path) from exc

    return tuple(routes), {route.route_id: route for route in routes}


def _load_trips(
    raw: object,
    stops_by_id: dict[StopId, Stop],
    routes_by_id: dict[RouteId, Route],
    source: str | None,
) -> tuple[Trip, ...]:
    records = _require_list(raw, "trips", source)
    trips: list[Trip] = []
    seen: dict[TripId, str] = {}

    for index, item in enumerate(records):
        path = f"trips[{index}]"
        record = _require_object(item, path, source)
        _require_keys(
            record,
            path,
            source,
            required=("id", "route_id", "stop_times"),
        )

        trip_id = TripId(_require_non_empty_string(record["id"], f"{path}.id", source))
        route_id = RouteId(
            _require_non_empty_string(record["route_id"], f"{path}.route_id", source)
        )
        route = routes_by_id.get(route_id)
        if route is None:
            _fail(
                f"trip references unknown route {route_id!r}",
                source,
                f"{path}.route_id",
            )

        raw_stop_times = _require_list(
            record["stop_times"], f"{path}.stop_times", source
        )
        if len(raw_stop_times) < 2:
            _fail(
                "trip must contain at least two stop times",
                source,
                f"{path}.stop_times",
            )

        stop_times: list[StopTime] = []
        stop_positions: dict[StopId, int] = {}
        for position, stop_time_item in enumerate(raw_stop_times):
            stop_time_path = f"{path}.stop_times[{position}]"
            stop_time_record = _require_object(stop_time_item, stop_time_path, source)
            _require_keys(
                stop_time_record,
                stop_time_path,
                source,
                required=("stop_id", "arrival", "departure"),
            )

            stop_id = StopId(
                _require_non_empty_string(
                    stop_time_record["stop_id"],
                    f"{stop_time_path}.stop_id",
                    source,
                )
            )
            if stop_id not in stops_by_id:
                _fail(
                    f"trip references unknown stop {stop_id!r}",
                    source,
                    f"{stop_time_path}.stop_id",
                )
            if stop_id in stop_positions:
                _fail(
                    f"trip repeats stop {stop_id!r} "
                    f"(first at position {stop_positions[stop_id]})",
                    source,
                    f"{stop_time_path}.stop_id",
                )
            stop_positions[stop_id] = position

            arrival = _require_time(
                stop_time_record["arrival"],
                f"{stop_time_path}.arrival",
                source,
            )
            departure = _require_time(
                stop_time_record["departure"],
                f"{stop_time_path}.departure",
                source,
            )

            try:
                stop_times.append(
                    StopTime(
                        stop_id=stop_id,
                        arrival=arrival,
                        departure=departure,
                    )
                )
            except DomainValidationError as exc:
                raise TimetableValidationError(
                    str(exc), source=source, path=stop_time_path
                ) from exc

        if trip_id in seen:
            _fail(
                f"duplicate trip id {trip_id!r} (first defined at {seen[trip_id]})",
                source,
                f"{path}.id",
            )
        seen[trip_id] = path

        try:
            trip = Trip(
                trip_id=trip_id,
                route_id=route_id,
                stop_times=tuple(stop_times),
            )
        except DomainValidationError as exc:
            raise TimetableValidationError(str(exc), source=source, path=path) from exc

        if trip.stop_ids != route.stop_ids:
            _fail(
                f"trip stop order must exactly match route {route_id!r}: "
                f"expected {route.stop_ids!r}, got {trip.stop_ids!r}",
                source,
                f"{path}.stop_times",
            )

        trips.append(trip)

    return tuple(trips)


def _require_object(value: object, path: str, source: str | None) -> JsonObject:
    if not isinstance(value, dict):
        _fail(
            f"expected a JSON object, got {type(value).__name__}",
            source,
            path,
        )
    return value


def _require_list(value: object, path: str, source: str | None) -> list[object]:
    if not isinstance(value, list):
        _fail(
            f"expected a JSON array, got {type(value).__name__}",
            source,
            path,
        )
    return value


def _require_keys(
    record: JsonObject,
    path: str,
    source: str | None,
    *,
    required: tuple[str, ...],
    optional: tuple[str, ...] = (),
) -> None:
    allowed = set(required) | set(optional)
    present = set(record)

    missing = sorted(set(required) - present)
    if missing:
        _fail(
            "missing required field(s): " + ", ".join(repr(key) for key in missing),
            source,
            path,
        )

    unexpected = sorted(present - allowed, key=repr)
    if unexpected:
        _fail(
            "unknown field(s): " + ", ".join(repr(key) for key in unexpected),
            source,
            path,
        )


def _require_non_empty_string(value: object, path: str, source: str | None) -> str:
    if not isinstance(value, str):
        _fail(
            f"expected a string, got {type(value).__name__}",
            source,
            path,
        )
    if not value.strip():
        _fail("must not be blank", source, path)
    return value


def _require_non_negative_int(value: object, path: str, source: str | None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _fail(
            f"expected an integer, got {type(value).__name__}",
            source,
            path,
        )
    if value < 0:
        _fail("must not be negative", source, path)
    return value


def _require_time(value: object, path: str, source: str | None) -> int:
    try:
        return parse_time_of_day(value)
    except DomainValidationError as exc:
        raise TimetableValidationError(str(exc), source=source, path=path) from exc


def _fail(message: str, source: str | None, path: str) -> NoReturn:
    raise TimetableValidationError(message, source=source, path=path)
