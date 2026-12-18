"""Nominal identifier types for the Public Transport Planner."""

from typing import NewType

StopId = NewType("StopId", str)
RouteId = NewType("RouteId", str)
TripId = NewType("TripId", str)
