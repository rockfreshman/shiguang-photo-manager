from __future__ import annotations

import os
import time
from datetime import datetime, timedelta

import pytest

from helpers import make_jpeg

from photo_manager.config import AppPaths
from photo_manager.domain.models import SearchQuery
from photo_manager.services.collections import Collections
from photo_manager.services.importer import Importer
from photo_manager.services.library import Library
from photo_manager.services.maintenance import Maintenance
from photo_manager.services.search import SearchService


def _set_mtime(path, text: str) -> None:
    ts = time.mktime(datetime.strptime(text, "%Y-%m-%d %H:%M:%S").timetuple())
    os.utime(path, (ts, ts))


@pytest.fixture
def env(workdir):
    paths = AppPaths(workdir / "appdata").ensure()
    lib = Library.open(paths)
    photos = workdir / "photos"
    photos.mkdir()
    a = make_jpeg(photos / "a_sea.jpg", color=(10, 80, 160), taken="2024:05:01 10:00:00", make="Sony", model="ILCE-7M4")
    b = make_jpeg(photos / "b_mountain.jpg", color=(60, 120, 40), taken="2024:06:02 11:00:00", make="Canon", model="EOS R5", lens="RF 24-70mm F2.8 L")
    c = photos / "c_scan.png"
    from PIL import Image
    Image.new("RGB", (300, 200), (200, 180, 40)).save(c)
    _set_mtime(c, "2023-01-15 09:00:00")
    d = make_jpeg(photos / "d_night.jpg", color=(20, 20, 40), taken="2024:09:09 21:00:00")
    r = photos / "raw_shot.arw"
    r.write_bytes(b"FAKE-RAW-DATA-" + bytes(range(256)) * 4)
    _set_mtime(r, "2024-07-03 12:00:00")
    importer = Importer(lib)
    source, _ = importer.register_folder(str(photos))
    first = importer.scan_source(source.id)
    assert first.added == 5, first.errors
    # 让 d_night 变成缺失文件
    os.remove(d)
    second = importer.scan_source(source.id)
    assert second.missing == 1
    return {
        "lib": lib, "search": SearchService(lib), "coll": Collections(lib), "maint": Maintenance(lib),
        "ids": {p.filename: p.id for p in lib.photos.list_all()},
        "files": {"a": a, "b": b, "c": c, "d": d, "r": r},
    }


def _names(photos):
    return [p.filename for p in photos]


def test_default_sort_and_counts(env):
    search = env["search"]
    photos = search.search(SearchQuery())
    assert _names(photos) == ["raw_shot.arw", "b_mountain.jpg", "a_sea.jpg", "c_scan.png"]
    assert env["ids"]["raw_shot.arw"] in [p.id for p in photos]
    counts = search.counts()
    assert counts["all"] == 4
    assert counts["raw"] == 1
    assert counts["jpeg"] == 2
    assert counts["other"] == 1
    assert counts["missing"] == 1
    assert counts["favorites"] == 0
    assert counts["recent"] == 4
    raw = next(p for p in search.search(SearchQuery(view="all")) if p.is_raw)
    assert raw.ext == "arw" and raw.is_raw is True


def test_text_search_and_wildcards(env):
    search = env["search"]
    assert _names(search.search(SearchQuery(text="sony"))) == ["a_sea.jpg"]
    assert _names(search.search(SearchQuery(text="Canon r5"))) == ["b_mountain.jpg"]
    assert _names(search.search(SearchQuery(text="RF 24-70"))) == ["b_mountain.jpg"]
    assert _names(search.search(SearchQuery(text="raw"))) == ["raw_shot.arw"]
    assert search.search(SearchQuery(text="%")) == []
    assert search.search(SearchQuery(text="___")) == []
    assert _names(search.search(SearchQuery(text="_sea"))) == ["a_sea.jpg"]
    assert search.search(SearchQuery(text="no-such-thing")) == []


