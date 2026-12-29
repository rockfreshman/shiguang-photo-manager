"""「我的书架」与「编辑封面」界面的 offscreen 冒烟测试。"""
from __future__ import annotations

import os
import time

import pytest
from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from helpers import make_jpeg

from photo_manager.config import AppPaths
from photo_manager.services.collections import Collections
from photo_manager.services.importer import Importer
from photo_manager.services.library import Library
from photo_manager.ui import theme
from photo_manager.ui.book_cover import pixmap_from_image_file
from photo_manager.ui.book_cover_dialog import BookCoverDialog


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
        time.sleep(0.012)


def test_book_cover_art_prints_no_text(qapp):
    """书封面只保留布面纹样 / 照片本体：改书名与张数不应改变封面像素。"""
    from photo_manager.ui.book_cover import BookCoverVisual, paint_book_cover

    def render(visual) -> object:
        pm = QPixmap(200, 280)
        pm.fill(QColor("#FFFFFF"))
        painter = QPainter(pm)
        paint_book_cover(painter, QRectF(0, 0, 200, 280), visual, radius=6.0)
        painter.end()
        return pm.toImage()

    cloth_a = render(BookCoverVisual(title="秋日校园", spine_color="#B9522E", subtitle="4 张照片"))
    cloth_b = render(BookCoverVisual(title="完全不同的长书名 Another Title", spine_color="#B9522E", subtitle="999 张照片"))
    assert cloth_a == cloth_b

    photo = QPixmap(160, 120)
    photo.fill(QColor("#336699"))
    image_a = render(BookCoverVisual(title="A", spine_color="#D39A3C", subtitle="4 张照片", image=photo))
    image_b = render(BookCoverVisual(title="另一个标题", spine_color="#D39A3C", subtitle="999 张", image=photo))
    assert image_a == image_b


def wait_until(app, cond, timeout: float = 8.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.015)
    return False


