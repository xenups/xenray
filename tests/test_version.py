"""Unit tests verifying single source of truth for app versioning."""

from __future__ import annotations

from src.__version__ import APP_VERSION as ROOT_APP_VERSION
from src.__version__ import __version__
from src.core.constants import APP_VERSION as CONSTANTS_APP_VERSION


def test_app_version_centralized_source_of_truth():
    """Verify __version__ and APP_VERSION are consistent across modules."""
    assert isinstance(__version__, str)
    assert len(__version__) > 0
    assert ROOT_APP_VERSION == __version__
    assert CONSTANTS_APP_VERSION == __version__
