# Public Transport Planner

A local command-line timetable planner for Topic 14 of the Advanced Python
Programming project. This submission implements the Advanced level, including
the Easy and Medium requirements and the assigned Multiprocessing track.

## Project scope

| Area | Supported behavior |
| --- | --- |
| Network | Up to 20 stops, represented by routes and scheduled trips |
| Timetable | Static, same-day services using `HH:MM` times |
| Journey | Direct service or one transfer |
| Selection | Earliest arrival, with deterministic tie-breaks |
| Data | Local JSON timetable with validation and save/load support |
| Batch processing | Independent journey queries run sequentially or in worker processes |

The planner uses the supplied local timetable. Live vehicle data and external
transit feeds are outside the project scope.

## Requirements checklist

This checklist maps the Topic 14 Advanced requirements to the implementation,
tests and benchmark in this repository. Checked items are implemented and
covered by the test suite; the suite currently contains 208 tests with 100%
statement and branch coverage.

### Scope and boundaries

- [x] Local implementation for up to 20 stops, enforced by `Network` and tested
      at the limit and over it.
- [x] Same-day timetable using explicit minute-of-day values and strict
      `HH:MM` input, with trips contained within one day.
- [x] Required domain concepts `Stop`, `Route`, `Trip` and `Network` are
      modelled as frozen objects with validation and behaviour.
- [x] Bounded local scope: a JSON-backed command-line timetable planner
      supporting direct and one-transfer journey queries.
- [x] Runtime uses only the Python standard library.

### Easy level

- [x] Domain rules live in methods on `Stop`, `Route`, `Trip` and `Network`.
- [x] Small synthetic timetable is provided in `data/sample_network.json` and
      loaded and validated from JSON.
- [x] Direct services are filtered by origin, destination and requested
      departure time, including departures exactly at the requested minute.
- [x] Command-line interface provides `demo`, `query` and
      `set-transfer-buffer` commands; the demo is deterministic and repeatable.
- [x] JSON save and load are implemented in `timetable_io.py`; tests verify
      that loading, saving and reloading preserves domain values and supports a
      full CLI change-and-restore round trip.
- [x] Invalid identifiers, values, JSON structure and unknown stops are
      rejected with useful error messages and nonzero exit status where
      appropriate.

### Medium level

- [x] Journeys with zero or one transfer are enumerated; every candidate is
      direct or has exactly two legs.
- [x] The earliest-arrival journey is selected with documented deterministic
      tie-breaks: fewer transfers, earlier first departure, then trip IDs.
- [x] Useful generator: `Network.iter_trips_from` yields serving trips in
      deterministic departure order; tests cover nonempty, empty and unknown
      stop cases.
- [x] Custom logging/timing decorator: `log_timed_calls` decorates the
      timetable loader, logs calls and successful results, and is tested for
      its result, side effects and exception propagation.
- [x] Pure report with comprehensions: `summarize_query_outcomes` returns
      `QueryOutcomeReport` counts for total, found, direct, one-transfer,
      no-journey and no-journey query IDs while preserving input data and
      ordering.
- [x] Report output and construct rationale are documented: the dataclass
      gives a compact deterministic summary, and list comprehensions express
      filtering and counting declaratively over the results.

### Advanced level: Multiprocessing

- [x] `concurrent.futures.ProcessPoolExecutor` runs independent journey
      queries through the module-level worker `run_journey_task`.
- [x] Entry points are guarded: package execution is protected in `__main__.py`
      and the benchmark uses `if __name__ == "__main__":`.
- [x] Sequential and multiprocessing runs use identical validated `Network` and
      `JourneyQuery` inputs; tests compare every outcome for exact agreement.
- [x] Parallel execution uses two worker processes by default and requires a
      worker count of at least two.
- [x] Worker results return to the parent as `QueryOutcome` values in input
      order, with query-ID checks and explicit handling of per-query validation
      errors.
