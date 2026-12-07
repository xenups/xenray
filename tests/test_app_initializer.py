"""Unit tests for AppInitializer path resolution."""

from __future__ import annotations

import os

from src.core.app_initializer import AppInitializer


def test_app_initializer_icon_path_resolution():
    """Test get_absolute_icon_path returns existing icon file path."""
    icon_path = AppInitializer.get_absolute_icon_path()
    assert icon_path.endswith("icon.ico")
    assert os.path.exists(icon_path)
