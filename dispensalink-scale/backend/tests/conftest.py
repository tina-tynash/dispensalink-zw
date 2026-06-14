"""
Pytest configuration. Unit tests run with no infrastructure.
Integration tests require DATABASE_URL and REDIS_URL env vars.
"""
import sys
import os
import pytest

# Make backend packages importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../"))

def pytest_collection_modifyitems(config, items):
    """Skip integration tests if no DATABASE_URL is set."""
    if not os.getenv("DATABASE_URL"):
        skip = pytest.mark.skip(reason="DATABASE_URL not set — skipping integration tests")
        for item in items:
            if "integration" in str(item.fspath):
                item.add_marker(skip)
