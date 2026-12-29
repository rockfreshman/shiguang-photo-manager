"""日记数据层、字体资源与富文本照片穿插往返测试。"""
from __future__ import annotations

import os
import re

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QFontDatabase, QTextCharFormat, QTextCursor, QTextDocument
from PySide6.QtWidgets import QApplication

from helpers import make_jpeg

from photo_manager.config import AppPaths
from photo_manager.domain import models
from photo_manager.infra.db import SCHEMA_VERSION
from photo_manager.services.collections import Collections
from photo_manager.services.diary import (
    DiaryService,
    normalize_entry_date,
    photo_ids_in_html,
)
from photo_manager.services.importer import Importer
from photo_manager.services.library import Library
from photo_manager.ui import font_registry
from photo_manager.ui.diary_editor import (
    DiaryImageStore,
    RichDiaryEdit,
    RichDiaryReader,
)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    return app


def setup_env(workdir):
    paths = AppPaths(workdir / "diary_app").ensure()
    lib = Library.open(paths)
    photos = workdir / "photos"
    photos.mkdir()
    make_jpeg(photos / "A.jpg", color=(180, 80, 60), taken="2024:05:01 10:00:00")
    make_jpeg(photos / "B.jpg", color=(60, 140, 200), taken="2024:06:02 11:00:00")
    make_jpeg(photos / "C.jpg", color=(60, 180, 90), taken="2024:07:03 12:00:00")
    importer = Importer(lib)
    source, _ = importer.register_folder(str(photos))
    assert importer.scan_source(source.id).added == 3
    by = {p.filename: p for p in lib.photos.list_all()}
    return lib, Collections(lib), DiaryService(lib), by, paths


def _img_html(pid: int) -> str:
    return f'<p><img src="photo:{pid}" width="240" height="180" /></p>'


def test_diary_schema_and_service_crud_and_membership(workdir):
    lib, coll, diary, by, paths = setup_env(workdir)
    a, b, c = by["A.jpg"], by["B.jpg"], by["C.jpg"]
    assert SCHEMA_VERSION == 3
    album = coll.create_album("日记本")
    other = coll.create_album("别人的书")
    coll.add_to_album(other.id, [c.id])
    coll.add_to_album(album.id, [a.id])

    html = "<p>今天去了公园。</p>" + _img_html(b.id) + "<p>风很舒服。</p>"
    entry = diary.create_entry(album.id, "2026-10-17", "  公园散步  ", html, "今天去了公园。\n\n风很舒服。")
    assert entry.id > 0 and entry.album_id == album.id
    assert entry.title == "公园散步" and entry.entry_date == "2026-10-17"
    assert entry.first_photo_id == b.id
    assert entry.plain_text == "今天去了公园。\n\n风很舒服。"
    assert entry.created_at and entry.updated_at
    # 插入日记的照片被手动收进这本书（已存在的 A 不受影响），不会影响别的书
    full = lib.collections_repo.get_album(album.id)
    assert full.count == 2
    assert {p.id for p in coll.photos_in_album(album.id)} == {a.id, b.id}
    assert lib.collections_repo.get_album(other.id).count == 1
    assert lib.diary.count(album.id) == 1

    # 第二篇（同一天，id 更大排前）；正文无标题/无文字但有照片也允许
    e2 = diary.create_entry(album.id, "2026-10-18", "", _img_html(c.id), "")
    assert e2.first_photo_id == c.id and e2.title == ""
    assert diary.display_title(e2) == "2026年10月18日"
    assert lib.collections_repo.get_album(album.id).count == 3
    entries = diary.entries(album.id)
    assert [e.id for e in entries] == [e2.id, entry.id]  # 日期新→旧

    # 更新：只改文字/标题，不存在的照片引用被忽略且不会导致外键错误
    new_html = "<p>改写的正文</p>" + _img_html(99999) + _img_html(a.id)
    upd = diary.update_entry(entry.id, "2026-10-16", "新标题", new_html, "改写的正文")
    assert upd.title == "新标题" and upd.entry_date == "2026-10-16"
    assert upd.first_photo_id == a.id
    assert photo_ids_in_html(new_html) == [99999, a.id]
    assert [e.id for e in diary.entries(album.id)] == [e2.id, entry.id]
    assert diary.display_title(upd) == "新标题"
    # 摘要：压缩空白、超长省略
    assert diary.excerpt(e2) == "（这一页以照片为主，没有文字）"
    assert diary.excerpt(upd).startswith("改写的正文")
    long_entry = models.DiaryEntry(id=1, album_id=1, entry_date="2026-01-01", title="", content_html="", plain_text="字" * 100)
    assert len(diary.excerpt(long_entry, limit=20)) == 20 and diary.excerpt(long_entry, limit=20).endswith("…")

    # 校验：非法日期 / 空日记 / 不存在的书 / 不存在的日记
    with pytest.raises(ValueError):
        diary.create_entry(album.id, "2026-02-30", "x", "<p>a</p>", "a")
    with pytest.raises(ValueError):
        diary.create_entry(album.id, "2026/10/17", "x", "<p>a</p>", "a")
    with pytest.raises(ValueError):
        diary.create_entry(album.id, "2026-10-17", "x", "<p><br /></p>", "   ")
    with pytest.raises(ValueError):
        diary.create_entry(99999, "2026-10-17", "x", "<p>a</p>", "a")
    with pytest.raises(ValueError):
        diary.update_entry(99999, "2026-10-17", "x", "<p>a</p>", "a")
    assert normalize_entry_date(" 2026-01-09 ") == "2026-01-09"
    assert diary.repo.latest_for_album(album.id).id == e2.id

    # 删除一篇日记：其他日记和照片都保留，照片仍在书内
    assert diary.delete_entry(entry.id) == 1
    assert diary.delete_entry(entry.id) == 0
    assert [e.id for e in diary.entries(album.id)] == [e2.id]
    assert lib.collections_repo.get_album(album.id).count == 3
    assert lib.photos.get(a.id) is not None and lib.photos.get(b.id) is not None

    # 删除书籍：日记随之级联删除，照片仍留在照片库
    coll.delete_album(album.id)
    assert lib.diary.count(album.id) == 0
    assert lib.photos.get(a.id) is not None and lib.photos.get(c.id) is not None
    assert lib.collections_repo.get_album(other.id).count == 1


