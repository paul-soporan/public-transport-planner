"""Tests for the logging instrumentation decorator."""

import logging

import pytest

from public_transport_planner.instrumentation import log_timed_calls


def test_preserves_return_value_and_logs_call_and_return(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    @log_timed_calls
    def add(left: int, right: int) -> int:
        """Return the sum of two integers."""
        return left + right

    timings = iter((10.0, 10.25))

    def fake_perf_counter() -> float:
        return next(timings)

    monkeypatch.setattr(
        "public_transport_planner.instrumentation.perf_counter",
        fake_perf_counter,
    )

    with caplog.at_level(logging.INFO, logger=__name__):
        result = add(2, 3)

    assert result == 5
    assert add.__name__ == "add"
    assert add.__doc__ == "Return the sum of two integers."
    assert len(caplog.messages) == 2
    call_message, return_message = caplog.messages
    assert "calling" in call_message
    assert add.__qualname__ in call_message
    assert add.__qualname__ in return_message
    assert "returned int" in return_message
    assert "250" in return_message
    assert "ms" in return_message


def test_exception_propagates_without_a_success_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    @log_timed_calls
    def fail() -> None:
        raise ValueError("boom")

    with (
        caplog.at_level(logging.INFO, logger=__name__),
        pytest.raises(ValueError, match="boom"),
    ):
        fail()

    assert len(caplog.messages) == 1
    assert "calling" in caplog.messages[0]
    assert fail.__qualname__ in caplog.messages[0]
