"""对话框：重复照片、整理照片（预览 + 撤销）、设置。"""
from __future__ import annotations

import os
from typing import Any

from PySide6.QtCore import QThreadPool, QTimer, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config import AppPaths
from ..core.thumbnails import cache_stats, clear_cache
from ..domain import rules
from ..domain.models import DuplicateGroup, OrganizeOptions, OrganizeResult, Photo, UndoResult
from ..infra.files import open_folder
from ..services.maintenance import Maintenance
from ..services.organizer import Organizer
from . import theme
from .workers import Task

YES = QMessageBox.StandardButton.Yes
NO = QMessageBox.StandardButton.No


class DuplicatesDialog(QDialog):
    """按文件内容查找完全相同的照片，每组保留一张，其余仅移出照片库。"""

    changed = Signal()

    def __init__(self, maintenance: Maintenance, parent=None):
        super().__init__(parent)
        self.setWindowTitle("查找重复照片")
        self.resize(820, 620)
        self.setMinimumSize(680, 480)
        self._maint = maintenance
        self._groups: list[DuplicateGroup] = []
        self._button_groups: list[QButtonGroup] = []
        self._task: Task | None = None
        self._started = False

        v = QVBoxLayout(self)
        v.setContentsMargins(24, 22, 24, 18)
        v.setSpacing(12)
        title = QLabel("查找重复照片")
        title.setStyleSheet("font-size: 19px; font-weight: 700;")
        v.addWidget(title)
        desc = QLabel("按文件内容（大小 + 完整哈希）判断完全相同的照片。RAW 与 JPEG 即使拍的是同一画面也不会被当作重复。")
        desc.setObjectName("mutedLabel")
        desc.setWordWrap(True)
        v.addWidget(desc)

        self._stack = QStackedWidget()
        # 扫描中
        scan_page = QWidget()
        sl = QVBoxLayout(scan_page)
        sl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sl.setSpacing(12)
        lbl = QLabel("正在比对文件内容…")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet("font-size: 15px; font-weight: 600;")
        sl.addWidget(lbl)
        self._scan_bar = QProgressBar()
        self._scan_bar.setFixedWidth(340)
        self._scan_bar.setRange(0, 0)
        sl.addWidget(self._scan_bar, 0, Qt.AlignmentFlag.AlignHCenter)
        self._scan_hint = QLabel("只对大小相同的文件计算完整哈希")
        self._scan_hint.setObjectName("mutedLabel")
        self._scan_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sl.addWidget(self._scan_hint)
        sl.addStretch(1)
        self._stack.addWidget(scan_page)

        # 结果
        self._result_scroll = QScrollArea()
        self._result_scroll.setWidgetResizable(True)
        self._result_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._result_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        self._result_layout = QVBoxLayout(host)
        self._result_layout.setContentsMargins(0, 0, 8, 0)
        self._result_layout.setSpacing(12)
        self._result_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._result_scroll.setWidget(host)
        self._stack.addWidget(self._result_scroll)

        # 空 / 完成
        empty_page = QWidget()
        el = QVBoxLayout(empty_page)
        el.setAlignment(Qt.AlignmentFlag.AlignCenter)
        el.setSpacing(8)
        self._empty_title = QLabel("没有发现重复照片")
        self._empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_title.setStyleSheet("font-size: 16px; font-weight: 600;")
        el.addWidget(self._empty_title)
        self._empty_desc = QLabel("")
        self._empty_desc.setObjectName("mutedLabel")
        self._empty_desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_desc.setWordWrap(True)
        el.addWidget(self._empty_desc)
        el.addStretch(1)
        self._stack.addWidget(empty_page)
        v.addWidget(self._stack, 1)

        footer = QHBoxLayout()
        self._summary_label = QLabel("")
        self._summary_label.setObjectName("mutedLabel")
        footer.addWidget(self._summary_label, 1)
        self._btn_remove = QPushButton("移出其余重复项")
        self._btn_remove.setObjectName("primaryButton")
        self._btn_remove.setEnabled(False)
        self._btn_remove.clicked.connect(self._remove_selected)
        footer.addWidget(self._btn_remove)
        self._btn_close = QPushButton("关闭")
        self._btn_close.clicked.connect(self.reject)
        footer.addWidget(self._btn_close)
        v.addLayout(footer)

    # ---------- 扫描 ----------
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._started:
            self._started = True
            self._start_scan()

    def _start_scan(self) -> None:
        self._stack.setCurrentIndex(0)
        self._scan_bar.setRange(0, 0)
        self._scan_hint.setText("只对大小相同的文件计算完整哈希")
        task = Task(
            lambda t: self._maint.find_duplicates(
                progress=lambda c, tot, label: t.report(c, tot, label),
                cancel=lambda: t.is_cancelled(),
            ),
            "find_duplicates",
        )
        self._task = task
        task.signals.progress.connect(self._on_scan_progress)
        task.signals.finished.connect(self._on_scan_done)
        task.signals.failed.connect(self._on_scan_failed)
        QThreadPool.globalInstance().start(task)

    def _on_scan_progress(self, cur: int, total: int, label: str) -> None:
        if total > 0:
            self._scan_bar.setRange(0, total)
            self._scan_bar.setValue(cur)
            self._scan_hint.setText(f"{cur} / {total}  ·  {label}" if label else f"{cur} / {total}")
        else:
            self._scan_bar.setRange(0, 0)
            self._scan_hint.setText(label or "正在比对文件内容…")

    def _on_scan_done(self, groups: Any) -> None:
        task = self._task
        self._task = None
        cancelled = bool(task and task.is_cancelled())
        self._groups = list(groups or [])
        if cancelled:
            self._show_empty("已取消查找", "再次打开本窗口即可重新开始查找。")
            self._summary_label.setText("已取消")
            self._btn_remove.setEnabled(False)
            return
        if not self._groups:
            self._show_empty("没有发现重复照片", "照片库中没有内容完全相同的文件。")
            self._summary_label.setText("没有发现重复照片")
            self._btn_remove.setEnabled(False)
            return
        self._render_groups()
        redundant = sum(len(g.photos) - 1 for g in self._groups)
        self._summary_label.setText(f"发现 {len(self._groups)} 组重复照片，共 {redundant} 张可移出")
        self._btn_remove.setEnabled(True)
        self._stack.setCurrentIndex(1)

    def _on_scan_failed(self, message: str) -> None:
        self._task = None
        self._show_empty("查找失败", "比对文件时出错，请稍后重试。")
        self._summary_label.setText("")
        QMessageBox.warning(self, "查找失败", f"比对文件时出错：\n{message}")

    def _show_empty(self, title: str, desc: str) -> None:
        self._empty_title.setText(title)
        self._empty_desc.setText(desc)
        self._stack.setCurrentIndex(2)

    # ---------- 渲染 ----------
    def _render_groups(self) -> None:
        self._button_groups = []
        while self._result_layout.count():
            item = self._result_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        for idx, group in enumerate(self._groups):
            card = QFrame()
            card.setObjectName("groupCard")
            cv = QVBoxLayout(card)
            cv.setContentsMargins(16, 12, 16, 12)
            cv.setSpacing(8)
            head = QHBoxLayout()
            title = QLabel(f"第 {idx + 1} 组 · {len(group.photos)} 张 · 每张 {rules.format_bytes(group.size)}")
            title.setStyleSheet("font-weight: 600; font-size: 13px;")
            head.addWidget(title)
            head.addStretch(1)
            save = QLabel(f"可释放 {rules.format_bytes(group.size * (len(group.photos) - 1))}")
            save.setObjectName("mutedLabel")
            head.addWidget(save)
            cv.addLayout(head)
            buttons = QButtonGroup(card)
            buttons.setExclusive(True)
            self._button_groups.append(buttons)
            for j, photo in enumerate(group.photos):
                row = QWidget()
                rl = QHBoxLayout(row)
                rl.setContentsMargins(0, 2, 0, 2)
                rl.setSpacing(10)
                radio = QRadioButton("保留")
                radio.setChecked(j == 0)
                radio.setToolTip("设为本组保留的照片")
                radio.setFixedWidth(64)
                buttons.addButton(radio, photo.id)
                rl.addWidget(radio, 0, Qt.AlignmentFlag.AlignTop)
                info = QVBoxLayout()
                info.setSpacing(2)
                line1 = QHBoxLayout()
                line1.setSpacing(8)
                name = QLabel(photo.filename)
                name.setStyleSheet(f"font-weight: 600; color: {theme.TEXT};")
                name.setToolTip(photo.path)
                line1.addWidget(name)
                kind = "RAW" if photo.is_raw else ("JPEG" if rules.format_kind(photo.ext) == "jpeg" else photo.ext.upper())
                pill = QLabel(kind)
                if photo.is_raw:
                    pill.setStyleSheet(f"color:#FFF9F2; background:{theme.ACCENT}; border-radius:5px; padding:1px 6px; font-size:10px; font-weight:700;")
                elif kind == "JPEG":
                    pill.setStyleSheet("color:#FFFDF8; background:#5C6E79; border-radius:5px; padding:1px 6px; font-size:10px; font-weight:700;")
                else:
                    pill.setStyleSheet("color:#FFFDF8; background:#897A68; border-radius:5px; padding:1px 6px; font-size:10px; font-weight:700;")
                line1.addWidget(pill)
                if j == 0:
                    badge = QLabel("推荐保留")
                    badge.setObjectName("recommendBadge")
                    line1.addWidget(badge)
                line1.addStretch(1)
                info.addLayout(line1)
                meta_bits = [
                    rules.format_taken_short(photo.taken_at),
                    rules.format_dimensions(photo.width, photo.height),
                    rules.format_bytes(photo.size),
                ]
                if photo.rating:
                    meta_bits.append("★" * photo.rating)
                meta = QLabel(" · ".join(meta_bits))
                meta.setObjectName("mutedLabel")
                info.addWidget(meta)
                path = QLabel(photo.path)
                path.setObjectName("tipLabel")
                path.setWordWrap(True)
                info.addWidget(path)
                rl.addLayout(info, 1)
                cv.addWidget(row)
            self._result_layout.addWidget(card)
        self._result_layout.addStretch(1)

    # ---------- 移出重复项 ----------
    def _remove_selected(self) -> None:
        if not self._groups:
            return
        keep: dict[int, int] = {}
        for group, buttons in zip(self._groups, self._button_groups):
            keep[group.photos[0].id] = buttons.checkedId()
        remove_ids: list[int] = []
        for group in self._groups:
            kept_id = keep.get(group.photos[0].id, group.photos[0].id)
            remove_ids.extend(p.id for p in group.photos if p.id != kept_id)
        if not remove_ids:
            return
        answer = QMessageBox.question(
            self,
            "移出照片库",
            f"将从照片库移出 {len(remove_ids)} 张重复照片的记录。\n\n"
            "· 每组保留 1 张\n"
            "· 磁盘上的原始文件不会被删除\n"
            "· 被移出照片的收藏、评分、标签与书籍收录关系会一并移除\n\n"
            "是否继续？",
            YES | NO,
            NO,
        )
        if answer != YES:
            return
        removed = self._maint.remove_from_library(remove_ids)
        if removed:
            self.changed.emit()
        QMessageBox.information(
            self, "已移出", f"已从照片库移出 {removed} 张重复照片。\n原始文件仍保留在磁盘原位置。"
        )
        self.accept()

    def reject(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._btn_close.setEnabled(False)
            self._stack.setCurrentIndex(0)
            self._scan_hint.setText("正在取消…")
            return
        super().reject()

    def done(self, result: int) -> None:
        if self._task is not None:
            self._task.cancel()
        super().done(result)


class SettingsDialog(QDialog):
    cacheCleared = Signal()

    def __init__(self, paths: AppPaths, parent=None):
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.resize(600, 430)
        self.setMinimumWidth(540)
        self._paths = paths
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 22, 24, 18)
        v.setSpacing(12)
        title = QLabel("设置")
        title.setStyleSheet("font-size: 19px; font-weight: 700;")
        v.addWidget(title)

        data_title = QLabel("数据存储")
        data_title.setObjectName("sectionTitle")
        v.addWidget(data_title)
        db_card = QFrame()
        db_card.setObjectName("groupCard")
        dl = QVBoxLayout(db_card)
        dl.setContentsMargins(14, 10, 14, 10)
        dl.setSpacing(4)
        lbl = QLabel("照片库数据库与缩略图缓存位于")
        lbl.setObjectName("mutedLabel")
        dl.addWidget(lbl)
        self._dir_label = QLabel(str(paths.data_dir))
        self._dir_label.setWordWrap(True)
        self._dir_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        dl.addWidget(self._dir_label)
        v.addWidget(db_card)

        cache_title = QLabel("图片缓存")
        cache_title.setObjectName("sectionTitle")
        v.addWidget(cache_title)
        cache_card = QFrame()
        cache_card.setObjectName("groupCard")
        cl = QVBoxLayout(cache_card)
        cl.setContentsMargins(14, 10, 14, 12)
        cl.setSpacing(8)
        self._cache_label = QLabel("")
        self._cache_label.setObjectName("mutedLabel")
        cl.addWidget(self._cache_label)
        row = QHBoxLayout()
        btn_clear = QPushButton("清理图片缓存")
        btn_clear.setObjectName("smallButton")
        btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_clear.clicked.connect(self._clear_cache)
        row.addWidget(btn_clear)
        btn_open = QPushButton("打开数据目录")
        btn_open.setObjectName("smallButton")
        btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_open.clicked.connect(lambda: open_folder(str(self._paths.data_dir)))
        row.addWidget(btn_open)
        row.addStretch(1)
        cl.addLayout(row)
        v.addWidget(cache_card)

        note = QLabel(
            "说明：拾光在原位置为照片建立索引，不会把 RAW / JPEG 复制进数据目录，"
            "也不会修改原文件。清理缓存只会删除缩略图和预览图，浏览时会自动重新生成。"
        )
        note.setObjectName("tipLabel")
        note.setWordWrap(True)
        v.addWidget(note)
        v.addStretch(1)
        footer = QHBoxLayout()
        footer.addStretch(1)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        v.addLayout(footer)
        self._refresh_stats()

    def _refresh_stats(self) -> None:
        count, total = cache_stats(self._paths)
        self._cache_label.setText(f"缩略图与预览图：{count:,} 个文件，占用 {rules.format_bytes(total)}")

    def _clear_cache(self) -> None:
        count, total = cache_stats(self._paths)
        answer = QMessageBox.question(
            self,
            "清理图片缓存",
            f"将删除 {count:,} 个缓存文件（{rules.format_bytes(total)}）。\n\n"
            "不会影响原始照片、收藏、标签、书籍与封面。清理后再次浏览时会自动重新生成。\n是否继续？",
            YES | NO,
            NO,
        )
        if answer != YES:
            return
        removed = clear_cache(self._paths)
        self.cacheCleared.emit()
        self._refresh_stats()
        QMessageBox.information(self, "已清理", f"已删除 {removed:,} 个缓存文件。")