def test_bundled_fonts_are_present_and_registered(qapp):
    fonts = font_registry.available_diary_fonts()
    families = [f.family for f in fonts]
    assert len(fonts) >= 11  # 默认雅黑 + 10/11 款随软件字体
    for expected in (
        "LXGW WenKai Lite", "Ma Shan Zheng", "Long Cang", "Zhi Mang Xing",
        "Liu Jian Mao Cao", "ZCOOL KuaiLe", "ZCOOL QingKe HuangYou",
        "Great Vibes", "Pacifico", "Abril Fatface",
    ):
        assert expected in families
    assert "Microsoft YaHei UI" == families[0]
    # 字体文件与 OFL 许可文件都已随软件附带
    ttf = sorted(font_registry.FONTS_DIR.glob("*.ttf"))
    licenses = sorted((font_registry.FONTS_DIR / "licenses").glob("*-OFL.txt"))
    assert len(ttf) >= 11 and len(licenses) >= 11
    for p in ttf:
        with open(p, "rb") as f:
            magic = f.read(4)
        assert magic in (b"\x00\x01\x00\x00", b"OTTO", b"true", b"ttcf"), p.name
        assert p.stat().st_size > 50_000
    for p in licenses:
        text = p.read_text(encoding="utf-8", errors="ignore").upper()
        assert "SIL" in text and "OPEN FONT LICENSE" in text, p.name
    # 在带系统字体库的平台（真实 Windows 桌面）上，每个注册家族都可查到
    db_families = set(QFontDatabase.families())
    bundled_families = [f.family for f in fonts if f.file is not None]
    if db_families:
        assert all(f in db_families for f in bundled_families)


