"""Entry point for the Pixel Paws desktop pet.

Run with::

    python main.py

Qt's event loop keeps the frameless pet alive without blocking: timers and
mouse/window events trigger every update.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Sequence

from PySide6.QtWidgets import QApplication

import config
from pet import PetController


def configure_logging() -> None:
    """Enable concise log output once, without overriding host app config."""
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )


def create_application(argv: Sequence[str] | None = None) -> QApplication:
    """Create (or reuse) the QApplication and apply app-wide settings."""
    app = QApplication.instance()
    if app is None:
        app = QApplication(list(argv) if argv is not None else sys.argv)
    app.setApplicationName(config.APP_NAME)
    app.setApplicationDisplayName(config.APP_NAME)
    app.setApplicationVersion(config.APP_VERSION)
    app.setOrganizationName(config.ORGANIZATION_NAME)
    # The statistics panel, speech bubble and pet are independent windows.
    # Closing one of them must never end the process behind our back.
    app.setQuitOnLastWindowClosed(False)
    return app


def main(argv: Sequence[str] | None = None) -> int:
    """Start Pixel Paws and block in the Qt event loop until the user exits."""
    configure_logging()
    app = create_application(argv)

    controller = PetController()
    app.aboutToQuit.connect(controller.shutdown)
    controller.show_pet()
    return int(app.exec())


if __name__ == "__main__":
    raise SystemExit(main())
