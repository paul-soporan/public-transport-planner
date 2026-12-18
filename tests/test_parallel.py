"""Tests for sequential and two-worker batch journey queries."""

import pytest

from public_transport_planner.ids import StopId
from public_transport_planner.models import JourneyQuery, JourneyResult, Network
from public_transport_planner.parallel import (
    JourneyTask,
    QueryOutcome,
    _check_outcome_order,
    run_journey_task,
    run_parallel,
    run_sequential,
)

SAMPLE_QUERIES = (
    JourneyQuery("Q1", StopId("S1"), StopId("S3"), 480),
    JourneyQuery("Q2", StopId("S1"), StopId("S7"), 480),
    JourneyQuery("Q3", StopId("S7"), StopId("S1"), 480),
)


class _RaisingNetwork(Network):
    def validate_query(self, query: JourneyQuery) -> JourneyQuery:
        if query.query_id == "BOOM":
            raise RuntimeError("simulated unexpected worker failure")
        return super().validate_query(query)


def _as_raising(network: Network) -> _RaisingNetwork:
    return _RaisingNetwork(
        stops=network.stops,
        routes=network.routes,
        trips=network.trips,
        default_transfer_buffer_minutes=network.default_transfer_buffer_minutes,
    )


def test_two_worker_results_match_sequential_exactly(
    sample_network: Network,
) -> None:
    sequential = run_sequential(sample_network, SAMPLE_QUERIES)
    parallel = run_parallel(sample_network, SAMPLE_QUERIES, max_workers=2)

    assert len(parallel) == len(SAMPLE_QUERIES)
    assert parallel == sequential
    assert tuple(outcome.query_id for outcome in parallel) == tuple(
        query.query_id for query in SAMPLE_QUERIES
    )
    assert all(outcome.error is None for outcome in parallel)


def test_expected_query_error_is_isolated_and_next_batch_runs(
    sample_network: Network,
) -> None:
    queries = (
        JourneyQuery("Q1", StopId("S1"), StopId("S3"), 480),
        JourneyQuery("BAD", StopId("S99"), StopId("S3"), 480),
        JourneyQuery("Q2", StopId("S1"), StopId("S7"), 480),
    )

    sequential = run_sequential(sample_network, queries)
    parallel = run_parallel(sample_network, queries, max_workers=2)

    assert parallel == sequential
    assert tuple(outcome.query_id for outcome in parallel) == ("Q1", "BAD", "Q2")
    assert parallel[0].error is None
    assert parallel[2].error is None
    assert parallel[1].result is None
    assert parallel[1].error is not None
    assert "unknown stop" in parallel[1].error
    assert "S99" in parallel[1].error

    later = run_parallel(
        sample_network,
        (JourneyQuery("Q3", StopId("S1"), StopId("S3"), 480),),
        max_workers=2,
    )
    later_result = later[0].result
    assert later_result is not None
    assert later_result.trip_ids == ("T1",)
    assert later[0].error is None


def test_batch_contract_error_raises_before_any_pool_is_used(
    sample_network: Network,
) -> None:
    duplicate_queries = (
        JourneyQuery("DUP", StopId("S1"), StopId("S3"), 480),
        JourneyQuery("DUP", StopId("S1"), StopId("S7"), 480),
    )

    with pytest.raises(ValueError, match="duplicate"):
        run_sequential(sample_network, duplicate_queries)
    with pytest.raises(ValueError, match="duplicate"):
        run_parallel(sample_network, duplicate_queries, max_workers=2)

    later = run_parallel(
        sample_network,
        (JourneyQuery("Q1", StopId("S1"), StopId("S3"), 480),),
        max_workers=2,
    )
    later_result = later[0].result
    assert later_result is not None
    assert later_result.trip_ids == ("T1",)
    assert later[0].error is None


def test_unexpected_worker_failure_raises_and_next_batch_runs(
    sample_network: Network,
) -> None:
    network = _as_raising(sample_network)
    queries = (
        JourneyQuery("Q1", StopId("S1"), StopId("S3"), 480),
        JourneyQuery("BOOM", StopId("S1"), StopId("S3"), 480),
        JourneyQuery("Q2", StopId("S1"), StopId("S7"), 480),
    )

    with pytest.raises(RuntimeError, match="simulated"):
        run_sequential(network, queries)
    with pytest.raises(RuntimeError, match="simulated"):
        run_parallel(network, queries, max_workers=2)

    later = run_parallel(
        sample_network,
        (
            JourneyQuery("Q3", StopId("S1"), StopId("S3"), 480),
            JourneyQuery("Q4", StopId("S1"), StopId("S7"), 480),
        ),
        max_workers=2,
    )
    first = later[0].result
    second = later[1].result
    assert first is not None
    assert second is not None
    assert first.trip_ids == ("T1",)
    assert second.trip_ids == ("T1", "T5")
    assert all(outcome.error is None for outcome in later)


