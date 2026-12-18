"""Sequential and process-pool batch journey execution."""

from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

from public_transport_planner.models import (
    DomainValidationError,
    JourneyQuery,
    JourneyResult,
    Network,
)
from public_transport_planner.planner import find_journey


@dataclass(frozen=True, slots=True)
class JourneyTask:
    """One serializable work item: a validated network and one query."""

    network: Network
    query: JourneyQuery

    def __post_init__(self) -> None:
        if not isinstance(self.network, Network):
            raise TypeError(
                "JourneyTask.network must be a Network, got "
                f"{type(self.network).__name__}"
            )
        if not isinstance(self.query, JourneyQuery):
            raise TypeError(
                "JourneyTask.query must be a JourneyQuery, got "
                f"{type(self.query).__name__}"
            )

    @property
    def query_id(self) -> str:
        """Return the stable ID that identifies this task's query."""
        return self.query.query_id


@dataclass(frozen=True, slots=True)
class QueryOutcome:
    """The parent-visible outcome of one query.

    Exactly one of ``result`` and ``error`` is present. A no-journey result is
    a successful :class:`JourneyResult` value with ``error=None``. A known
    per-query validation failure is represented by ``result=None`` and a
    non-empty error message.
    """

    query_id: str
    result: JourneyResult | None
    error: str | None

    def __post_init__(self) -> None:
        if not isinstance(self.query_id, str) or not self.query_id.strip():
            raise ValueError("QueryOutcome.query_id must be a non-empty string")
        if self.result is not None and not isinstance(self.result, JourneyResult):
            raise TypeError(
                "QueryOutcome.result must be a JourneyResult or None, got "
                f"{type(self.result).__name__}"
            )
        if self.error is not None and not isinstance(self.error, str):
            raise TypeError(
                "QueryOutcome.error must be a string or None, got "
                f"{type(self.error).__name__}"
            )
        if (self.result is None) == (self.error is None):
            raise ValueError("QueryOutcome must carry exactly one of result or error")
        if self.error is not None and not self.error.strip():
            raise ValueError("QueryOutcome.error must not be empty")
        if self.result is not None and self.result.query_id != self.query_id:
            raise ValueError(
                f"QueryOutcome.query_id {self.query_id!r} does not match "
                f"result.query_id {self.result.query_id!r}"
            )


def run_journey_task(task: JourneyTask) -> QueryOutcome:
    """Return the outcome of one journey query."""
    if not isinstance(task, JourneyTask):
        raise TypeError(
            f"run_journey_task requires a JourneyTask, got {type(task).__name__}"
        )

    try:
        result = find_journey(task.network, task.query)
    except DomainValidationError as exc:
        return QueryOutcome(
            query_id=task.query_id,
            result=None,
            error=str(exc),
        )
    return QueryOutcome(
        query_id=task.query_id,
        result=result,
        error=None,
    )


def run_sequential(
    network: Network,
    queries: Sequence[JourneyQuery],
) -> tuple[QueryOutcome, ...]:
    """Run every query in the parent process."""
    tasks = _build_tasks(network, queries)
    outcomes = tuple(run_journey_task(task) for task in tasks)
    _check_outcome_order(tasks, outcomes)
    return outcomes


def run_parallel(
    network: Network,
    queries: Sequence[JourneyQuery],
    *,
    max_workers: int = 2,
) -> tuple[QueryOutcome, ...]:
    """Run independent queries in a process pool, preserving input order.

    The executor is created inside this function and managed by a context
    manager, so process startup and shutdown are included in any surrounding
    timer and the pool is reliably closed and joined on success or failure.
    Results come from ``executor.map`` in task-input order; the query ID on
    each outcome is checked as a stable diagnostic identity.
    """
    if isinstance(max_workers, bool) or not isinstance(max_workers, int):
        raise TypeError(
            f"max_workers must be an integer, got {type(max_workers).__name__}"
        )
    if max_workers < 2:
        raise ValueError("max_workers must be at least 2")

    tasks = _build_tasks(network, queries)
    if not tasks:
        return ()

    with ProcessPoolExecutor(max_workers=max_workers) as executor:
        outcomes = tuple(executor.map(run_journey_task, tasks))

    _check_outcome_order(tasks, outcomes)
    return outcomes


def _build_tasks(
    network: Network,
    queries: Sequence[JourneyQuery],
) -> tuple[JourneyTask, ...]:
    """Build one task per query after validating the batch contract."""
    if not isinstance(network, Network):
        raise TypeError(f"network must be a Network, got {type(network).__name__}")
    if isinstance(queries, (str, bytes)):
        raise TypeError("queries must be a sequence of JourneyQuery values")

    tasks: list[JourneyTask] = []
    seen_query_ids: set[str] = set()
    for index, query in enumerate(queries):
        if not isinstance(query, JourneyQuery):
            raise TypeError(
                f"queries[{index}] must be a JourneyQuery, got {type(query).__name__}"
            )
        if query.query_id in seen_query_ids:
            raise ValueError(f"duplicate query id {query.query_id!r} in batch")
        seen_query_ids.add(query.query_id)
        tasks.append(JourneyTask(network=network, query=query))
    return tuple(tasks)


def _check_outcome_order(
    tasks: tuple[JourneyTask, ...],
    outcomes: tuple[QueryOutcome, ...],
) -> None:
    """Raise if a worker returned a result for the wrong task position."""
    if len(outcomes) != len(tasks):
        raise RuntimeError(f"expected {len(tasks)} query outcomes, got {len(outcomes)}")
    for position, (task, outcome) in enumerate(zip(tasks, outcomes, strict=True)):
        if outcome.query_id != task.query_id:
            raise RuntimeError(
                f"outcome at position {position} has query id "
                f"{outcome.query_id!r}, expected {task.query_id!r}"
            )
