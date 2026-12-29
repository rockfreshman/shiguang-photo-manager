"""应用数据目录与路径配置。

数据库与缩略图缓存全部放在用户数据目录，绝不写入照片所在文件夹。
可通过环境变量 PHOTO_MANAGER_DATA_DIR 覆盖（测试时使用）。
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "拾光"
APP_ID = "ShiguangPhotoManager"


def default_data_dir() -> Path:
    override = os.environ.get("PHOTO_MANAGER_DATA_DIR")
    if override:
        return Path(override)
    # 源码方式运行时，默认把数据库、缩略图缓存放在项目目录下的 data/，
    # 整个项目自包含、便于备份和迁移；安装到只读位置时回退到用户数据目录。
    try:
        project_root = Path(__file__).resolve().parents[2]
        if (project_root / "pyproject.toml").exists() or (project_root / "run.py").exists():
            return project_root / "data"
    except Exception:
        pass
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return Path(base) / APP_ID


@dataclass(frozen=True)
class AppPaths:
    data_dir: Path

    @classmethod
    def default(cls) -> "AppPaths":
        return cls(default_data_dir())

    @property
    def db_path(self) -> Path:
        return self.data_dir / "library.db"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def thumbs_dir(self) -> Path:
        return self.cache_dir / "thumbs"

    @property
    def previews_dir(self) -> Path:
        return self.cache_dir / "previews"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    def ensure(self) -> "AppPaths":
        for d in (self.data_dir, self.cache_dir, self.thumbs_dir, self.previews_dir, self.logs_dir):
            d.mkdir(parents=True, exist_ok=True)
        return self