def test_empty_batches_return_empty_outcomes(sample_network: Network) -> None:
    assert run_sequential(sample_network, ()) == ()
    assert run_parallel(sample_network, (), max_workers=2) == ()


def test_run_sequential_rejects_non_network() -> None:
    with pytest.raises(TypeError, match="network"):
        run_sequential("not a network", ())  # type: ignore[arg-type]


def test_run_sequential_rejects_non_iterable_queries(
    sample_network: Network,
) -> None:
    with pytest.raises(TypeError, match="queries"):
        run_sequential(sample_network, "not queries")  # type: ignore[arg-type]


def test_run_sequential_rejects_non_query_items(sample_network: Network) -> None:
    with pytest.raises(TypeError, match="JourneyQuery"):
        run_sequential(sample_network, (object(),))  # type: ignore[arg-type]


@pytest.mark.parametrize("max_workers", [True, "2"])
def test_run_parallel_rejects_non_integer_worker_count(
    sample_network: Network,
    max_workers: object,
) -> None:
    with pytest.raises(TypeError, match="max_workers"):
        run_parallel(
            sample_network,
            (),
            max_workers=max_workers,  # type: ignore[arg-type]
        )


def test_run_parallel_rejects_single_worker(sample_network: Network) -> None:
    with pytest.raises(ValueError, match="at least 2"):
        run_parallel(sample_network, (), max_workers=1)


def test_journey_task_rejects_non_network() -> None:
    query = JourneyQuery("Q1", StopId("S1"), StopId("S3"), 480)
    with pytest.raises(TypeError, match="network"):
        JourneyTask("not a network", query)  # type: ignore[arg-type]


def test_journey_task_rejects_non_query(sample_network: Network) -> None:
    with pytest.raises(TypeError, match="query"):
        JourneyTask(sample_network, "not a query")  # type: ignore[arg-type]


def test_query_outcome_rejects_blank_query_id() -> None:
    with pytest.raises(ValueError, match="query_id"):
        QueryOutcome("", None, "error")


def test_query_outcome_rejects_non_result_value() -> None:
    with pytest.raises(TypeError, match="result"):
        QueryOutcome("Q1", object(), None)  # type: ignore[arg-type]


def test_query_outcome_rejects_non_string_error() -> None:
    with pytest.raises(TypeError, match="error"):
        QueryOutcome("Q1", None, object())  # type: ignore[arg-type]


def test_query_outcome_requires_result_or_error() -> None:
    with pytest.raises(ValueError, match="exactly one"):
        QueryOutcome("Q1", None, None)


def test_query_outcome_rejects_result_and_error_together() -> None:
    with pytest.raises(ValueError, match="exactly one"):
        QueryOutcome(
            "Q1",
            JourneyResult.no_journey("Q1", "stub"),
            "error",
        )


def test_query_outcome_rejects_blank_error() -> None:
    with pytest.raises(ValueError, match="error"):
        QueryOutcome("Q1", None, "   ")


def test_query_outcome_rejects_mismatched_result_query_id() -> None:
    with pytest.raises(ValueError, match="does not match"):
        QueryOutcome(
            "Q2",
            JourneyResult.no_journey("Q1", "stub"),
            None,
        )


def test_run_journey_task_rejects_non_task_values() -> None:
    with pytest.raises(TypeError, match="JourneyTask"):
        run_journey_task("not a task")  # type: ignore[arg-type]


def test_outcome_order_check_rejects_wrong_count(sample_network: Network) -> None:
    task = JourneyTask(
        sample_network,
        JourneyQuery("Q1", StopId("S1"), StopId("S3"), 480),
    )

    with pytest.raises(RuntimeError, match="expected 1"):
        _check_outcome_order((task,), ())


def test_outcome_order_check_rejects_wrong_id(sample_network: Network) -> None:
    task = JourneyTask(
        sample_network,
        JourneyQuery("Q1", StopId("S1"), StopId("S3"), 480),
    )
    wrong_outcome = QueryOutcome(
        query_id="OTHER",
        result=JourneyResult.no_journey("OTHER", "stub"),
        error=None,
    )

    with pytest.raises(RuntimeError, match="position"):
        _check_outcome_order((task,), (wrong_outcome,))