def test_format_filters_and_views(env):
    search = env["search"]
    coll = env["coll"]
    assert _names(search.search(SearchQuery(format="raw"))) == ["raw_shot.arw"]
    assert _names(search.search(SearchQuery(format="jpeg"))) == ["b_mountain.jpg", "a_sea.jpg"]
    assert _names(search.search(SearchQuery(format="other"))) == ["c_scan.png"]
    assert _names(search.search(SearchQuery(view="missing"))) == ["d_night.jpg"]
    ids = env["ids"]
    coll.set_favorite([ids["a_sea.jpg"]], True)
    assert _names(search.search(SearchQuery(view="favorites"))) == ["a_sea.jpg"]
    # 收藏视图 + 格式筛选 + 搜索词 组合
    assert search.search(SearchQuery(view="favorites", format="raw")) == []
    assert search.search(SearchQuery(view="favorites", text="sea"))[0].filename == "a_sea.jpg"
    # RAW 筛选不包含缺失的 JPEG
    assert search.counts()["favorites"] == 1
    # 最近导入：把一条记录的 added_at 改成 60 天前
    old = (datetime.now() - timedelta(days=60)).strftime("%Y-%m-%d %H:%M:%S")
    with env["lib"].db.tx() as conn:
        conn.execute("UPDATE photos SET added_at = ? WHERE filename = ?", (old, "c_scan.png"))
    assert "c_scan.png" not in _names(search.search(SearchQuery(view="recent")))
    assert search.counts()["recent"] == 3


def test_timeline_counts_and_filters(env):
    search = env["search"]
    years, months = search.timeline_counts()
    assert years == [("2024", 3), ("2023", 1)]
    assert months[("2024", "05")] == 1
    assert months[("2024", "06")] == 1
    assert months[("2024", "07")] == 1
    assert months[("2023", "01")] == 1
    assert _names(search.search(SearchQuery(view="timeline", year=2024))) == [
        "raw_shot.arw", "b_mountain.jpg", "a_sea.jpg"
    ]
    assert _names(search.search(SearchQuery(view="timeline", year=2024, month=6))) == ["b_mountain.jpg"]
    assert search.search(SearchQuery(view="timeline", year=2022)) == []
    assert search.title_for(SearchQuery(view="timeline", year=2024, month=6)) == "2024年6月"
    assert search.title_for(SearchQuery(view="timeline", year=2024)) == "2024年"
    # 缺失照片不出现在时间轴统计中
    assert all(m != "09" for (_, m) in months)


def test_sorts_and_min_rating(env):
    search = env["search"]
    coll = env["coll"]
    ids = env["ids"]
    assert _names(search.search(SearchQuery(sort="taken_asc"))) == [
        "c_scan.png", "a_sea.jpg", "b_mountain.jpg", "raw_shot.arw"
    ]
    assert _names(search.search(SearchQuery(sort="filename"))) == [
        "a_sea.jpg", "b_mountain.jpg", "c_scan.png", "raw_shot.arw"
    ]
    coll.set_rating([ids["c_scan.png"]], 5)
    coll.set_rating([ids["b_mountain.jpg"]], 3)
    assert _names(search.search(SearchQuery(sort="rating_desc")))[:2] == ["c_scan.png", "b_mountain.jpg"]
    assert _names(search.search(SearchQuery(min_rating=4))) == ["c_scan.png"]
    coll.set_rating([ids["a_sea.jpg"]], 99)
    assert env["lib"].photos.get(ids["a_sea.jpg"]).rating == 5
    coll.set_rating([ids["a_sea.jpg"]], -3)
    assert env["lib"].photos.get(ids["a_sea.jpg"]).rating == 0


