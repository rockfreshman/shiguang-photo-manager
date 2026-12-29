"""界面冒烟测试（Qt offscreen）：真实驱动主窗口、网格选择与整理对话框。"""
from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from helpers import make_jpeg

from photo_manager.config import AppPaths
from photo_manager.services.importer import Importer
from photo_manager.services.library import Library
from photo_manager.ui import dialogs as dialogs_mod
from photo_manager.ui import theme


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    return app


def pump(app, ms: float) -> None:
    end = time.time() + ms / 1000.0
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def wait_until(app, cond, timeout: float = 10.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.015)
    return False


def test_theme_assets_generated(qapp, workdir):
    assets = theme.ensure_assets(workdir / "ui")
    for name in ("chevron_down.png", "chevron_right.png", "check.png", "radio_off.png", "radio_on.png"):
        assert (assets / name).is_file() and (assets / name).stat().st_size > 0
    qss = theme.build_qss(assets)
    assert "@ACCENT@" not in qss and "@ASSETS@" not in qss
    assert "radio_on.png" in qss
    assert not theme.make_app_icon(64).isNull()


def test_main_window_interactions_and_organize_dialog(qapp, workdir, monkeypatch):
    from photo_manager.ui.main_window import MainWindow
    from photo_manager.ui.dialogs import OrganizeDialog
    from photo_manager.ui.viewer import PhotoViewer

    paths = AppPaths(workdir / "appdata").ensure()
    assets = theme.ensure_assets(paths.cache_dir / "ui")
    qapp.setStyleSheet(theme.build_qss(assets))
    photos_dir = workdir / "photos"
    photos_dir.mkdir()
    make_jpeg(photos_dir / "DSC00001.jpg", color=(180, 90, 60), taken="2024:05:01 10:20:30")
    make_jpeg(photos_dir / "DSC00002.jpg", color=(60, 140, 200), taken="2024:06:02 09:00:00")
    make_jpeg(photos_dir / "DSC00003.jpg", color=(40, 160, 90), taken="2024:10:03 16:45:10")
    shutil.copyfile(photos_dir / "DSC00001.jpg", photos_dir / "DSC00001_copy.jpg")

    bootstrap = Library.open(paths)
    importer = Importer(bootstrap)
    source, created = importer.register_folder(str(photos_dir))
    assert created
    result = importer.scan_source(source.id)
    assert result.added == 4 and result.errors == []
    lib = Library.open(paths)
    by_name = {p.filename: p for p in lib.photos.list_all()}

    win = MainWindow(paths)
    win.resize(1480, 920)
    win.show()
    pump(qapp, 400)
    try:
        assert win.title_label.text() == "全部照片"
        assert win.count_label.text() == "共 4 张"
        assert win.grid.model().rowCount() == 4
        assert win.center_stack.currentIndex() == 0
        assert win.sidebar.current_key() == "all"
        assert win._counts_cache["raw"] == 0 and win._counts_cache["jpeg"] == 4

        # 点击第一张（拍摄时间最新的是 DSC00003）
        idx = win.grid.model().index(0, 0)
        rect = win.grid.visualRect(idx)
        QTest.mouseClick(win.grid.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, rect.center())
        pump(qapp, 250)
        photo = win.detail.current_photo()
        assert photo is not None and photo.filename == "DSC00003.jpg"
        assert win.detail.stack.currentIndex() == 1
        assert win.batch_bar.isVisible() and win.batch_label.text() == "已选 1 张"
        assert wait_until(qapp, lambda: win.thumbs.cached(photo.thumb_key) is not None, 6.0), "缩略图未生成"
        assert wait_until(qapp, lambda: win.previews.cached(photo.thumb_key) is not None, 8.0), "预览图未生成"
        pump(qapp, 200)
        assert win.detail.image_box._pixmap is not None and not win.detail.image_box._pixmap.isNull()

        # 收藏 / 再点取消（按钮与网格快捷键都验证）
        win.btn_batch_fav.click()
        pump(qapp, 300)
        assert lib.photos.get(photo.id).favorite is True
        assert win.grid.selected_ids() == [photo.id]
        win.grid.setFocus()
        QTest.keyClick(win.grid, Qt.Key.Key_F)
        pump(qapp, 300)
        assert lib.photos.get(photo.id).favorite is False
        assert win.grid.selected_ids() == [photo.id]

        # 评分：点击 4 星；再次点 4 星清除
        win.grid.select_ids([photo.id])
        pump(qapp, 200)
        win.detail.stars.ratingClicked.emit(4)
        pump(qapp, 300)
        assert lib.photos.get(photo.id).rating == 4
        assert win.detail.current_photo().rating == 4
        win.detail.stars.ratingClicked.emit(4)
        pump(qapp, 300)
        assert lib.photos.get(photo.id).rating == 0

        # 详情面板按钮触发新建标签 / 相册（弹窗输入用桩替代）
        win._prompt_text = lambda title, label, text="": "测试标签" if "标签" in title else "测试相册"
        win.grid.select_ids([photo.id])
        pump(qapp, 200)
        win._detail_create_tag()
        pump(qapp, 300)
        win._detail_create_album()
        pump(qapp, 300)
        assert [t.name for t in lib.collections_repo.tags_for_photo(photo.id)] == ["测试标签"]
        assert [a.name for a in lib.collections_repo.albums_for_photo(photo.id)] == ["测试相册"]
        assert any(k.startswith("tag:") for k in win.sidebar._items_by_key)
        assert any(k.startswith("album:") for k in win.sidebar._items_by_key)
        assert lib.photos.get(photo.id).favorite is False

        # 搜索 + 清除筛选
        win.search_edit.setText("DSC00002")
        pump(qapp, 500)
        assert win.grid.model().rowCount() == 1
        assert win.grid.photos()[0].filename == "DSC00002.jpg"
        assert win.grid.selected_ids() == []
        assert win.detail.stack.currentIndex() == 0
        win.search_edit.setText("没有这张照片")
        pump(qapp, 500)
        assert win.center_stack.currentIndex() == 1 and win.empty_state.mode == "filtered"
        win._clear_filters()
        pump(qapp, 300)
        assert win.center_stack.currentIndex() == 0 and win.grid.model().rowCount() == 4

        # 查看器尺寸足够大（回归：之前默认只有 200x104）
        viewer = PhotoViewer(win.grid.photos(), 0, win.previews, win)
        assert viewer.width() >= 960 and viewer.height() >= 640
        assert "1 / 4" in viewer._title.text()
        viewer.deleteLater()

        # 整理对话框：执行 → 移动文件；撤销 → 还原
        class FakeMB:
            StandardButton = dialogs_mod.QMessageBox.StandardButton

            @staticmethod
            def question(*a, **k):
                return FakeMB.StandardButton.Yes

            @staticmethod
            def information(*a, **k):
                return FakeMB.StandardButton.Ok

            @staticmethod
            def warning(*a, **k):
                return FakeMB.StandardButton.Ok

        monkeypatch.setattr(dialogs_mod, "QMessageBox", FakeMB)
        out_root = workdir / "organized"
        dlg = OrganizeDialog(win.organizer, win.grid.photos(), win._counts_cache["all"], str(out_root), win)
        dlg.show()
        pump(qapp, 300)
        try:
            assert dlg._plan is not None and len(dlg._plan.moves) == 4
            assert dlg.btn_execute.isEnabled()
            dlg.btn_execute.click()
            assert wait_until(qapp, lambda: dlg._task is None and not dlg._executing, 12.0)
            moved = sorted(str(p.relative_to(out_root)) for p in out_root.rglob("*.jpg"))
            expected = sorted(str(p) for p in [
                Path("2024") / "05" / "2024-05-01_102030_DSC00001.jpg",
                Path("2024") / "05" / "2024-05-01_102030_DSC00001_copy.jpg",
                Path("2024") / "06" / "2024-06-02_090000_DSC00002.jpg",
                Path("2024") / "10" / "2024-10-03_164510_DSC00003.jpg",
            ])
            assert moved == expected
            assert len(list(photos_dir.glob("*.jpg"))) == 0
            assert dlg.btn_undo.isEnabled()
            # 整理后标签、评分等用户数据仍在
            moved_photo = lib.photos.get(photo.id)
            assert moved_photo is not None and moved_photo.path.startswith(str(out_root))
            assert moved_photo.filename == "2024-10-03_164510_DSC00003.jpg"
            assert [t.name for t in lib.collections_repo.tags_for_photo(moved_photo.id)] == ["测试标签"]
            # 撤销
            dlg.btn_undo.click()
            assert wait_until(qapp, lambda: dlg._task is None and not dlg._executing, 12.0)
            assert sorted(p.name for p in photos_dir.glob("*.jpg")) == [
                "DSC00001.jpg", "DSC00001_copy.jpg", "DSC00002.jpg", "DSC00003.jpg"
            ]
            assert list(out_root.rglob("*.jpg")) == []
            assert not dlg.btn_undo.isEnabled()
        finally:
            dlg.close()
            dlg.deleteLater()
            pump(qapp, 100)
    finally:
        win.close()
        pump(qapp, 300)
