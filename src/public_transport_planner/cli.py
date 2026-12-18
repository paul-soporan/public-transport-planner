"""Command-line interface for the Public Transport Planner."""

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from public_transport_planner import __version__
from public_transport_planner.ids import StopId
from public_transport_planner.models import (
    DomainValidationError,
    JourneyQuery,
    JourneyResult,
    Network,
    format_time_of_day,
    parse_time_of_day,
)
from public_transport_planner.planner import find_journey
from public_transport_planner.reporting import summarize_query_outcomes
from public_transport_planner.timetable_io import (
    TimetableValidationError,
    load_network,
    save_network,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_PATH = PROJECT_ROOT / "data" / "sample_network.json"

EXIT_OK = 0
EXIT_INVALID_INPUT = 2
EXIT_FAILURE = 1

DEMO_QUERIES: tuple[tuple[str, JourneyQuery], ...] = (
    ("Direct query", JourneyQuery("Q1", StopId("S1"), StopId("S3"), 8 * 60)),
    ("One-transfer query", JourneyQuery("Q2", StopId("S1"), StopId("S7"), 8 * 60)),
    ("No-journey query", JourneyQuery("Q3", StopId("S7"), StopId("S1"), 8 * 60)),
)

DEMO_INVALID_QUERY = JourneyQuery("Q4", StopId("S1"), StopId("S99"), 8 * 60)

DESCRIPTION = (
    "Public Transport Planner command-line interface. Run 'demo' for a "
    "deterministic sample journey, 'query' for one journey request, or "
    "'set-transfer-buffer' to modify and save a timetable."
)


def _parse_time_argument(text: str) -> int:
    """Convert an ``HH:MM`` argument to minutes or raise an argparse error."""
    try:
        return parse_time_of_day(text)
    except DomainValidationError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _add_verbose_argument(
    parser: argparse.ArgumentParser,
    *,
    subcommand: bool = False,
) -> None:
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        default=argparse.SUPPRESS if subcommand else False,
        help="enable INFO logging for timetable operations",
    )


def _configure_logging(verbose: bool) -> None:
    if verbose:
        logging.basicConfig(
            level=logging.INFO,
            format="%(levelname)s:%(name)s:%(message)s",
        )


