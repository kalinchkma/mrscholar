"""Automatic discovery of funding / scholarship pages on university sites."""

from .universities import discover_university, run_university_discovery

__all__ = ["discover_university", "run_university_discovery"]
