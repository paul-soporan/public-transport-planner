"""Smoke tests for package metadata and entry points."""

import importlib
import runpy
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

import pytest

from public_transport_planner import __version__


def test_package_imports_with_version() -> None:
    assert __version__
    assert __version__ == version("public-transport-planner")


@pytest.mark.filterwarnings("ignore::RuntimeWarning")
def test_package_main_module(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    importlib.import_module("public_transport_planner.__main__")
    monkeypatch.setattr(sys, "argv", ["public_transport_planner", "--version"])

    with pytest.raises(SystemExit) as raised:
        runpy.run_module("public_transport_planner", run_name="__main__")

    captured = capsys.readouterr()
    assert raised.value.code == 0
    assert "public_transport_planner" in captured.out
    assert __version__ in captured.out
    assert captured.err == ""


def test_module_entry_point_help(
    project_root: Path,
    module_environment: dict[str, str],
) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "public_transport_planner", "--help"],
        capture_output=True,
        text=True,
        check=False,
        cwd=project_root,
        env=module_environment,
    )

    assert result.returncode == 0, result.stderr
    assert "public_transport_planner" in result.stdout
