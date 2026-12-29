"""后台任务与异步图片加载（线程池 + Qt 信号）。"""
from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QPixmap

from ..config import AppPaths
from ..core.thumbnails import ensure_preview, ensure_thumbnail, preview_path, thumb_path
from ..domain.models import Photo

log = logging.getLogger(__name__)


class TaskSignals(QObject):
    progress = Signal(int, int, str)
    finished = Signal(object)
    failed = Signal(str)


class Task(QRunnable):
    """在线程池中执行 fn(task)；通过信号把进度/结果/错误送回主线程。"""

    def __init__(self, fn: Callable[["Task"], Any], name: str = "task"):
        super().__init__()
        self.fn = fn
        self.name = name
        self.signals = TaskSignals()
        self._cancel = threading.Event()
        self.setAutoDelete(True)

    def cancel(self) -> None:
        self._cancel.set()

    def is_cancelled(self) -> bool:
        return self._cancel.is_set()

    def report(self, current: int, total: int, label: str = "") -> None:
        self.signals.progress.emit(int(current), int(total), label)

    def run(self) -> None:  # noqa: D401
        try:
            result = self.fn(self)
        except Exception as exc:  # 防止线程静默崩溃
            log.exception("后台任务失败：%s", self.name)
            try:
                self.signals.failed.emit(f"{type(exc).__name__}: {exc}")
            except RuntimeError:
                pass
        else:
            try:
                self.signals.finished.emit(result)
            except RuntimeError:
                pass


class _ImageJob(QRunnable):
    def __init__(self, provider: "ImageProvider", key: str, photo: Photo, generation: int):
        super().__init__()
        self._provider = provider
        self._key = key
        self._photo = photo
        self._generation = generation
        self.setAutoDelete(True)

    def run(self) -> None:
        ok = False
        provider = self._provider
        try:
            if self._generation == provider.generation:
                ok = bool(provider.worker(self._photo, provider.paths))
        except Exception:
            log.debug("生成图片缓存失败", exc_info=True)
        try:
            provider.jobFinished.emit(self._key, self._generation, ok)
        except RuntimeError:
            pass


class ImageProvider(QObject):
    """缩略图 / 预览图的异步加载器，带内存 LRU 缓存。"""

    ready = Signal(str)
    jobFinished = Signal(str, int, bool)

    def __init__(self, paths: AppPaths, kind: str = "thumb", parent: QObject | None = None,
                 max_workers: int = 3, mem_limit: int = 400):
        super().__init__(parent)
        self.paths = paths
        self.kind = kind
        self._worker_fn = ensure_thumbnail if kind == "thumb" else ensure_preview
        self._file_fn = thumb_path if kind == "thumb" else preview_path
        self._mem: OrderedDict[str, QPixmap] = OrderedDict()
        self._mem_limit = mem_limit
        self._inflight: set[str] = set()
        self._failed: set[str] = set()
        self._generation = 0
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(max(1, max_workers))
        self._pool.setExpiryTimeout(30000)
        self.jobFinished.connect(self._on_job_finished)

    @property
    def generation(self) -> int:
        return self._generation

    def worker(self, photo: Photo, paths: AppPaths) -> bool:
        return self._worker_fn(photo, paths)

    def cached(self, key: str | None) -> QPixmap | None:
        if not key:
            return None
        pm = self._mem.get(key)
        if pm is not None:
            self._mem.move_to_end(key)
        return pm

    def failed(self, key: str | None) -> bool:
        return bool(key) and key in self._failed

    def request(self, photo: Photo) -> QPixmap | None:
        """返回缓存里的图片；没有则触发后台生成并返回 None。"""
        key = photo.thumb_key
        if not key or photo.missing:
            return None
        pm = self._mem.get(key)
        if pm is not None:
            self._mem.move_to_end(key)
            return pm
        if key in self._failed or key in self._inflight:
            return None
        self._inflight.add(key)
        self._pool.start(_ImageJob(self, key, photo, self._generation))
        return None

    def _on_job_finished(self, key: str, generation: int, ok: bool) -> None:
        self._inflight.discard(key)
        if generation != self._generation:
            return
        if not ok:
            self._failed.add(key)
            self.ready.emit(key)
            return
        pixmap = QPixmap(str(self._file_fn(key, self.paths)))
        if pixmap.isNull():
            self._failed.add(key)
            self.ready.emit(key)
            return
        self._mem[key] = pixmap
        self._mem.move_to_end(key)
        while len(self._mem) > self._mem_limit:
            self._mem.popitem(last=False)
        self.ready.emit(key)

    def clear_memory(self) -> None:
        """清空内存缓存并让进行中的任务结果失效（磁盘缓存需要另行清理）。"""
        self._generation += 1
        self._mem.clear()
        self._failed.clear()
        self._inflight.clear()

    def shutdown(self) -> None:
        self._generation += 1
        self._pool.clear()
        self._pool.waitForDone(2000)
