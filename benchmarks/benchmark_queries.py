"""Deterministic sequential and two-worker multiprocessing benchmark."""

import argparse
import os
import platform
import random
import statistics
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass

from public_transport_planner.ids import RouteId, StopId, TripId
from public_transport_planner.models import (
    JourneyQuery,
    Network,
    Route,
    Stop,
    StopTime,
    Trip,
)
from public_transport_planner.parallel import QueryOutcome, run_parallel, run_sequential

DEFAULT_SEED = 2026
DEFAULT_SIZES = (500, 2_000)
DEFAULT_RUNS = 3
DEFAULT_WORKERS = 2


def _stop_ids(*stop_ids: str) -> tuple[StopId, ...]:
    """Convert raw stop identifiers to nominal ``StopId`` values."""
    return tuple(StopId(stop_id) for stop_id in stop_ids)


_BENCHMARK_ROUTE_STOPS: tuple[tuple[RouteId, tuple[StopId, ...]], ...] = (
    (RouteId("R1"), _stop_ids("S01", "S02", "S03", "S04", "S05", "S06", "S07")),
    (RouteId("R2"), _stop_ids("S08", "S09", "S10", "S03", "S04", "S11", "S12")),
    (RouteId("R3"), _stop_ids("S13", "S14", "S15", "S05", "S06", "S16", "S17")),
    (RouteId("R4"), _stop_ids("S18", "S19", "S20", "S07", "S01", "S11", "S15")),
)

_BENCHMARK_TRIP_STARTS: tuple[int, ...] = (
    6 * 60,
    8 * 60,
    10 * 60,
    12 * 60,
    14 * 60,
    16 * 60,
    18 * 60,
    20 * 60,
)

_TRAVEL_MINUTES_BETWEEN_STOPS = 4
_DWELL_MINUTES_AT_STOP = 1


class BenchmarkMismatch(RuntimeError):
    """Raised when sequential and parallel benchmark outcomes differ."""


@dataclass(frozen=True, slots=True)
class WorkloadResult:
    """Median timings for one workload size after equality verification."""

    size: int
    sequential_runs: tuple[float, ...]
    parallel_runs: tuple[float, ...]
    sequential_median: float
    parallel_median: float
    speedup: float


def build_benchmark_network() -> Network:
    """Build the deterministic 20-stop benchmark timetable."""
    stops = tuple(
        Stop(stop_id=StopId(f"S{index:02d}"), name=f"Benchmark Stop {index:02d}")
        for index in range(1, 21)
    )

    routes = tuple(
        Route(
            route_id=route_id,
            name=f"Benchmark Line {route_id}",
            stop_ids=stop_ids,
        )
        for route_id, stop_ids in _BENCHMARK_ROUTE_STOPS
    )

    trips: list[Trip] = []
    for route_id, stop_ids in _BENCHMARK_ROUTE_STOPS:
        for run_number, start_minute in enumerate(_BENCHMARK_TRIP_STARTS, start=1):
            clock = start_minute
            stop_times: list[StopTime] = []
            for position, stop_id in enumerate(stop_ids):
                arrival = clock
                departure = (
                    arrival
                    if position == len(stop_ids) - 1
                    else arrival + _DWELL_MINUTES_AT_STOP
                )
                stop_times.append(
                    StopTime(
                        stop_id=stop_id,
                        arrival=arrival,
                        departure=departure,
                    )
                )
                clock = departure + _TRAVEL_MINUTES_BETWEEN_STOPS

            trips.append(
                Trip(
                    trip_id=TripId(f"{route_id}-T{run_number:02d}"),
                    route_id=route_id,
                    stop_times=tuple(stop_times),
                )
            )

    return Network(stops=stops, routes=routes, trips=tuple(trips))


