"""照片库：聚合数据库连接、仓储与缓存路径。"""
from __future__ import annotations

from ..config import AppPaths
from ..infra.db import Database
from ..infra.repositories import (
    CollectionRepo,
    DiaryRepo,
    OperationRepo,
    PhotoRepo,
    SourceRepo,
)


class Library:
    def __init__(self, db: Database, paths: AppPaths):
        self.db = db
        self.paths = paths
        self.photos = PhotoRepo(db)
        self.sources = SourceRepo(db)
        self.collections_repo = CollectionRepo(db)
        self.diary = DiaryRepo(db)
        self.operations = OperationRepo(db)

    @classmethod
    def open(cls, paths: AppPaths) -> "Library":
        paths.ensure()
        db = Database(paths.db_path)
        db.initialize()
        return cls(db, paths)
