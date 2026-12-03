"""Application entry point."""
from __future__ import annotations

import asyncio
import sys

from PySide6.QtWidgets import QApplication

from .config import APP_NAME, AppConfig, app_data_dir


def main() -> int:
    import qasync

    from .store import SignalStore
    from .telegram_service import TelegramService
    from .ui.main_window import MainWindow
    from .ui.style import STYLESHEET

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyleSheet(STYLESHEET)
    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)

    data = app_data_dir()
    config = AppConfig.load()
    store = SignalStore(data / "signals.db")
    tg = TelegramService(data / "telegram")
    window = MainWindow(config, store, tg)
    window.show()

    closing = asyncio.Event()
    app.aboutToQuit.connect(closing.set)
    loop.create_task(window.startup())
    with loop:
        loop.run_until_complete(closing.wait())
        if tg.client is not None and tg.client.is_connected():
            loop.run_until_complete(tg.client.disconnect())
    store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
