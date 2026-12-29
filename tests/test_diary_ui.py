"""书内日记界面测试：书页视图、编辑器混排字体/照片、选照片器与删除流程（Qt offscreen）。"""
from __future__ import annotations

import time

import pytest
from PySide6.QtCore import QDate, QPoint, QSize, Qt, QUrl
from PySide6.QtGui import QFont, QTextCursor, QTextDocument
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from helpers import make_jpeg

from photo_manager.config import AppPaths
from photo_manager.services.collections import Collections
from photo_manager.services.importer import Importer
from photo_manager.services.library import Library
from photo_manager.ui import theme
from photo_manager.ui import diary_editor as diary_editor_mod
from photo_manager.ui import main_window as main_window_mod
from photo_manager.ui.book_cover import pixmap_from_image_file
from photo_manager.ui.diary_view import DiaryEntryCard
from photo_manager.ui.diary_editor import (
    DiaryEditorDialog,
    DiaryPhotoPickerDialog,
)
from photo_manager.ui.font_registry import available_diary_fonts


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


def wait_until(app, cond, timeout: float = 8.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.015)
    return False


class FakeMessageBox:
    StandardButton = QMessageBox.StandardButton

    @staticmethod
    def question(*args, **kwargs):
        return QMessageBox.StandardButton.Yes

    @staticmethod
    def information(*args, **kwargs):
        return QMessageBox.StandardButton.Ok

    @staticmethod
    def warning(*args, **kwargs):
        return QMessageBox.StandardButton.Ok


