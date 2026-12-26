"""Shared pytest configuration for Pixel Paws.

The Qt test suite uses Qt's ``offscreen`` platform plugin so tests never open
real desktop windows.  ``setdefault`` lets a developer opt into a real platform
explicitly (for example ``QT_QPA_PLATFORM=windows pytest``) when debugging.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    """Session-wide QApplication for tests that need Qt widgets or timers."""
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    yield app