def test_rich_text_fonts_and_inline_photo_roundtrip(qapp, workdir):
    lib, coll, diary, by, paths = setup_env(workdir)
    store = DiaryImageStore(lib)
    a, b = by["A.jpg"], by["B.jpg"]
    editor = RichDiaryEdit()
    editor.resize(820, 480)
    cursor = editor.textCursor()
    cursor.insertText("今天去了公园。")
    cursor.insertBlock()

    # 选中上一段文字，改成毛笔字体 + 大字号 + 加粗
    cursor.movePosition(QTextCursor.MoveOperation.PreviousBlock)
    cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
    cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
    fmt = QTextCharFormat()
    fmt.setFontFamilies(["Ma Shan Zheng", "Microsoft YaHei UI"])
    fmt.setFontPointSize(15.0)
    fmt.setFontWeight(700)
    cursor.mergeCharFormat(fmt)
    editor.setTextCursor(cursor)
    cursor.movePosition(QTextCursor.MoveOperation.End)
    cursor.insertBlock()
    fmt2 = QTextCharFormat()
    fmt2.setFontFamilies(["ZCOOL KuaiLe", "Microsoft YaHei UI"])
    fmt2.setFontPointSize(12.0)
    cursor.setCharFormat(fmt2)
    cursor.insertText("下午在湖边坐了一会儿。")

    # 在该句中间插入照片（句子与照片真正穿插）
    mid = cursor.position() - 6
    cursor.setPosition(mid)
    editor.setTextCursor(cursor)
    editor.insert_photo(a.id, store.image_for_id(a.id), display_width=240)
    after = editor.textCursor()
    after.insertText(" 有一只白鹭飞过。")
    html = editor.toHtml()
    plain = editor.clean_plain_text()
    assert "Ma Shan Zheng" in html and "ZCOOL KuaiLe" in html
    assert "font-weight:700" in html.replace(" ", "") or "font-weight: 700" in html
    assert 'src="photo:' in html
    assert editor.photo_ids() == [a.id]
    assert "今天去了公园。" in plain
    # 照片插在句子中间：文字被图片分成前后两段，后一句话在图片之后继续
    assert "下午在湖边" in plain and "有一只白鹭飞过。" in plain and "坐了一会儿。" in plain
    assert plain.index("下午在湖边") < plain.index("有一只白鹭飞过。") < plain.index("坐了一会儿。")
    assert "\ufffc" not in plain
    # 图片尺寸受控（宽度≈240，且高度不超过 360）
    tag = re.search(r"<img[^>]+>", html).group(0)
    width = float(re.search(r'width="([\d.]+)"', tag).group(1))
    height = float(re.search(r'height="([\d.]+)"', tag).group(1))
    assert 100 <= width <= 460 and height <= 360.5

    # 保存 HTML 后重新载入：文字、字体、图片引用与内嵌资源都恢复
    editor2 = RichDiaryEdit()
    editor2.resize(820, 480)
    images = store.images_for_html(html)
    assert set(images) == {a.id} and not images[a.id].isNull()
    editor2.load_html(html, images)
    assert editor2.clean_plain_text() == plain
    html2 = editor2.toHtml()
    assert "Ma Shan Zheng" in html2 and "ZCOOL KuaiLe" in html2
    assert 'src="photo:' in html2 and editor2.photo_ids() == [a.id]

    # 只读书页渲染：自适应高度，能按 photo:ID 取回图片资源
    reader = RichDiaryReader()
    reader.resize(680, 300)
    reader.set_content(html2, images)
    qapp.processEvents()
    assert reader.height() > 120
    resource = reader.document().resource(QTextDocument.ResourceType.ImageResource, QUrl(f"photo:{a.id}"))
    assert resource is not None and not resource.isNull()
    assert "今天去了公园。" in reader.toPlainText()

    # 直接把这张富文本存成日记：照片会被收进书里
    album = coll.create_album("手账")
    entry = diary.create_entry(album.id, "2026-10-17", "公园与白鹭", html2, plain)
    assert entry.first_photo_id == a.id
    assert lib.collections_repo.album_has_photo(album.id, a.id)
    # 已删除照片的旧引用在图片仓库中优雅回退为占位图（不崩溃）
    lib.photos.delete([b.id])
    placeholder = store.image_for_id(b.id)
    assert not placeholder.isNull() and placeholder.width() > 10