def test_book_diary_editor_picker_and_delete_flow(qapp, workdir, monkeypatch):
    from photo_manager.ui.main_window import MainWindow

    paths = AppPaths(workdir / "diary_ui_app").ensure()
    qapp.setStyleSheet(theme.build_qss(theme.ensure_assets(paths.cache_dir / "ui")))
    photos_dir = workdir / "photos"
    photos_dir.mkdir()
    make_jpeg(photos_dir / "A.jpg", color=(180, 80, 60), taken="2024:05:01 10:00:00")
    make_jpeg(photos_dir / "B.jpg", color=(60, 140, 200), taken="2024:06:02 11:00:00")
    make_jpeg(photos_dir / "C.jpg", color=(60, 180, 90), taken="2024:07:03 12:00:00")
    lib = Library.open(paths)
    importer = Importer(lib)
    source, _ = importer.register_folder(str(photos_dir))
    assert importer.scan_source(source.id).added == 3
    coll = Collections(lib)
    by = {p.filename: p for p in lib.photos.list_all()}
    book = coll.create_album("秋日手记")
    coll.add_to_album(book.id, [by["A.jpg"].id])
    empty_book = coll.create_album("空书")

    win = MainWindow(paths)
    win.resize(1400, 880)
    win.show()
    pump(qapp, 350)
    try:
        # ---------- 翻开书 → 默认进入日记书页 ----------
        win._open_book(book.id)
        pump(qapp, 600)
        assert win.nav_spec.get("view") == "album" and win.nav_spec.get("tab") == "diary"
        assert win.center_stack.currentIndex() == 3
        assert win.title_label.text() == "《秋日手记》"
        assert win.count_label.text() == "0 篇 Life Journey · 收录 1 张照片"
        assert win.book_nav.isVisible() and win.btn_tab_diary.isChecked()
        assert win.btn_tab_diary.text().strip() == "✎  Life Journey 0"
        assert win.btn_tab_photos.text().strip() == "▦  照片 1"
        assert win.btn_new_entry.isVisible()
        assert not win.search_edit.isEnabled() and not win.format_combo.isEnabled() and not win.sort_combo.isEnabled()
        assert win.diary_view.stack.currentIndex() == 1
        assert win.detail.stack.currentIndex() == 3
        assert win.detail.book_meta.text() == "收录 1 张照片"

        # 切到「照片」页：显示书内照片网格；再切回「日记」
        QTest.mouseClick(win.btn_tab_photos, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        pump(qapp, 500)
        assert win.nav_spec.get("tab") == "photos"
        assert win.center_stack.currentIndex() == 0
        assert win.title_label.text() == "《秋日手记》"
        assert [p.filename for p in win.grid.photos()] == ["A.jpg"]
        assert win.btn_tab_photos.isChecked() and win.book_nav.isVisible()
        assert win.search_edit.isEnabled() and not win.shelf_bar.isVisible()
        assert win.detail.stack.currentIndex() == 0
        QTest.mouseClick(win.btn_tab_diary, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        pump(qapp, 500)
        assert win.nav_spec.get("tab") == "diary" and win.center_stack.currentIndex() == 3
        assert win.detail.stack.currentIndex() == 3

        # ---------- 选照片器：列出照片库照片、选中后可确认 ----------
        picker = DiaryPhotoPickerDialog(lib, win.thumbs, win)
        picker.show()
        pump(qapp, 500)
        assert picker.list.count() == 3
        item_b = next(picker.list.item(i) for i in range(3) if picker.list.item(i).data(Qt.ItemDataRole.UserRole) == by["B.jpg"].id)
        assert not picker.btn_insert.isEnabled()
        picker.list.setCurrentItem(item_b)
        pump(qapp, 150)
        assert picker.btn_insert.isEnabled()
        QTest.mouseClick(picker.btn_insert, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        pump(qapp, 150)
        assert picker.result() == QDialog.DialogCode.Accepted
        assert picker.picked_photo_id == by["B.jpg"].id
        picker.deleteLater()
        pump(qapp, 100)

        # ---------- 新建日记：不同字体分段、字号、对齐、句子中间插入照片 ----------
        album = lib.collections_repo.get_album(book.id)
        dlg = DiaryEditorDialog(lib, win.diary, win.diary_images, win.thumbs, album, None, win)
        dlg.show()
        pump(qapp, 300)
        assert "Life Journey" in dlg.windowTitle() and "日记" not in dlg.windowTitle()
        assert not dlg.title_edit.isReadOnly()  # 每篇标题仍可自由修改
        assert dlg.date_edit.date() == QDate.currentDate()
        assert dlg.title_edit.text() == ""
        assert dlg.font_combo.count() == len(available_diary_fonts()) >= 11
        fams = [dlg.font_combo.itemData(i) for i in range(dlg.font_combo.count())]
        assert "Ma Shan Zheng" in fams and "LXGW WenKai Lite" in fams and "Long Cang" in fams

        # 毛笔字体写第一句
        dlg.font_combo.setCurrentIndex(dlg.font_combo.findData("Ma Shan Zheng"))
        pump(qapp, 80)
        cur = dlg.editor.textCursor()
        cur.insertText("秋风起了。")
        dlg.editor.setTextCursor(cur)
        # 第二句换成快乐体 + 大一号
        dlg.font_combo.setCurrentIndex(dlg.font_combo.findData("ZCOOL KuaiLe"))
        dlg.size_combo.setCurrentIndex(dlg.size_combo.findData(15.0))
        pump(qapp, 80)
        cur = dlg.editor.textCursor()
        cur.insertText("去公园走走吧。")
        dlg.editor.setTextCursor(cur)
        # 第三句换成文楷、标准字号
        dlg.font_combo.setCurrentIndex(dlg.font_combo.findData("LXGW WenKai Lite"))
        dlg.size_combo.setCurrentIndex(dlg.size_combo.findData(12.0))
        pump(qapp, 80)
        cur = dlg.editor.textCursor()
        cur.insertText("下午在湖边坐")
        dlg.editor.setTextCursor(cur)

        # 用选照片器插入：测试里把选择器替换成直接返回 B 的桩（选照片器本身上面已单独测过）
        class FakePicker:
            picked_photo_id = by["B.jpg"].id

            def __init__(self, *args, **kwargs):
                pass

            def exec(self):
                return QDialog.DialogCode.Accepted

            def deleteLater(self):
                pass

        monkeypatch.setattr(diary_editor_mod, "DiaryPhotoPickerDialog", FakePicker)
        dlg._insert_photo()
        pump(qapp, 250)
        assert by["B.jpg"].id in dlg.editor.photo_ids()
        # 图片之后继续写：换龙藏行书
        dlg.font_combo.setCurrentIndex(dlg.font_combo.findData("Long Cang"))
        pump(qapp, 80)
        cur = dlg.editor.textCursor()
        cur.insertText("了一会儿，看见白鹭飞过。")
        dlg.editor.setTextCursor(cur)
        # 末尾加一行居中的马善政落款
        cur = dlg.editor.textCursor()
        cur.insertBlock()
        dlg.editor.setTextCursor(cur)
        dlg.align_buttons[1].click()
        pump(qapp, 60)
        dlg.font_combo.setCurrentIndex(dlg.font_combo.findData("Ma Shan Zheng"))
        pump(qapp, 60)
        cur = dlg.editor.textCursor()
        cur.insertText("—— 记于秋日")
        dlg.editor.setTextCursor(cur)

        html = dlg.editor.toHtml()
        for fam in ("Ma Shan Zheng", "ZCOOL KuaiLe", "LXGW WenKai Lite", "Long Cang"):
            assert fam in html, f"missing font {fam} in editor html"
        assert 'src="photo:' in html and dlg.editor.photo_ids() == [by["B.jpg"].id]
        assert "font-size:15pt" in html.replace(" ", "")
        plain = dlg.editor.clean_plain_text()
        assert "秋风起了。" in plain and "看见白鹭飞过。" in plain and "—— 记于秋日" in plain
        assert plain.index("下午在湖边坐") < plain.index("看见白鹭飞过。")  # 文字确实分布在照片前后

        dlg.date_edit.setDate(QDate(2026, 10, 17))
        dlg.title_edit.setText("秋天的第一页")
        dlg._save()
        pump(qapp, 200)
        assert dlg.result() == QDialog.DialogCode.Accepted
        saved = dlg.saved_entry
        assert saved is not None and saved.title == "秋天的第一页" and saved.entry_date == "2026-10-17"
        assert saved.first_photo_id == by["B.jpg"].id
        dlg.deleteLater()
        pump(qapp, 120)
        # 保存日记时，正文里的 B 照片被手动收进了这本书（原来只有 A）
        album_after = lib.collections_repo.get_album(book.id)
        assert album_after.count == 2
        assert {p.filename for p in coll.photos_in_album(book.id)} == {"A.jpg", "B.jpg"}

        # ---------- 主窗口刷新后的日记书页 ----------
        win._refresh_after_diary_change(keep_scroll=False)
        pump(qapp, 900)
        assert win.center_stack.currentIndex() == 3
        assert win.count_label.text() == "1 篇 Life Journey · 收录 2 张照片"
        assert win.btn_tab_diary.text().strip() == "✎  Life Journey 1"
        assert win.btn_tab_photos.text().strip() == "▦  照片 2"
        assert win.diary_view.stack.currentIndex() == 0
        assert len(win.diary_view.entries) == 1
        assert win.diary_view.host_layout.count() == 2  # 一张卡片 + stretch
        card = win.diary_view.host_layout.itemAt(0).widget()
        assert isinstance(card, DiaryEntryCard)
        assert card.title_label.text() == "秋天的第一页"
        assert card.day_label.text() == "17"
        assert "看见白鹭飞过。" in card.reader.toPlainText()
        assert card.reader.height() > 100
        res = card.reader.document().resource(QTextDocument.ResourceType.ImageResource, QUrl(f"photo:{by['B.jpg'].id}"))
        assert res is not None and not res.isNull()
        assert win.detail.stack.currentIndex() == 3
        assert win.detail.book_meta.text() == "收录 2 张照片 · 1 篇 Life Journey"

        # ---------- 编辑已有日记：回填内容、字体、照片；保存更新同一篇 ----------
        dlg2 = DiaryEditorDialog(lib, win.diary, win.diary_images, win.thumbs, album_after, saved, win)
        dlg2.show()
        pump(qapp, 500)
        assert dlg2.title_edit.text() == "秋天的第一页"
        assert dlg2.date_edit.date() == QDate(2026, 10, 17)
        assert dlg2.editor.photo_ids() == [by["B.jpg"].id]
        assert "秋风起了。" in dlg2.editor.clean_plain_text()
        # 光标从开头开始，工具栏同步到第一段使用的毛笔字体
        assert dlg2.font_combo.currentData() == "Ma Shan Zheng"
        dlg2.title_edit.setText("秋天的第一页（修订）")
        cur = dlg2.editor.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.End)
        dlg2.editor.setTextCursor(cur)
        dlg2.font_combo.setCurrentIndex(dlg2.font_combo.findData("LXGW WenKai Lite"))
        pump(qapp, 80)
        cur = dlg2.editor.textCursor()
        cur.insertText(" 傍晚回家写下这一行。")
        dlg2.editor.setTextCursor(cur)
        dlg2._save()
        pump(qapp, 200)
        assert dlg2.result() == QDialog.DialogCode.Accepted
        saved2 = dlg2.saved_entry
        assert saved2 is not None and saved2.id == saved.id
        assert saved2.title == "秋天的第一页（修订）"
        assert "傍晚回家写下这一行。" in saved2.plain_text
        dlg2.deleteLater()
        pump(qapp, 100)
        assert win.diary.entry_count(book.id) == 1
        win._refresh_after_diary_change(keep_scroll=True)
        pump(qapp, 700)
        card = win.diary_view.host_layout.itemAt(0).widget()
        assert card.title_label.text() == "秋天的第一页（修订）"

        # ---------- 删除日记：只删日记，照片仍在书与照片库 ----------
        monkeypatch.setattr(main_window_mod, "QMessageBox", FakeMessageBox)
        win._on_delete_diary_entry(saved.id)
        pump(qapp, 700)
        assert lib.diary.count(book.id) == 0
        assert win.diary_view.stack.currentIndex() == 1
        assert win.count_label.text() == "0 篇 Life Journey · 收录 2 张照片"
        assert lib.collections_repo.get_album(book.id).count == 2
        assert lib.photos.get(by["B.jpg"].id) is not None
        assert win.detail.book_meta.text() == "收录 2 张照片"

        # ---------- 空书：日记空态与空照片页提示 ----------
        win._open_book(empty_book.id)
        pump(qapp, 550)
        assert win.title_label.text() == "《空书》"
        assert win.count_label.text() == "0 篇 Life Journey · 收录 0 张照片"
        assert win.diary_view.stack.currentIndex() == 1
        QTest.mouseClick(win.btn_tab_photos, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        pump(qapp, 500)
        assert win.center_stack.currentIndex() == 1
        assert win.empty_state.title.text() == "《空书》里还没有照片"
        assert win.empty_state.button.text() == "去全部照片"
    finally:
        win.close()
        pump(qapp, 250)