def test_bookshelf_view_cover_dialog_and_empty_shelf(qapp, workdir):
    from photo_manager.ui.main_window import MainWindow

    paths = AppPaths(workdir / "bookui_app").ensure()
    qapp.setStyleSheet(theme.build_qss(theme.ensure_assets(paths.cache_dir / "ui")))
    photos = workdir / "photos"
    photos.mkdir()
    make_jpeg(photos / "A.jpg", color=(180, 80, 60), taken="2024:05:01 10:00:00")
    make_jpeg(photos / "B.jpg", color=(60, 140, 200), taken="2024:06:02 11:00:00")
    make_jpeg(photos / "C.jpg", color=(60, 180, 90), taken="2024:07:03 12:00:00")
    ext_cover = make_jpeg(workdir / "external_cover.jpg", color=(210, 160, 70), taken="2024:01:01 00:00:00")
    make_jpeg(photos / "D.jpg", color=(100, 80, 170), taken="2024:08:04 13:00:00")
    lib = Library.open(paths)
    importer = Importer(lib)
    source, _ = importer.register_folder(str(photos))
    assert importer.scan_source(source.id).added == 4
    coll = Collections(lib)
    by = {p.filename: p for p in lib.photos.list_all()}
    book1 = coll.create_album("秋日")
    coll.add_to_album(book1.id, [by["A.jpg"].id, by["B.jpg"].id])
    coll.apply_book_cover(book1.id, mode="photo", photo_id=by["A.jpg"].id, spine_color="#B9522E")
    book2 = coll.create_album("自定义封面")
    coll.add_to_album(book2.id, [by["C.jpg"].id])
    coll.apply_book_cover(book2.id, mode="custom", custom_source=str(ext_cover), spine_color="#D39A3C")
    book3 = coll.create_album("空书")
    old_cover_file = lib.collections_repo.get_album(book2.id).cover_image_path
    assert old_cover_file and os.path.isfile(old_cover_file)

    win = MainWindow(paths)
    win.resize(1400, 880)
    win.show()
    pump(qapp, 350)
    try:
        item = win.sidebar._items_by_key.get("bookshelf")
        assert item is not None and "我的书架" in item.text(0)
        assert lib.collections_repo.get_album(book2.id).count == 1

        # 点击侧栏「我的书架」进入书架
        win.sidebar.setCurrentItem(item)
        pump(qapp, 650)
        assert win.nav_spec.get("view") == "bookshelf"
        assert win.center_stack.currentIndex() == 2
        assert win.title_label.text() == "我的书架"
        assert win.count_label.text().startswith("3 本")
        assert not win.search_edit.isEnabled() and not win.format_combo.isEnabled() and not win.sort_combo.isEnabled()
        assert win.shelf_bar.isVisible() and not win.batch_bar.isVisible()
        assert win.bookshelf.stack.currentIndex() == 0
        assert [a.id for a in win.bookshelf._albums] == [book1.id, book2.id, book3.id]
        assert win.bookshelf.selected_id() == book1.id
        assert win.detail.stack.currentIndex() == 3
        assert win.detail.book_title.text() == "《秋日》"
        assert win.detail.book_cover_desc.text() == "封面：书中照片"
        canvas = win.bookshelf.canvas
        rects = canvas._rects
        assert set(rects.keys()) == {book1.id, book2.id, book3.id}
        assert canvas.height() >= int(canvas._total_height) - 2
        # 书本宽度一致、按顺序从左到右排在第一排
        xs = [rects[a.id].x() for a in (book1, book2, book3)]
        assert xs == sorted(xs)
        assert rects[book1.id].width() == pytest.approx(140.0)

        # 悬停出现编辑封面按钮，光标变为手型
        QTest.mouseMove(canvas, rects[book2.id].center().toPoint())
        pump(qapp, 120)
        assert canvas._hover_id == book2.id
        lifted = rects[book2.id].translated(0, -7.0)
        edit_rect = canvas._edit_rect_for(lifted)
        QTest.mouseMove(canvas, edit_rect.center().toPoint())
        pump(qapp, 120)
        assert canvas._hover_id == book2.id
        assert canvas._edit_rect is not None
        assert canvas.cursor().shape() == Qt.CursorShape.PointingHandCursor

        # 单击选中第二本书（自定义封面），右侧详情随动
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, rects[book2.id].center().toPoint())
        pump(qapp, 400)
        assert win.bookshelf.selected_id() == book2.id
        assert win.detail.book_title.text() == "《自定义封面》"
        assert win.detail.book_cover_desc.text() == "封面：自定义图片"
        assert win.detail.book_meta.text() == "收录 1 张照片"

        # 双击第一本书翻开 → 默认进入书内「日记」书页
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, rects[book1.id].center().toPoint())
        pump(qapp, 250)
        QTest.mouseDClick(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, rects[book1.id].center().toPoint())
        pump(qapp, 600)
        assert win.nav_spec.get("view") == "album" and win.nav_spec.get("album_id") == book1.id
        assert win.title_label.text() == "《秋日》"
        assert win.nav_spec.get("tab") == "diary"
        assert win.center_stack.currentIndex() == 3
        assert win.book_nav.isVisible() and win.btn_tab_diary.isChecked()
        assert win.diary_view.stack.currentIndex() == 1  # 还没有日记 → 引导页
        assert win.detail.stack.currentIndex() == 3 and win.detail.book_title.text() == "《秋日》"
        assert not win.search_edit.isEnabled() and not win.shelf_bar.isVisible()
        assert win.sidebar.current_key() == f"album:{book1.id}"
        # 切到「照片」页 → 进入书内照片网格，搜索/筛选恢复可用
        QTest.mouseClick(win.btn_tab_photos, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        pump(qapp, 600)
        assert win.nav_spec.get("tab") == "photos"
        assert win.center_stack.currentIndex() == 0
        assert win.title_label.text() == "《秋日》"
        assert win.btn_tab_photos.isChecked() and win.book_nav.isVisible()
        assert {p.filename for p in win.grid.photos()} == {"A.jpg", "B.jpg"}
        assert win.search_edit.isEnabled() and not win.shelf_bar.isVisible()
        assert win.sidebar.current_key() == f"album:{book1.id}"
        assert win.batch_bar.isVisible() is False

        # 回到书架，准备测试「编辑封面」对话框
        win.sidebar.setCurrentItem(win.sidebar._items_by_key["bookshelf"])
        pump(qapp, 500)
        assert win.detail.stack.currentIndex() == 3

        # ---------- 编辑封面对话框 A：从书中选照片 + 书脊颜色 + 缩放 + 拖动取景 ----------
        album1 = lib.collections_repo.get_album(book1.id)
        dlg = BookCoverDialog(lib, coll, win.thumbs, win.previews, album1, win)
        dlg.show()
        pump(qapp, 250)
        assert dlg._mode == "photo" and dlg._photo_id == by["A.jpg"].id
        assert wait_until(qapp, lambda: dlg.preview.visual().has_image, 8.0)
        # 改成自动 → 预览书内第一张（B：拍摄时间较新）
        dlg.rb_auto.click()
        pump(qapp, 200)
        assert dlg._mode == "auto"
        assert wait_until(qapp, lambda: dlg.preview.visual().has_image, 8.0)
        # 再改回指定照片：点击选择条里的 A
        dlg.rb_photo.click()
        pump(qapp, 200)
        items = [dlg.photo_strip.item(i) for i in range(dlg.photo_strip.count())]
        item_a = next(it for it in items if it.data(Qt.ItemDataRole.UserRole) == by["A.jpg"].id)
        other = next(it for it in items if it.data(Qt.ItemDataRole.UserRole) == by["B.jpg"].id)
        dlg.photo_strip.setCurrentItem(other)
        pump(qapp, 350)
        assert dlg._photo_id == by["B.jpg"].id
        dlg.photo_strip.setCurrentItem(item_a)
        pump(qapp, 200)
        assert dlg._photo_id == by["A.jpg"].id
        assert wait_until(qapp, lambda: dlg.preview.visual().has_image, 8.0)
        # 书脊颜色点击
        dlg._swatch_buttons["#3F7D8C"].click()
        pump(qapp, 180)
        assert dlg._spine_color == "#3F7D8C"
        # 缩放滑块
        dlg.zoom_slider.setValue(160)
        pump(qapp, 120)
        assert dlg._zoom == pytest.approx(1.6)
        # 在封面上拖动取景
        center = dlg.preview.rect().center()
        QTest.mousePress(dlg.preview, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center)
        QTest.mouseMove(dlg.preview, center + QPoint(36, 22))
        QTest.mouseRelease(dlg.preview, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center + QPoint(36, 22))
        pump(qapp, 150)
        fx = dlg.preview.visual().focus_x
        fy = dlg.preview.visual().focus_y
        assert fx < 0.5 and fy < 0.5
        dlg._save()
        pump(qapp, 200)
        assert dlg.result() == QDialog.DialogCode.Accepted
        saved = dlg.saved_album
        assert saved is not None
        assert saved.cover_mode == "photo" and saved.cover_photo_id == by["A.jpg"].id
        assert saved.spine_color == "#3F7D8C" and saved.cover_zoom == pytest.approx(1.6)
        assert saved.cover_focus_x == pytest.approx(fx) and saved.cover_focus_y == pytest.approx(fy)
        dlg.deleteLater()
        pump(qapp, 120)
        persisted = lib.collections_repo.get_album(book1.id)
        assert persisted.cover_mode == "photo" and persisted.spine_color == "#3F7D8C"

        # 回到书架后，书本与右侧详情都使用新封面参数
        win._show_bookshelf(select_id=book1.id)
        pump(qapp, 550)
        assert win.detail.book_cover_desc.text() == "封面：书中照片"
        _, visual1 = next((a, v) for a, v in win.bookshelf.canvas._items if a.id == book1.id)
        assert visual1.spine_color == "#3F7D8C" and visual1.zoom == pytest.approx(1.6)

        # ---------- 编辑封面对话框 B：已有自定义图片 → 换成新图片并保存 ----------
        album2 = lib.collections_repo.get_album(book2.id)
        dlg2 = BookCoverDialog(lib, coll, win.thumbs, win.previews, album2, win)
        dlg2.show()
        pump(qapp, 250)
        assert dlg2._mode == "custom" and dlg2.preview.visual().has_image
        assert dlg2.preview_caption.text().startswith("实时预览")
        new_src = make_jpeg(workdir / "new_cover_src.jpg", color=(40, 150, 170), size=(900, 700))
        pm = pixmap_from_image_file(str(new_src))
        assert pm is not None and not pm.isNull()
        # 模拟通过「选择图片…」选中了这张新图片
        dlg2._pending_custom_source = str(new_src)
        dlg2._custom_preview_pixmap = pm
        dlg2._fx, dlg2._fy, dlg2._zoom = 0.5, 0.5, 1.0
        dlg2._apply_mode_visibility()
        dlg2._refresh_preview()
        dlg2._swatch_buttons["#7D5E8C"].click()
        pump(qapp, 180)
        assert dlg2.preview.visual().has_image and dlg2.preview.visual().spine_color == "#7D5E8C"
        assert new_src.exists()
        dlg2._save()
        pump(qapp, 200)
        assert dlg2.result() == QDialog.DialogCode.Accepted
        saved2 = dlg2.saved_album
        assert saved2 is not None and saved2.cover_mode == "custom"
        assert saved2.cover_image_path != old_cover_file
        assert os.path.isfile(saved2.cover_image_path)
        assert not os.path.exists(old_cover_file)  # 旧封面副本已清理
        assert new_src.exists()                     # 用户选的原图片仍在
        assert saved2.spine_color == "#7D5E8C"
        dlg2.deleteLater()
        pump(qapp, 100)
    finally:
        win.close()
        pump(qapp, 300)

    # ---------- 空书架状态：显示引导页，不排出任何自动书籍 ----------
    empty_paths = AppPaths(workdir / "empty_shelf_app").ensure()
    qapp.setStyleSheet(theme.build_qss(theme.ensure_assets(empty_paths.cache_dir / "ui")))
    win2 = MainWindow(empty_paths)
    win2.resize(1400, 880)
    win2.show()
    pump(qapp, 300)
    try:
        empty_lib = Library.open(empty_paths)
        assert empty_lib.collections_repo.list_albums() == []
        win2.sidebar.setCurrentItem(win2.sidebar._items_by_key["bookshelf"])
        pump(qapp, 450)
        assert win2.center_stack.currentIndex() == 2
        assert win2.bookshelf.stack.currentIndex() == 1
        assert win2.title_label.text() == "我的书架"
        assert win2.count_label.text().startswith("0 本")
        assert win2.bookshelf.empty.title.text() == "书架还空着，等你来写第一本书"
        assert win2.bookshelf.canvas._items == []
        assert win2.detail.stack.currentIndex() == 0  # 无书可看时回到照片库概览
    finally:
        win2.close()
        pump(qapp, 200)
