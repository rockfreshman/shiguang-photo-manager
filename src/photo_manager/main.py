"""应用入口：初始化日志、Qt 应用与主窗口。"""
from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from .config import APP_ID, APP_NAME, AppPaths
from .ui import theme

log = logging.getLogger(__name__)


def setup_logging(log_dir) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    if root.handlers:
        return
    root.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        file_handler = RotatingFileHandler(
            log_dir / "app.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(fmt)
        root.addHandler(file_handler)
    except OSError:
        pass
    if sys.stderr is not None:
        stream = logging.StreamHandler()
        stream.setFormatter(fmt)
        root.addHandler(stream)


def main(argv: list[str] | None = None) -> int:
    paths = AppPaths.default().ensure()
    setup_logging(paths.logs_dir)
    try:
        if sys.platform.startswith("win"):
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass
    app = QApplication(list(sys.argv if argv is None else argv))
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName("Shiguang")
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    assets = theme.ensure_assets(paths.cache_dir / "ui")
    app.setStyleSheet(theme.build_qss(assets))
    app.setWindowIcon(theme.make_app_icon(128))
    from .ui.main_window import MainWindow

    window = MainWindow(paths)
    window.show()
    log.info("应用启动，数据目录：%s", paths.data_dir)
    return app.exec()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