- [x] Failure and shutdown coverage verifies unexpected worker failure, pool
      cleanup and that a later batch still runs successfully.
- [x] Repeatable benchmark measures 500 and 2,000 generated queries with three
      runs per workload and mode, using a fixed seed for both modes.
- [x] Benchmark inputs are finite generated queries against a deterministic
      20-stop network with four routes and 32 trips, exercising real
      journey-planning computation.
- [x] Timings include pool creation, process startup, work and shutdown;
      median elapsed times and speedup are reported.
- [x] Task ownership and cleanup are documented: each task owns one query and
      immutable network reference, and the executor context manager closes and
      joins processes. Process overhead and measured speedup are reported and
      interpreted.

### Delivery, documentation and testing

- [x] Documented Python 3 version (`3.14` or newer), uv setup, exact run,
      test, lint, type-check and benchmark commands.
- [x] Selected level and supported operations are stated; sample input/output,
      deterministic timing and transfer rules, limitations and design choices
      are documented.
- [x] Third-party tools are declared in `pyproject.toml`; runtime needs no
      third-party packages.
- [x] Domain logic is separated from CLI and file access across `models.py`,
      `planner.py`, `timetable_io.py`, `reporting.py`, `parallel.py` and
      `cli.py`.
- [x] Composition is used for the implemented domain model and service
      relationships.
- [x] Implementation-chosen rules are explicit and deterministic: same-day
      minutes, zero-minute default transfer buffer, stop-level override
      precedence, tie-breaking order and malformed-record rejection are
      documented and tested, with worked sample results.
- [x] Automated checks cover normal workflows, invalid input, boundaries,
      persistence round trips, transfer rules, all Medium features, and the
      Advanced parallel scenario/failure cleanup.
- [x] Test count exceeds the Advanced minimum (at least 10 checks) and enforces
      100% statement and branch coverage.

## Requirements

