"""Focused tests for the argparse CLI and deterministic demo."""

import json
import logging
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from public_transport_planner.cli import EXIT_FAILURE, main
from public_transport_planner.ids import StopId
from public_transport_planner.models import JourneyQuery
from public_transport_planner.timetable_io import load_network

type CliRunner = Callable[[list[str]], tuple[int, str, str]]


@pytest.fixture
def run_cli(capsys: pytest.CaptureFixture[str]) -> CliRunner:
    """Return a helper that runs the CLI in-process and captures its streams."""

    def invoke(argv: list[str]) -> tuple[int, str, str]:
        exit_code = main(argv)
        captured = capsys.readouterr()
        return exit_code, captured.out, captured.err

    return invoke


@pytest.fixture
def copied_network(sample_network_path: Path, tmp_path: Path) -> Path:
    """Return a temporary copy of the sample timetable."""
    data_path = tmp_path / "network.json"
    data_path.write_text(
        sample_network_path.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    return data_path


def run_module(
    args: list[str],
    *,
    environment: dict[str, str],
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "public_transport_planner", *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
        env=environment,
    )


def test_demo_shows_all_required_sections(run_cli: CliRunner) -> None:
    exit_code, output, error = run_cli(["demo"])

    assert exit_code == 0
    assert error == ""
    assert "Network overview" in output
    assert "Central" in output
    assert "R1" in output
    assert "Line 1" in output

    assert "Direct query:" in output
    assert "T1" in output
    assert "08:20" in output

    assert "One-transfer query:" in output
    assert "R3" in output
    assert "T5" in output
    assert "Transfer at University" in output
    assert "15 min" in output

    assert "No-journey query:" in output
    assert "No journey found:" in output
    assert "Rejected query:" in output
    assert "S99" in output
    assert "Query outcome report" in output
    assert "QueryOutcomeReport" in output
    assert "total=3" in output
    assert "found=2" in output
    assert "Q3" in output


def test_demo_no_report_skips_report(run_cli: CliRunner) -> None:
    exit_code, output, _ = run_cli(["demo", "--no-report"])

    assert exit_code == 0
    assert "One-transfer query:" in output
    assert "Query outcome report" not in output
    assert "QueryOutcomeReport" not in output


def test_demo_reports_failure_when_validation_check_does_not_raise(
    monkeypatch: pytest.MonkeyPatch,
    run_cli: CliRunner,
) -> None:
    valid_query = JourneyQuery("Q4", StopId("S1"), StopId("S3"), 8 * 60)

    def valid_demo_query(*args: object) -> JourneyQuery:
        return valid_query

    monkeypatch.setattr(
        "public_transport_planner.cli._invalid_demo_query",
        valid_demo_query,
    )
    exit_code, output, error = run_cli(["demo", "--no-report"])

    assert exit_code == EXIT_FAILURE
    assert "Rejected query:" not in output
    assert "demo validation check failed" in error


def test_demo_uses_an_absent_stop_with_custom_data(
    sample_network_path: Path,
    tmp_path: Path,
    run_cli: CliRunner,
) -> None:
    document = json.loads(sample_network_path.read_text(encoding="utf-8"))
    document["stops"].append({"id": "S99", "name": "Existing Stop"})
    data_path = tmp_path / "network.json"
    data_path.write_text(json.dumps(document), encoding="utf-8")

    exit_code, output, error = run_cli(["demo", "--data", str(data_path)])

    assert exit_code == 0
    assert error == ""
    assert "Invalid query:" in output
    assert "S99_" in output
    assert "Rejected query:" in output
    assert "unknown stop" in output


def test_direct_query(run_cli: CliRunner) -> None:
    exit_code, output, error = run_cli(
        ["query", "--origin", "S1", "--destination", "S3", "--time", "08:00"]
    )

    assert exit_code == 0
    assert error == ""
    assert "Journey found:" in output
    assert "T1" in output
    assert "08:20" in output
    assert "0 transfer" in output


def test_one_transfer_query(run_cli: CliRunner) -> None:
    exit_code, output, _ = run_cli(
        ["query", "--origin", "S1", "--destination", "S7", "--time", "08:00"]
    )

    assert exit_code == 0
    assert "T1" in output
    assert "T5" in output
    assert "1 transfer" in output
    assert "Transfer at University" in output
    assert "15 min" in output


def test_no_journey_is_a_successful_query(run_cli: CliRunner) -> None:
    exit_code, output, error = run_cli(
        ["query", "--origin", "S7", "--destination", "S1", "--time", "08:00"]
    )

    assert exit_code == 0
    assert error == ""
    assert "No journey found:" in output
    assert "Museum" in output
    assert "Central" in output


def test_unknown_stop_is_rejected_with_nonzero_status(run_cli: CliRunner) -> None:
    exit_code, output, error = run_cli(
        ["query", "--origin", "S1", "--destination", "S99", "--time", "08:00"]
    )

    assert exit_code == 2
    assert output == ""
    assert "Rejected query:" in error
    assert "unknown stop" in error
    assert "S99" in error


def test_invalid_time_is_rejected_by_argparse(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as raised:
        main(
            [
                "query",
                "--origin",
                "S1",
                "--destination",
                "S3",
                "--time",
                "8:00",
            ]
        )

    captured = capsys.readouterr()
    assert raised.value.code == 2
    assert "expected HH:MM" in captured.err


def test_no_command_prints_help(run_cli: CliRunner) -> None:
    exit_code, output, error = run_cli([])

    assert exit_code == 0
    assert error == ""
    assert "usage: public_transport_planner" in output


def test_timetable_load_error_returns_usage_status(
    tmp_path: Path,
    run_cli: CliRunner,
) -> None:
    missing_path = tmp_path / "missing.json"
    exit_code, output, error = run_cli(
        [
            "query",
            "--data",
            str(missing_path),
            "--origin",
            "S1",
            "--destination",
            "S3",
            "--time",
            "08:00",
        ]
    )

    assert exit_code == 2
    assert output == ""
    assert "error:" in error
    assert "file not found" in error


@pytest.mark.parametrize(
    "argv",
    [
        pytest.param(["--verbose", "demo", "--no-report"], id="leading"),
        pytest.param(["demo", "--verbose", "--no-report"], id="trailing"),
    ],
)
def test_verbose_flag_configures_info_logging(
    argv: list[str],
    monkeypatch: pytest.MonkeyPatch,
    run_cli: CliRunner,
) -> None:
    calls: list[dict[str, object]] = []

    def capture_basic_config(**kwargs: object) -> None:
        calls.append(kwargs)

    monkeypatch.setattr(
        "public_transport_planner.cli.logging.basicConfig",
        capture_basic_config,
    )

    exit_code, _, error = run_cli(argv)

    assert exit_code == 0
    assert error == ""
    assert calls == [
        {
            "level": logging.INFO,
            "format": "%(levelname)s:%(name)s:%(message)s",
        }
    ]


def test_python_m_module_demo_runs(
    project_root: Path,
    module_environment: dict[str, str],
) -> None:
    result = run_module(
        ["demo"],
        environment=module_environment,
        cwd=project_root,
    )

    assert result.returncode == 0, result.stderr
    assert "Public Transport Planner demo" in result.stdout
    assert "One-transfer query:" in result.stdout


def test_verbose_flag_prints_instrumentation_logs(
    project_root: Path,
    module_environment: dict[str, str],
) -> None:
    result = run_module(
        ["demo", "--verbose", "--no-report"],
        environment=module_environment,
        cwd=project_root,
    )

    assert result.returncode == 0, result.stderr
    assert "INFO:" in result.stderr
    assert "public_transport_planner.timetable_io" in result.stderr
    assert "calling load_network" in result.stderr
    assert "load_network returned Network" in result.stderr


def test_set_transfer_buffer_persists_changed_stop(
    copied_network: Path,
    run_cli: CliRunner,
) -> None:
    exit_code, output, error = run_cli(
        [
            "set-transfer-buffer",
            "--data",
            str(copied_network),
            "--stop",
            "S3",
            "--minutes",
            "46",
        ]
    )

    assert exit_code == 0
    assert error == ""
    assert "Updated stop S3 (University): transfer buffer 46 min" in output
    assert f"Saved timetable: {copied_network}" in output
    assert "stops: 7" in output

    saved_network = load_network(copied_network)
    saved_stop = saved_network.get_stop(StopId("S3"))
    assert saved_stop.name == "University"
    assert saved_stop.transfer_buffer_minutes == 46
    assert saved_network.get_stop(StopId("S1")).transfer_buffer_minutes is None
    assert saved_network.default_transfer_buffer_minutes == 0

    query_exit, query_output, query_error = run_cli(
        [
            "query",
            "--data",
            str(copied_network),
            "--origin",
            "S1",
            "--destination",
            "S7",
            "--time",
            "08:00",
        ]
    )
    assert query_exit == 0
    assert query_error == ""
    assert "No journey found:" in query_output


def test_set_transfer_buffer_round_trip_restores_original_json(
    copied_network: Path,
    run_cli: CliRunner,
) -> None:
    original_document = json.loads(copied_network.read_text(encoding="utf-8"))
    original_network = load_network(copied_network)

    changed_exit, _, changed_error = run_cli(
        [
            "set-transfer-buffer",
            "--data",
            str(copied_network),
            "--stop",
            "S3",
            "--minutes",
            "46",
        ]
    )
    assert changed_exit == 0
    assert changed_error == ""
    assert load_network(copied_network) != original_network

    restored_exit, _, restored_error = run_cli(
        [
            "set-transfer-buffer",
            "--data",
            str(copied_network),
            "--stop",
            "S3",
            "--minutes",
            "3",
        ]
    )
    assert restored_exit == 0
    assert restored_error == ""
    assert json.loads(copied_network.read_text(encoding="utf-8")) == original_document
    assert load_network(copied_network) == original_network


def test_set_transfer_buffer_rejects_unknown_stop(
    copied_network: Path,
    run_cli: CliRunner,
) -> None:
    original_text = copied_network.read_text(encoding="utf-8")

    exit_code, output, error = run_cli(
        [
            "set-transfer-buffer",
            "--data",
            str(copied_network),
            "--stop",
            "S99",
            "--minutes",
            "5",
        ]
    )

    assert exit_code == 2
    assert output == ""
    assert "Rejected buffer:" in error
    assert "unknown stop" in error
    assert "S99" in error
    assert copied_network.read_text(encoding="utf-8") == original_text


def test_set_transfer_buffer_rejects_negative_minutes(
    copied_network: Path,
    run_cli: CliRunner,
) -> None:
    original_text = copied_network.read_text(encoding="utf-8")

    exit_code, output, error = run_cli(
        [
            "set-transfer-buffer",
            "--data",
            str(copied_network),
            "--stop",
            "S3",
            "--minutes",
            "-1",
        ]
    )

    assert exit_code == 2
    assert output == ""
    assert "Rejected buffer:" in error
    assert "must not be negative" in error
    assert copied_network.read_text(encoding="utf-8") == original_text


def test_set_transfer_buffer_reports_save_failure(
    copied_network: Path,
    monkeypatch: pytest.MonkeyPatch,
    run_cli: CliRunner,
) -> None:
    def fail_save(network: object, path: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(
        "public_transport_planner.cli.save_network",
        fail_save,
    )

    exit_code, output, error = run_cli(
        [
            "set-transfer-buffer",
            "--data",
            str(copied_network),
            "--stop",
            "S3",
            "--minutes",
            "5",
        ]
    )

    assert exit_code == EXIT_FAILURE
    assert output == ""
    assert "error: could not save timetable: disk full" in error