def _add_data_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--data",
        default=str(DEFAULT_DATA_PATH),
        metavar="PATH",
        help=f"timetable JSON file to load (default: {DEFAULT_DATA_PATH})",
    )


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser for the package."""
    parser = argparse.ArgumentParser(
        prog="public_transport_planner",
        description=DESCRIPTION,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    _add_verbose_argument(parser)

    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    demo_parser = subparsers.add_parser(
        "demo",
        help="run the deterministic sample demonstration",
        description=(
            "Load the sample timetable and show a network overview, a direct "
            "journey, a one-transfer journey, a no-journey outcome, a rejected "
            "invalid query and the pure query-outcome report."
        ),
    )
    _add_data_argument(demo_parser)
    _add_verbose_argument(demo_parser, subcommand=True)
    demo_parser.add_argument(
        "--no-report",
        action="store_true",
        help="skip the query-outcome report",
    )

    query_parser = subparsers.add_parser(
        "query",
        help="find the earliest-arriving journey for one request",
        description=(
            "Find the earliest-arriving direct or one-transfer journey between "
            "two known stops, departing at or after the requested time."
        ),
    )
    _add_data_argument(query_parser)
    _add_verbose_argument(query_parser, subcommand=True)
    query_parser.add_argument(
        "--origin",
        required=True,
        metavar="STOP_ID",
        help="origin stop ID",
    )
    query_parser.add_argument(
        "--destination",
        required=True,
        metavar="STOP_ID",
        help="destination stop ID",
    )
    query_parser.add_argument(
        "--time",
        required=True,
        type=_parse_time_argument,
        metavar="HH:MM",
        help="requested departure time on the same day",
    )

    buffer_parser = subparsers.add_parser(
        "set-transfer-buffer",
        help="change a stop's transfer buffer and save the timetable",
        description=(
            "Load the timetable, set the transfer-buffer override for an "
            "existing stop and write the updated network back to the same JSON "
            "file so later runs use the change."
        ),
    )
    _add_data_argument(buffer_parser)
    _add_verbose_argument(buffer_parser, subcommand=True)
    buffer_parser.add_argument(
        "--stop",
        dest="stop_id",
        required=True,
        metavar="STOP_ID",
        help="identifier of an existing stop",
    )
    buffer_parser.add_argument(
        "--minutes",
        required=True,
        type=int,
        metavar="MINUTES",
        help="non-negative transfer buffer override in minutes",
    )

    return parser


def _stop_label(network: Network, stop_id: StopId) -> str:
    """Return a human-readable ``Name (ID)`` label for a known stop."""
    stop = network.get_stop(stop_id)
    return f"{stop.name} ({stop.stop_id})"


def _format_itinerary(network: Network, result: JourneyResult) -> list[str]:
    """Return the display lines for one journey or no-journey result."""
    if result.is_no_journey:
        return [f"No journey found: {result.reason}"]

    departure = result.legs[0].departure
    arrival = result.legs[-1].arrival

    lines = [
        (
            "Journey found: "
            f"{_stop_label(network, result.legs[0].board_stop_id)} -> "
            f"{_stop_label(network, result.legs[-1].alight_stop_id)}, "
            f"depart {format_time_of_day(departure)}, "
            f"arrive {format_time_of_day(arrival)}, "
            f"{result.transfer_count} transfer(s)"
        )
    ]

    for index, leg in enumerate(result.legs, start=1):
        route = network.get_route(leg.route_id)
        lines.append(
            f"  Leg {index}: route {route.route_id} ({route.name}), trip {leg.trip_id}"
        )
        lines.append(
            f"    board {_stop_label(network, leg.board_stop_id)} "
            f"at {format_time_of_day(leg.departure)}"
        )
        lines.append(
            f"    alight {_stop_label(network, leg.alight_stop_id)} "
            f"at {format_time_of_day(leg.arrival)}"
        )

    for first, second in zip(result.legs, result.legs[1:], strict=False):
        wait_minutes = second.departure - first.arrival
        lines.append(
            f"  Transfer at {_stop_label(network, first.alight_stop_id)}: "
            f"{wait_minutes} min wait"
        )

    return lines


def _query_heading(network: Network, query: JourneyQuery) -> str:
    return (
        f"{_stop_label(network, query.origin_stop_id)} -> "
        f"{_stop_label(network, query.destination_stop_id)} "
        f"departing at or after {query.requested_departure_text}"
    )


def _print_network_overview(network: Network) -> None:
    print("Network overview")
    print(f"  stops: {len(network.stops)}")
    print(f"  routes: {len(network.routes)}")
    print(f"  trips: {len(network.trips)}")
    print(f"  default transfer buffer: {network.default_transfer_buffer_minutes} min")
    print()

    print(f"Stops ({len(network.stops)}):")
    for stop in network.stops:
        print(f"  {stop.stop_id} {stop.name}")

    print()
    print(f"Routes ({len(network.routes)}):")
    for route in network.routes:
        stop_path = " -> ".join(route.stop_ids)
        print(f"  {route.route_id} {route.name}: {stop_path}")

    print()
    print(f"Trips ({len(network.trips)}):")
    print("  " + ", ".join(trip.trip_id for trip in network.trips))


def _invalid_demo_query(network: Network) -> JourneyQuery:
    """Return a demo query whose destination is absent from ``network``."""
    destination = DEMO_INVALID_QUERY.destination_stop_id
    while network.find_stop(destination) is not None:
        destination = StopId(f"{destination}_")
    return JourneyQuery(
        query_id=DEMO_INVALID_QUERY.query_id,
        origin_stop_id=DEMO_INVALID_QUERY.origin_stop_id,
        destination_stop_id=destination,
        requested_departure=DEMO_INVALID_QUERY.requested_departure,
    )


def _run_demo(args: argparse.Namespace) -> int:
    """Run the deterministic sample demonstration."""
    network = load_network(args.data)

    print("Public Transport Planner demo")
    print(f"Data: {args.data}")
    print()

    _print_network_overview(network)
    print()

    results: list[JourneyResult] = []
    for title, query in DEMO_QUERIES:
        print(f"{title}: {_query_heading(network, query)}")
        result = find_journey(network, query)
        results.append(result)
        for line in _format_itinerary(network, result):
            print(line)
        print()

    invalid_query = _invalid_demo_query(network)
    print(
        "Invalid query: "
        f"S1 -> {invalid_query.destination_stop_id} "
        f"departing at or after "
        f"{invalid_query.requested_departure_text}"
    )
    try:
        find_journey(network, invalid_query)
    except DomainValidationError as exc:
        print(f"Rejected query: {exc}")
    else:
        print("error: demo validation check failed", file=sys.stderr)
        return EXIT_FAILURE
    print()

    if not args.no_report:
        report = summarize_query_outcomes(results)
        print("Query outcome report")
        print(f"  {report}")

    return EXIT_OK


def _run_query(args: argparse.Namespace) -> int:
    """Answer one journey query supplied on the command line."""
    network = load_network(args.data)
    query = JourneyQuery(
        query_id="CLI",
        origin_stop_id=StopId(args.origin),
        destination_stop_id=StopId(args.destination),
        requested_departure=args.time,
    )

    try:
        result = find_journey(network, query)
    except DomainValidationError as exc:
        print(f"Rejected query: {exc}", file=sys.stderr)
        return EXIT_INVALID_INPUT

    print(f"Query: {_query_heading(network, query)}")
    for line in _format_itinerary(network, result):
        print(line)
    return EXIT_OK


def _run_set_transfer_buffer(args: argparse.Namespace) -> int:
    """Change one stop's transfer buffer and persist the updated network."""
    network = load_network(args.data)
    stop_id = StopId(args.stop_id)
    try:
        updated_stop = network.get_stop(stop_id).with_transfer_buffer(args.minutes)
        updated_network = network.with_stop(updated_stop)
    except DomainValidationError as exc:
        print(f"Rejected buffer: {exc}", file=sys.stderr)
        return EXIT_INVALID_INPUT

    try:
        save_network(updated_network, args.data)
    except OSError as exc:
        print(f"error: could not save timetable: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    print(
        f"Updated stop {updated_stop.stop_id} ({updated_stop.name}): "
        f"transfer buffer {updated_stop.transfer_buffer_minutes} min"
    )
    print(f"Saved timetable: {args.data}")
    print(f"  stops: {len(updated_network.stops)}")
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command-line entry point and return an exit status."""
    parser = build_parser()
    args = parser.parse_args(argv)
    _configure_logging(args.verbose)

    if args.command is None:
        parser.print_help()
        return EXIT_OK

    try:
        if args.command == "demo":
            return _run_demo(args)
        if args.command == "set-transfer-buffer":
            return _run_set_transfer_buffer(args)
        return _run_query(args)
    except TimetableValidationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_INVALID_INPUT
