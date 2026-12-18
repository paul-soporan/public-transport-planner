"""Tests for pure query-outcome summary reports."""

from public_transport_planner.ids import StopId
from public_transport_planner.models import JourneyQuery, Network
from public_transport_planner.planner import find_journey
from public_transport_planner.reporting import (
    QueryOutcomeReport,
    summarize_query_outcomes,
)


def test_report_exact_values_for_sample_queries(sample_network: Network) -> None:
    queries = (
        JourneyQuery("Q1", StopId("S1"), StopId("S3"), 480),
        JourneyQuery("Q2", StopId("S1"), StopId("S7"), 480),
        JourneyQuery("Q3", StopId("S7"), StopId("S1"), 480),
    )
    results = tuple(find_journey(sample_network, query) for query in queries)

    report = summarize_query_outcomes(results)

    assert results[0].trip_ids == ("T1",)
    assert results[1].trip_ids == ("T1", "T5")
    assert results[2].is_no_journey
    assert report == QueryOutcomeReport(
        total=3,
        found=2,
        direct=1,
        one_transfer=1,
        no_journey=1,
        no_journey_query_ids=("Q3",),
    )


def test_empty_report_has_zero_counts() -> None:
    assert summarize_query_outcomes(()) == QueryOutcomeReport(
        total=0,
        found=0,
        direct=0,
        one_transfer=0,
        no_journey=0,
        no_journey_query_ids=(),
    )


def test_report_is_pure_and_preserves_no_journey_input_order(
    sample_network: Network,
) -> None:
    queries = (
        JourneyQuery("Q1", StopId("S1"), StopId("S3"), 480),
        JourneyQuery("Q9", StopId("S7"), StopId("S1"), 480),
        JourneyQuery("Q2", StopId("S1"), StopId("S7"), 480),
        JourneyQuery("Q10", StopId("S7"), StopId("S1"), 480),
    )
    results = [find_journey(sample_network, query) for query in queries]
    snapshot = list(results)

    first_report = summarize_query_outcomes(results)
    second_report = summarize_query_outcomes(results)

    assert first_report == second_report
    assert results == snapshot
    assert first_report.total == 4
    assert first_report.found == 2
    assert first_report.direct == 1
    assert first_report.one_transfer == 1
    assert first_report.no_journey == 2
    assert first_report.no_journey_query_ids == ("Q9", "Q10")