def generate_queries(
    network: Network,
    size: int,
    seed: int,
) -> tuple[JourneyQuery, ...]:
    """Generate ``size`` independent, deterministic journey queries.

    A fresh ``random.Random(seed)`` is used for each workload size, so the same
    seed always produces the same queries and the 500-query workload is a prefix
    of the 2,000-query workload. Origins and destinations are distinct known
    stops, and requested departure times cover the timetable's first-departure
    range.
    """
    if size < 1:
        raise ValueError("workload size must be at least 1")
    if len(network.stops) < 2:
        raise ValueError("benchmark network must contain at least two stops")
    if not network.trips:
        raise ValueError("benchmark network must contain at least one trip")

    stop_ids = tuple(stop.stop_id for stop in network.stops)
    earliest_departure = min(trip.first_departure for trip in network.trips)
    latest_departure = max(trip.first_departure for trip in network.trips)

    rng = random.Random(seed)
    queries: list[JourneyQuery] = []
    for index in range(size):
        origin_index = rng.randrange(len(stop_ids))
        destination_index = rng.randrange(len(stop_ids) - 1)
        if destination_index >= origin_index:
            destination_index += 1

        queries.append(
            JourneyQuery(
                query_id=f"BENCH-{index:06d}",
                origin_stop_id=stop_ids[origin_index],
                destination_stop_id=stop_ids[destination_index],
                requested_departure=rng.randrange(
                    earliest_departure, latest_departure + 1
                ),
            )
        )

    return tuple(queries)


def _outcome_summary(outcome: QueryOutcome) -> str:
    """Return a short diagnostic description of one outcome."""
    if outcome.error is not None:
        return f"error={outcome.error!r}"
    if outcome.result is None:
        return "missing result"
    if outcome.result.is_no_journey:
        return "no journey"
    return f"trip_ids={outcome.result.trip_ids!r}"


def verify_equality(
    network: Network,
    queries: Sequence[JourneyQuery],
    workers: int,
) -> None:
    """Run both modes and raise if any query outcome differs."""
    sequential = run_sequential(network, queries)
    parallel = run_parallel(network, queries, max_workers=workers)

    if len(sequential) != len(parallel):
        raise BenchmarkMismatch(
            "result count differs: "
            f"sequential={len(sequential)}, parallel={len(parallel)}"
        )

    for position, (expected, actual) in enumerate(
        zip(sequential, parallel, strict=True)
    ):
        expected_query_id = queries[position].query_id
        if (
            expected.query_id != expected_query_id
            or actual.query_id != expected_query_id
        ):
            raise BenchmarkMismatch(
                f"query ID mismatch at position {position}: "
                f"input={expected_query_id!r}, "
                f"sequential={expected.query_id!r}, "
                f"parallel={actual.query_id!r}"
            )
        if expected != actual:
            raise BenchmarkMismatch(
                f"query {expected_query_id!r} at position {position} differs: "
                f"sequential {_outcome_summary(expected)}, "
                f"parallel {_outcome_summary(actual)}"
            )


def _measure_sequential(
    network: Network,
    queries: Sequence[JourneyQuery],
) -> float:
    """Return elapsed seconds for one full sequential batch."""
    started = time.perf_counter()
    run_sequential(network, queries)
    return time.perf_counter() - started


def _measure_parallel(
    network: Network,
    queries: Sequence[JourneyQuery],
    workers: int,
) -> float:
    """Return elapsed seconds for one full parallel batch including startup."""
    started = time.perf_counter()
    run_parallel(network, queries, max_workers=workers)
    return time.perf_counter() - started


def _run_workload(
    network: Network,
    size: int,
    *,
    seed: int,
    runs: int,
    workers: int,
) -> WorkloadResult:
    """Verify one workload, run both modes ``runs`` times and return medians."""
    queries = generate_queries(network, size, seed)

    print(f"Workload: {size} queries")
    print("  Verifying exact sequential/parallel result equality...", flush=True)
    verify_equality(network, queries, workers)
    print(
        f"  Verified {len(queries)} query outcomes match exactly.",
        flush=True,
    )

    sequential_runs: list[float] = []
    parallel_runs: list[float] = []
    for run_number in range(1, runs + 1):
        sequential_elapsed = _measure_sequential(network, queries)
        parallel_elapsed = _measure_parallel(network, queries, workers)
        sequential_runs.append(sequential_elapsed)
        parallel_runs.append(parallel_elapsed)
        print(
            f"  run {run_number}: "
            f"sequential {sequential_elapsed:.4f} s, "
            f"parallel {parallel_elapsed:.4f} s",
            flush=True,
        )

    sequential_median = statistics.median(sequential_runs)
    parallel_median = statistics.median(parallel_runs)
    speedup = (
        sequential_median / parallel_median if parallel_median > 0 else float("inf")
    )

    print(f"  sequential median: {sequential_median:.4f} s")
    print(f"  parallel median:   {parallel_median:.4f} s")
    print(f"  speedup:           {speedup:.2f}x (sequential median / parallel median)")
    print()

    return WorkloadResult(
        size=size,
        sequential_runs=tuple(sequential_runs),
        parallel_runs=tuple(parallel_runs),
        sequential_median=sequential_median,
        parallel_median=parallel_median,
        speedup=speedup,
    )