FOLDER_SCHEMES: list[tuple[str, str]] = [
    ("ym", "按日期分级：年 / 月（如 2026 / 12）"),
    ("ymd", "按日期分级：年 / 月 / 日（如 2026 / 12 / 25）"),
    ("date", "单层日期文件夹（如 2026-12-25）"),
    ("none", "直接放在目标文件夹"),
]

NAME_PRESETS = [
    "{date}_{time}_{name}",
    "{date}_{time}",
    "{date}_{time}_{camera}",
    "{name}",
]

PREVIEW_LIMIT = 300


class OrganizeDialog(QDialog):
    """整理照片：先预览计划，再移动文件；记录操作日志供撤销。"""

    changed = Signal()

    def __init__(
        self,
        organizer: Organizer,
        current_photos: list[Photo],
        all_count: int,
        default_root: str,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("整理照片")
        self.resize(940, 700)
        self.setMinimumSize(760, 560)
        self._organizer = organizer
        self._current_photos = list(current_photos)
        self._all_count = all_count
        self._task: Task | None = None
        self._task_kind: str | None = None
        self._plan = None
        self._executing = False
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(220)
        self._preview_timer.timeout.connect(self._update_preview)

        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 18)
        v.setSpacing(10)
        title = QLabel("整理照片")
        title.setStyleSheet("font-size: 19px; font-weight: 700;")
        v.addWidget(title)
        desc = QLabel("按拍摄日期自动分文件夹、统一命名，把散乱的照片整理得井井有条。先预览，再移动。")
        desc.setObjectName("mutedLabel")
        desc.setWordWrap(True)
        v.addWidget(desc)

        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        form.setColumnStretch(1, 1)
        row = 0

        form.addWidget(self._form_label("整理范围"), row, 0)
        self.scope_combo = QComboBox()
        current_count = len(self._current_photos)
        if current_count > 0:
            self.scope_combo.addItem(f"当前列表（{current_count} 张）", "current")
        if current_count != self._all_count or current_count == 0:
            self.scope_combo.addItem(f"全部照片（{self._all_count} 张）", "all")
        form.addWidget(self.scope_combo, row, 1)
        row += 1

        form.addWidget(self._form_label("目标文件夹"), row, 0)
        root_row = QHBoxLayout()
        root_row.setSpacing(8)
        self.root_edit = QLineEdit(default_root)
        self.root_edit.setPlaceholderText("选择整理后的目标文件夹")
        root_row.addWidget(self.root_edit, 1)
        self._btn_browse = QPushButton("浏览…")
        self._btn_browse.setObjectName("smallButton")
        self._btn_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_browse.clicked.connect(self._browse_root)
        root_row.addWidget(self._btn_browse)
        form.addLayout(root_row, row, 1)
        row += 1

        form.addWidget(self._form_label("文件夹结构"), row, 0)
        self.folder_combo = QComboBox()
        for scheme, label in FOLDER_SCHEMES:
            self.folder_combo.addItem(label, scheme)
        form.addWidget(self.folder_combo, row, 1)
        row += 1

        form.addWidget(self._form_label("文件命名"), row, 0)
        self.name_combo = QComboBox()
        self.name_combo.setEditable(True)
        self.name_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.name_combo.addItems(NAME_PRESETS)
        self.name_combo.setCurrentText(NAME_PRESETS[0])
        form.addWidget(self.name_combo, row, 1)
        row += 1
        v.addLayout(form)

        hint = QLabel(
            "可用变量：{date} 日期 · {time} 时间（时:分:秒）· {name} 原名（不含扩展名）· {camera} 相机型号。"
            "扩展名保持不变，重名时自动追加 _2、_3…"
        )
        hint.setObjectName("tipLabel")
        hint.setWordWrap(True)
        v.addWidget(hint)
        warning = QLabel(
            "⚠ 整理会移动磁盘上的原始文件（不会修改文件内容，也不会删除照片）。请先核对下方预览；每次整理都可以撤销。"
        )
        warning.setObjectName("warnLabel")
        warning.setWordWrap(True)
        v.addWidget(warning)

        pv_head = QHBoxLayout()
        pv_label = QLabel("预览")
        pv_label.setStyleSheet("font-weight: 600;")
        pv_head.addWidget(pv_label)
        pv_head.addStretch(1)
        self.summary_label = QLabel("")
        self.summary_label.setObjectName("mutedLabel")
        pv_head.addWidget(self.summary_label)
        v.addLayout(pv_head)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["处理", "原位置", "整理后位置"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.setShowGrid(False)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        v.addWidget(self.table, 1)

        self._progress_row = QWidget()
        pr = QHBoxLayout(self._progress_row)
        pr.setContentsMargins(0, 0, 0, 0)
        pr.setSpacing(10)
        self.progress_bar = QProgressBar()
        self.progress_bar.setMinimumWidth(200)
        self.progress_bar.setMaximumWidth(320)
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(0)
        pr.addWidget(self.progress_bar)
        self.progress_label = QLabel("")
        self.progress_label.setObjectName("statusLabel")
        pr.addWidget(self.progress_label, 1)
        self.btn_stop = QPushButton("停止")
        self.btn_stop.setObjectName("smallButton")
        self.btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stop.clicked.connect(self._on_stop)
        pr.addWidget(self.btn_stop)
        self._progress_row.setVisible(False)
        v.addWidget(self._progress_row)

        footer = QHBoxLayout()
        self.btn_undo = QPushButton("撤销上一次整理")
        self.btn_undo.setObjectName("ghostButton")
        self.btn_undo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_undo.clicked.connect(self._on_undo)
        footer.addWidget(self.btn_undo)
        footer.addStretch(1)
        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.clicked.connect(self.reject)
        footer.addWidget(self.btn_cancel)
        self.btn_execute = QPushButton("执行整理")
        self.btn_execute.setObjectName("primaryButton")
        self.btn_execute.setEnabled(False)
        self.btn_execute.clicked.connect(self._on_execute)
        footer.addWidget(self.btn_execute)
        v.addLayout(footer)

        self.scope_combo.currentIndexChanged.connect(self._schedule_preview)
        self.root_edit.textChanged.connect(self._schedule_preview)
        self.folder_combo.currentIndexChanged.connect(self._schedule_preview)
        self.name_combo.currentTextChanged.connect(self._schedule_preview)
        self._refresh_undo_button()
        self._update_preview()

    @staticmethod
    def _form_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("metaKey")
        return label

    # ---------- 预览 ----------
    def _options(self) -> OrganizeOptions:
        return OrganizeOptions(
            root=self.root_edit.text().strip(),
            folder_scheme=str(self.folder_combo.currentData() or "ym"),
            pattern=self.name_combo.currentText().strip() or "{name}",
        )

    def _browse_root(self) -> None:
        current = self.root_edit.text().strip()
        start = current if os.path.isdir(current) else ""
        chosen = QFileDialog.getExistingDirectory(self, "选择整理的目标文件夹", start)
        if chosen:
            self.root_edit.setText(chosen.replace("/", os.sep))

    def _schedule_preview(self, *args) -> None:
        if not self._executing:
            self._preview_timer.start()

    def _update_preview(self) -> None:
        if self._executing:
            return
        scope = self.scope_combo.currentData() or "all"
        if scope == "current":
            ids = [p.id for p in self._current_photos]
        else:
            ids = [p.id for p in self._organizer.photos.list_all(include_missing=False)]
        try:
            plan = self._organizer.build_plan(ids, self._options())
        except Exception:
            plan = None
        self._plan = plan
        self.table.setRowCount(0)
        if plan is None:
            self.summary_label.setText("无法生成预览，请检查目标文件夹")
            self.btn_execute.setEnabled(False)
            self.btn_execute.setText("执行整理")
            return
        items = plan.items
        shown = items[:PREVIEW_LIMIT]
        self.table.setRowCount(len(shown))
        status_map = {"move": ("移动", theme.ACCENT), "keep": ("不变", theme.MUTED), "conflict": ("跳过", theme.DANGER)}
        for row, item in enumerate(shown):
            label, color = status_map.get(item.action, (item.action, theme.MUTED))
            it0 = QTableWidgetItem(label)
            it0.setForeground(QColor(color))
            it0.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            it0.setFlags(Qt.ItemFlag.ItemIsEnabled)
            it1 = QTableWidgetItem(item.old_path)
            it1.setToolTip(item.old_path)
            it1.setForeground(QColor("#3B342D"))
            it1.setFlags(Qt.ItemFlag.ItemIsEnabled)
            if item.action == "conflict":
                new_text = f"（跳过：{item.reason}）" if item.reason else "（跳过）"
                new_color = QColor("#B45A4F")
            else:
                new_text = item.new_path
                new_color = QColor(theme.TEXT if item.action == "move" else theme.MUTED)
            it2 = QTableWidgetItem(new_text)
            it2.setToolTip(item.new_path or item.reason)
            it2.setForeground(new_color)
            it2.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(row, 0, it0)
            self.table.setItem(row, 1, it1)
            self.table.setItem(row, 2, it2)
        moves = len(plan.moves)
        keeps = len(plan.keeps)
        conflicts = len(plan.conflicts)
        if not items:
            self.summary_label.setText("没有可整理的照片")
        else:
            summary = f"共 {len(items)} 张：将移动 {moves} 张 · 不变 {keeps} 张 · 跳过 {conflicts} 张"
            if len(items) > PREVIEW_LIMIT:
                summary += f"（仅预览前 {PREVIEW_LIMIT} 条）"
            self.summary_label.setText(summary)
        self.btn_execute.setText("执行整理" if moves == 0 else f"执行整理（{moves} 张）")
        self.btn_execute.setEnabled(moves > 0 and not self._executing)

    # ---------- 忙碌状态与进度 ----------
    def _set_busy(self, busy: bool) -> None:
        self._executing = busy
        for widget in (self.scope_combo, self.root_edit, self._btn_browse, self.folder_combo, self.name_combo):
            widget.setEnabled(not busy)
        self._progress_row.setVisible(busy)
        self.btn_stop.setVisible(busy)
        self.btn_stop.setEnabled(busy)
        self.btn_cancel.setEnabled(not busy)
        if busy:
            self.btn_execute.setEnabled(False)
            self.btn_undo.setEnabled(False)
        else:
            self._refresh_undo_button()

    def _on_progress(self, cur: int, total: int, label: str) -> None:
        if total > 0:
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(cur)
            self.progress_label.setText(f"{label}  （{cur}/{total}）" if label else f"{cur}/{total}")
        else:
            self.progress_bar.setRange(0, 0)
            self.progress_label.setText(label or "处理中…")

    def _refresh_undo_button(self) -> None:
        op = self._organizer.latest_undo_info()
        if op is not None:
            count = len(op.get("payload", []))
            self.btn_undo.setText(f"撤销上一次整理（{count} 张）")
            self.btn_undo.setToolTip(f"撤销：{op.get('description', '整理照片')}")
            self.btn_undo.setEnabled(not self._executing)
        else:
            self.btn_undo.setText("撤销上一次整理")
            self.btn_undo.setToolTip("还没有可撤销的整理操作")
            self.btn_undo.setEnabled(False)

    def _on_stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self.btn_stop.setEnabled(False)
            self.progress_label.setText("正在停止…")

    # ---------- 执行 ----------
    def _on_execute(self) -> None:
        if self._executing or self._plan is None:
            return
        plan = self._plan
        moves = plan.moves
        if not moves:
            return
        root = self.root_edit.text().strip()
        answer = QMessageBox.question(
            self,
            "确认整理照片",
            f"将把 {len(moves)} 张照片移动到：\n{root}\n\n"
            "原始文件会被移动（文件内容不会改变）。整理完成后可以随时撤销。\n\n是否继续？",
            YES | NO,
            YES,
        )
        if answer != YES:
            return
        self._set_busy(True)
        self.progress_bar.setRange(0, max(1, len(moves)))
        self.progress_bar.setValue(0)
        self.progress_label.setText("正在整理…")
        task = Task(
            lambda t: self._organizer.execute_plan(
                plan,
                progress=lambda c, tot, label: t.report(c, tot, label),
                cancel=lambda: t.is_cancelled(),
            ),
            "organize_execute",
        )
        self._task = task
        self._task_kind = "execute"
        task.signals.progress.connect(self._on_progress)
        task.signals.finished.connect(self._on_execute_done)
        task.signals.failed.connect(self._on_task_failed)
        QThreadPool.globalInstance().start(task)

    def _on_execute_done(self, result: Any) -> None:
        self._task = None
        self._task_kind = None
        self._set_busy(False)
        moved = result.moved
        failed = result.failed
        cancelled = result.cancelled
        if moved:
            self.changed.emit()
        lines = [f"已移动 {moved} 张照片。" if moved else "没有照片被移动。"]
        if cancelled:
            lines.append("操作被手动停止；已经移动的照片仍可撤销。")
        if failed:
            lines.append(f"有 {len(failed)} 张未能移动：")
            for path, error in failed[:8]:
                lines.append(f"· {os.path.basename(path)}：{error}")
            if len(failed) > 8:
                lines.append(f"… 以及另外 {len(failed) - 8} 张")
        if moved and not failed and not cancelled:
            title = "整理完成"
        elif cancelled:
            title = "整理已停止"
        elif moved:
            title = "部分完成"
        else:
            title = "未能整理"
        self._refresh_undo_button()
        self._update_preview()
        QMessageBox.information(self, title, "\n".join(lines))

    def _on_task_failed(self, message: str) -> None:
        kind = self._task_kind
        self._task = None
        self._task_kind = None
        self._set_busy(False)
        self._refresh_undo_button()
        self._update_preview()
        title = "撤销失败" if kind == "undo" else "整理失败"
        QMessageBox.warning(self, title, f"操作时出错：\n{message}")

    # ---------- 撤销 ----------
    def _on_undo(self) -> None:
        if self._executing:
            return
        op = self._organizer.latest_undo_info()
        if op is None:
            return
        answer = QMessageBox.question(
            self,
            "撤销上一次整理",
            f"将把上一次整理的 {len(op.get('payload', []))} 张照片移回原位置。\n\n是否继续？",
            YES | NO,
            YES,
        )
        if answer != YES:
            return
        self._set_busy(True)
        self.progress_bar.setRange(0, 0)
        self.progress_label.setText("正在撤销…")
        task = Task(
            lambda t: self._organizer.undo_last(
                progress=lambda c, tot, label: t.report(c, tot, label),
                cancel=lambda: t.is_cancelled(),
            ),
            "organize_undo",
        )
        self._task = task
        self._task_kind = "undo"
        task.signals.progress.connect(self._on_progress)
        task.signals.finished.connect(self._on_undo_done)
        task.signals.failed.connect(self._on_task_failed)
        QThreadPool.globalInstance().start(task)

    def _on_undo_done(self, result: Any) -> None:
        self._task = None
        self._task_kind = None
        self._set_busy(False)
        if result.nothing_to_undo:
            self._refresh_undo_button()
            self._update_preview()
            QMessageBox.information(self, "撤销", "没有可以撤销的整理操作。")
            return
        if result.restored:
            self.changed.emit()
        lines: list[str] = []
        if result.restored:
            lines.append(f"已把 {result.restored} 张照片移回原位置。")
        real_failed = [(p, e) for p, e in result.failed if p]
        if real_failed:
            lines.append(f"有 {len(real_failed)} 张未能撤销：")
            for path, error in real_failed[:8]:
                lines.append(f"· {os.path.basename(path)}：{error}")
            if len(real_failed) > 8:
                lines.append(f"… 以及另外 {len(real_failed) - 8} 张")
        cancelled = any(not p for p, _ in result.failed)
        if cancelled:
            lines.append("撤销被手动停止；剩余照片仍可再次撤销。")
        if not lines:
            lines.append("没有照片被撤销。")
        if result.restored and not real_failed and not cancelled:
            title = "撤销完成"
        else:
            title = "撤销未全部完成"
        self._refresh_undo_button()
        self._update_preview()
        QMessageBox.information(self, title, "\n".join(lines))

    # ---------- 关闭保护 ----------
    def reject(self) -> None:
        if self._executing:
            self._on_stop()
            return
        super().reject()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._executing:
            self._on_stop()
            event.ignore()
            return
        super().closeEvent(event)