- [uv](https://docs.astral.sh/uv/)
- Python 3.14 or newer

## Install

From the project root, create or update the uv-managed environment with the
locked dependencies and development tools:

```bash
uv sync
```

## Run the planner

Run the sample demonstration:

```bash
uv run python -m public_transport_planner demo
```

Find the earliest-arriving journey from Central (`S1`) to Museum (`S7`) at or
after 08:00:

```bash
uv run python -m public_transport_planner query --origin S1 --destination S7 --time 08:00
```

Both commands load `data/sample_network.json` by default. Choose another
validated timetable with `--data PATH`. Add `-v` or `--verbose` (before or after
the command) to enable INFO logging for timetable operations on standard
error:

```bash
uv run python -m public_transport_planner --verbose demo
```

### Sample result

The sample timetable contains seven stops, three routes and six trips. The demo
shows direct, one-transfer, no-journey and invalid-query cases. Representative
results are:

```text
Direct query: Central (S1) -> University (S3) departing at or after 08:00
Journey found: Central (S1) -> University (S3), depart 08:00, arrive 08:20, 0 transfer(s)
  Leg 1: route R1 (Line 1), trip T1

One-transfer query: Central (S1) -> Museum (S7) departing at or after 08:00
Journey found: Central (S1) -> Museum (S7), depart 08:00, arrive 08:55, 1 transfer(s)
  Leg 1: route R1 (Line 1), trip T1
  Leg 2: route R3 (Line 3), trip T5
  Transfer at University (S3): 15 min wait
```

A query with no available service returns “No journey found”. Unknown stop IDs
and invalid times are reported as input errors.

### Modify and persist a timetable

Use `set-transfer-buffer` to change the transfer-buffer override for an
existing stop and save the updated JSON back to the same file. The command
loads and validates the timetable first, rejects unknown stops and negative
minutes, and writes the result with `save_network`. Later runs of `demo` and
`query` use the persisted buffer.

Copy the sample before experimenting so the tracked file stays unchanged:

```bash
cp data/sample_network.json /tmp/network.json
uv run python -m public_transport_planner set-transfer-buffer \
  --data /tmp/network.json --stop S3 --minutes 46
uv run python -m public_transport_planner query \
  --data /tmp/network.json --origin S1 --destination S7 --time 08:00
```

The first command prints the updated stop and saved path:

```text
Updated stop S3 (University): transfer buffer 46 min
Saved timetable: /tmp/network.json
  stops: 7
```

The sample one-transfer journeys wait at most 45 minutes at `S3`, so raising
its buffer to 46 minutes makes every available connection invalid and the
later query reports no journey. Lowering the buffer again restores the
connection.

## Timetable and planning rules

The JSON file has required `stops`, `routes` and `trips` arrays, with an
optional top-level `transfer_buffer_minutes` value. Each stop has an `id` and
`name`; each route has an `id`, `name` and ordered `stop_ids`; each trip has an
`id`, `route_id` and ordered `stop_times`. A stop time contains `stop_id`,
`arrival` and `departure` in `HH:MM` format. A stop may define its own transfer
buffer, which takes precedence over the top-level value.

The planner applies these rules:

- A departure exactly at the requested time is eligible.
- The default transfer buffer is zero minutes.
- A transfer connects two different trips at the same stop. The second trip
  must depart at or after the first trip's arrival plus the applicable buffer.
- Every candidate is direct or has exactly two legs. The planner selects the
  earliest arrival. Ties prefer fewer transfers, an earlier first departure,
  then lexicographically ordered trip IDs.
- Trips run in the route's listed direction and stay within the same day.
- Invalid timetable records are rejected with a `TimetableValidationError`.
  The message identifies the source and JSON path when available.

The example timetable is [data/sample_network.json](data/sample_network.json).

## Implementation

- `models.py` defines `Stop`, `Route`, `Trip`, `Network` and the journey query
  and result values. Immutable updates use `Stop.with_transfer_buffer` and
  `Network.with_stop`. `Network.iter_trips_from` is a generator used by the
  planner.
- `planner.py` enumerates direct and one-transfer candidates, then applies the
  selection rules above.
- `timetable_io.py` loads and saves validated JSON. `instrumentation.py`
  provides the logging and timing decorator used by the loader.
- `reporting.py` builds a query-outcome summary with a pure function and list
  comprehensions.
- `parallel.py` runs batches sequentially or with `ProcessPoolExecutor`. Each
  process handles one independent query through the same planner function.
- `cli.py` provides the `demo`, `query` and `set-transfer-buffer` commands.
  `set-transfer-buffer` persists a network change through `save_network`. The
  guarded package entry point is in `__main__.py`.

The process-pool runner returns outcomes in input order. Each worker task
contains one query and calls the same planner function used by sequential
execution. The worker is defined at module scope, and the executor is closed
and joined when a batch finishes. Tests compare sequential and two-worker
results and cover worker failure cleanup.

## Tests and benchmark

`uv sync` installs the development tools (pytest, pytest-cov, Ruff and mypy)
from the dev dependency group. Run the formatter, linter and type checker from
the project root:

```bash
uv run ruff format .
uv run ruff check .
uv run mypy
```

Run the complete test suite from the project root. Coverage is enabled by
default with a configured 100% statement and branch minimum:

```bash
uv run pytest
```

Run a single test file or filter tests by keyword:

```bash
uv run pytest tests/test_planner.py
uv run pytest -k transfer
```

Run the sequential and multiprocessing benchmark:

```bash
uv run python benchmarks/benchmark_queries.py
```

The benchmark generates a deterministic 20-stop network with four routes and
32 trips. It tests workloads of 500 and 2,000 queries, checks exact
sequential/process result equality, and performs three timed runs per workload
and mode. It reports median elapsed times. Each process-pool timing includes
pool creation, process startup, work and shutdown. Process overhead can make a
parallel run slower; speedup is reported for comparison and interpretation.