def _print_header(
    network: Network,
    *,
    seed: int,
    sizes: Sequence[int],
    runs: int,
    workers: int,
) -> None:
    print("Public Transport Planner - sequential vs. multiprocessing benchmark")
    print("=" * 72)
    print(f"Python: {platform.python_version()} ({platform.python_implementation()})")
    print(f"Platform: {platform.platform()}")
    print(f"CPU count: {os.cpu_count() if os.cpu_count() is not None else 'unknown'}")
    print(f"Worker processes: {workers}")
    print(f"Seed: {seed}")
    print(f"Workload sizes: {', '.join(str(size) for size in sizes)} queries")
    print(f"Runs per mode per size: {runs}")
    print(
        "Benchmark timetable: "
        f"{len(network.stops)} stops, "
        f"{len(network.routes)} routes, "
        f"{len(network.trips)} trips"
    )
    print("Parallel timing includes pool creation, process startup, work and shutdown.")
    print(
        "Timings vary by machine; speedup is informational and not a "
        "pass/fail condition."
    )
    print()


def _print_summary(results: Sequence[WorkloadResult]) -> None:
    print("Summary")
    print("=" * 72)
    print(
        f"{'queries':>8}  {'sequential median':>20}  "
        f"{'parallel median':>20}  {'speedup':>10}"
    )
    for result in results:
        print(
            f"{result.size:>8}  "
            f"{result.sequential_median:>18.4f} s  "
            f"{result.parallel_median:>18.4f} s  "
            f"{result.speedup:>9.2f}x"
        )
    print()
    print("Equality: every tested query outcome matched exactly.")


def _validate_arguments(args: argparse.Namespace) -> tuple[int, ...]:
    sizes = tuple(args.sizes)
    if len(sizes) < 2:
        raise ValueError("at least two workload sizes are required")
    if len(set(sizes)) != len(sizes):
        raise ValueError("workload sizes must be distinct")
    if any(size < 1 for size in sizes):
        raise ValueError("workload sizes must be positive integers")
    if args.runs < 3:
        raise ValueError("at least three runs per mode are required")
    if args.workers < 2:
        raise ValueError("at least two worker processes are required")
    return sizes


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser for the benchmark."""
    parser = argparse.ArgumentParser(
        description=(
            "Compare sequential and two-worker multiprocessing journey-query "
            "batches on identical deterministic workloads."
        )
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"random seed for workload generation (default: {DEFAULT_SEED})",
    )
    parser.add_argument(
        "--sizes",
        type=int,
        nargs="+",
        default=list(DEFAULT_SIZES),
        metavar="N",
        help=(
            "workload sizes in queries; at least two are required "
            f"(default: {' '.join(str(size) for size in DEFAULT_SIZES)})"
        ),
    )
    parser.add_argument(
        "--runs",
        type=int,
        default=DEFAULT_RUNS,
        help=f"runs per mode per size (default: {DEFAULT_RUNS})",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=DEFAULT_WORKERS,
        help=f"worker process count (default: {DEFAULT_WORKERS})",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the benchmark and return a process exit status."""
    args = build_parser().parse_args(argv)

    try:
        sizes = _validate_arguments(args)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    network = build_benchmark_network()
    _print_header(
        network,
        seed=args.seed,
        sizes=sizes,
        runs=args.runs,
        workers=args.workers,
    )

    results: list[WorkloadResult] = []
    for size in sizes:
        try:
            result = _run_workload(
                network,
                size,
                seed=args.seed,
                runs=args.runs,
                workers=args.workers,
            )
        except BenchmarkMismatch as exc:
            print(f"FAILED: {exc}", file=sys.stderr)
            return 1
        results.append(result)

    _print_summary(results)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
