"""Pure query-outcome reports."""

from collections.abc import Sequence
from dataclasses import dataclass

from public_transport_planner.models import JourneyResult


@dataclass(frozen=True, slots=True)
class QueryOutcomeReport:
    """Aggregate counts for a batch of journey-query results."""

    total: int
    found: int
    direct: int
    one_transfer: int
    no_journey: int
    no_journey_query_ids: tuple[str, ...]


def summarize_query_outcomes(
    results: Sequence[JourneyResult],
) -> QueryOutcomeReport:
    """Return a deterministic summary of journey-query outcomes.

    Found journeys are counted by transfer count. No-journey query IDs retain
    input order.
    """
    found = [result for result in results if result.found]
    no_journey = [result for result in results if result.is_no_journey]

    return QueryOutcomeReport(
        total=len(results),
        found=len(found),
        direct=len([result for result in found if result.transfer_count == 0]),
        one_transfer=len([result for result in found if result.transfer_count == 1]),
        no_journey=len(no_journey),
        no_journey_query_ids=tuple(result.query_id for result in no_journey),
    )