def test_album_and_tag_views(env):
    search = env["search"]
    coll = env["coll"]
    ids = env["ids"]
    album = coll.create_album("旅行")
    travel = coll.create_album("精选")
    coll.add_to_album(album.id, [ids["a_sea.jpg"], ids["b_mountain.jpg"]])
    assert _names(search.search(SearchQuery(view="album", album_id=album.id))) == ["b_mountain.jpg", "a_sea.jpg"]
    assert search.search(SearchQuery(view="album", album_id=travel.id)) == []
    by_id = {a.id: a for a in search.albums()}
    assert by_id[album.id].count == 2 and by_id[travel.id].count == 0
    assert "旅行" in search.title_for(SearchQuery(view="album", album_id=album.id))
    tag = coll.create_tag("海边")
    coll.add_tags([ids["a_sea.jpg"]], [tag.id])
    assert _names(search.search(SearchQuery(view="tag", tag_id=tag.id))) == ["a_sea.jpg"]
    # 缺失照片不计入相册 / 标签计数
    coll.add_to_album(album.id, [ids["d_night.jpg"]])
    coll.add_tags([ids["d_night.jpg"]], [tag.id])
    by_id = {a.id: a for a in search.albums()}
    assert by_id[album.id].count == 2
    tags = {t.id: t for t in search.tags()}
    assert tags[tag.id].count == 1
    assert _names(search.search(SearchQuery(view="album", album_id=album.id))) == ["b_mountain.jpg", "a_sea.jpg"]
    # 不存在的相册 / 标签返回空
    assert search.search(SearchQuery(view="album", album_id=99999)) == []
    assert search.search(SearchQuery(view="tag", tag_id=99999)) == []
    assert search.title_for(SearchQuery(view="album", album_id=99999)) == "书籍"


def test_collection_crud_and_cascade(env):
    lib = env["lib"]
    coll = env["coll"]
    ids = env["ids"]
    album = coll.create_album("  夏天  ")
    assert album.name == "夏天"
    with pytest.raises(ValueError):
        coll.create_album("夏天")
    other = coll.create_album("Family")
    with pytest.raises(ValueError):
        coll.create_album("family")
    coll.rename_album(other.id, "家人")
    assert lib.collections_repo.get_album(other.id).name == "家人"
    third = coll.create_album("Sacred")
    with pytest.raises(ValueError):
        coll.rename_album(third.id, "家人")
    with pytest.raises(ValueError):
        coll.create_album("   ")

    pid = ids["a_sea.jpg"]
    assert coll.add_to_album(album.id, [pid, pid]) == 1
    assert coll.add_to_album(album.id, [pid]) == 0
    assert [a.name for a in coll.albums_for_photo(pid)] == ["夏天"]
    assert coll.remove_from_album(album.id, [pid]) == 1
    assert coll.remove_from_album(album.id, [pid]) == 0
    assert coll.albums_for_photo(pid) == []

    t1 = coll.create_tag("猫")
    t2 = coll.create_tag("狗")
    t3 = coll.create_tag("风景")
    assert len({t1.color, t2.color, t3.color}) == 3
    with pytest.raises(ValueError):
        coll.create_tag("猫")
    with pytest.raises(ValueError):
        coll.create_tag("   ")
    assert coll.add_tags([pid], [t1.id, t2.id]) == 2
    assert coll.add_tags([pid], [t1.id]) == 0
    assert {t.name for t in coll.tags_for_photo(pid)} == {"猫", "狗"}
    coll.rename_tag(t2.id, "小狗")
    assert {t.name for t in coll.tags_for_photo(pid)} == {"猫", "小狗"}
    with pytest.raises(ValueError):
        coll.rename_tag(t2.id, "猫")
    assert coll.remove_tags([pid], [t1.id]) == 1
    assert {t.name for t in coll.tags_for_photo(pid)} == {"小狗"}

    # 移出照片库只删记录，磁盘原文件仍在
    a_path = env["files"]["a"]
    coll.add_to_album(album.id, [pid])
    assert env["maint"].remove_from_library([pid]) == 1
    assert a_path.exists()
    assert lib.photos.get(pid) is None
    with lib.db.tx() as conn:
        left_album = conn.execute("SELECT COUNT(*) FROM album_photos WHERE photo_id = ?", (pid,)).fetchone()[0]
        left_tags = conn.execute("SELECT COUNT(*) FROM photo_tags WHERE photo_id = ?", (pid,)).fetchone()[0]
    assert left_album == 0 and left_tags == 0
    # 删除相册 / 标签不影响照片本身
    b_id = ids["b_mountain.jpg"]
    coll.add_to_album(album.id, [b_id])
    coll.add_tags([b_id], [t3.id])
    coll.delete_album(album.id)
    coll.delete_tag(t3.id)
    assert lib.photos.get(b_id) is not None
    assert lib.collections_repo.get_album(album.id) is None
    assert lib.collections_repo.get_tag(t3.id) is None
    assert env["files"]["b"].exists()
