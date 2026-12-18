"""Shared pytest fixtures for the test suite."""

import os
from pathlib import Path

import pytest

from public_transport_planner.models import Network
from public_transport_planner.timetable_io import load_network

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_NETWORK_PATH = PROJECT_ROOT / "data" / "sample_network.json"


@pytest.fixture
def project_root() -> Path:
    return PROJECT_ROOT


@pytest.fixture
def module_environment() -> dict[str, str]:
    """Return an environment that runs the package from ``src``."""
    environment = os.environ.copy()
    source_path = str(PROJECT_ROOT / "src")
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, [source_path, environment.get("PYTHONPATH")])
    )
    return environment


@pytest.fixture
def sample_network_path() -> Path:
    return SAMPLE_NETWORK_PATH


@pytest.fixture
def sample_network(sample_network_path: Path) -> Network:
    return load_network(sample_network_path)
