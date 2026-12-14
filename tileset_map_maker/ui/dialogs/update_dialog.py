# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Compact, theme-aware, bilingual UpdateDialog for TileSet Map Maker."""

from __future__ import annotations

from typing import Callable, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from tileset_map_maker.core.localization import get_localization, tr
from tileset_map_maker.core.updater import (
    UpdateArtifact,
    UpdateManager,
    UpdateRelease,
    extract_localized_release_notes,
)
from tileset_map_maker.ui.icons import IconFactory


def _fmt_bytes(n: int) -> str:
    val = float(max(0, n))
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024.0 or unit == "GB":
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{val:.1f} GB"


def _fmt_eta(seconds: float) -> str:
    sec = int(max(0, round(seconds)))
    if sec < 60:
        return f"{sec}s"
    mins, rem = divmod(sec, 60)
    return f"{mins}m {rem:02d}s"


class UpdateDialog(QDialog):
    """Displays available update metadata, release notes, download progress, and install actions."""

    def __init__(
        self,
        update_manager: UpdateManager,
        *,
        on_restart_requested: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.update_manager = update_manager
        self._on_restart_requested = on_restart_requested

        self.setWindowTitle(tr("updater.dialog_title"))
        self.setMinimumSize(520, 420)
        self.resize(580, 480)
        self._build_ui()
        self._connect_signals()
        self.refresh_from_manager()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        self.lbl_header = QLabel(tr("updater.dialog_title"), self)
        self.lbl_header.setStyleSheet("font-size: 15px; font-weight: 600;")
        layout.addWidget(self.lbl_header)

        info_form = QFormLayout()
        info_form.setContentsMargins(0, 0, 0, 0)
        info_form.setSpacing(6)
        info_form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self.lbl_current_ver = QLabel(self.update_manager.current_version, self)
        self.lbl_distribution = QLabel(tr(self.update_manager.distribution.display_label_key), self)
        self.lbl_new_ver = QLabel("—", self)
        self.lbl_size = QLabel("—", self)
        self.lbl_date = QLabel("—", self)
        info_form.addRow(tr("updater.current_version"), self.lbl_current_ver)
        info_form.addRow(tr("updater.distribution_label"), self.lbl_distribution)
        info_form.addRow(tr("updater.new_version"), self.lbl_new_ver)
        info_form.addRow(tr("updater.file_size"), self.lbl_size)
        info_form.addRow(tr("updater.release_date"), self.lbl_date)
        layout.addLayout(info_form)

        self.lbl_notes_hdr = QLabel(tr("updater.release_notes"), self)
        self.lbl_notes_hdr.setStyleSheet("font-weight: 600;")
        layout.addWidget(self.lbl_notes_hdr)

        self.txt_notes = QTextBrowser(self)
        self.txt_notes.setReadOnly(True)
        self.txt_notes.setOpenExternalLinks(False)
        self.txt_notes.setOpenLinks(False)
        self.txt_notes.setMinimumHeight(160)
        layout.addWidget(self.txt_notes, 1)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(False)
        self.progress_bar.setStyleSheet(
            "QProgressBar { border: 1px solid rgba(128,128,128,0.35); border-radius: 4px; "
            "text-align: center; min-height: 16px; } "
            "QProgressBar::chunk { background-color: #22c55e; border-radius: 3px; }"
        )
        layout.addWidget(self.progress_bar)

        self.lbl_status = QLabel("", self)
        self.lbl_status.setWordWrap(True)
        layout.addWidget(self.lbl_status)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 4, 0, 0)
        btn_row.setSpacing(8)

        self.btn_check = QPushButton(tr("updater.btn_check_now"), self)
        self.btn_check.setIcon(IconFactory.get_icon("update", 14))
        self.btn_check.clicked.connect(lambda: self.update_manager.check_for_updates(user_initiated=True))
        btn_row.addWidget(self.btn_check)

        btn_row.addStretch(1)

        self.btn_later = QPushButton(tr("updater.btn_later"), self)
        self.btn_later.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_later)

        self.btn_cancel = QPushButton(tr("updater.btn_cancel_download"), self)
        self.btn_cancel.setVisible(False)
        self.btn_cancel.clicked.connect(self.update_manager.cancel_download)
        btn_row.addWidget(self.btn_cancel)

        self.btn_open_release = QPushButton(tr("updater.btn_open_release_page"), self)
        self.btn_open_release.setVisible(False)
        self.btn_open_release.clicked.connect(self._on_open_release_clicked)
        btn_row.addWidget(self.btn_open_release)

        self.btn_retry = QPushButton(tr("updater.btn_retry"), self)
        self.btn_retry.setVisible(False)
        self.btn_retry.clicked.connect(self._on_retry_clicked)
        btn_row.addWidget(self.btn_retry)

        self.btn_next_launch = QPushButton(tr("updater.btn_next_launch"), self)
        self.btn_next_launch.setVisible(False)
        self.btn_next_launch.clicked.connect(self._on_next_launch_clicked)
        btn_row.addWidget(self.btn_next_launch)

        self.btn_download = QPushButton(tr("updater.btn_download_install"), self)
        self.btn_download.setIcon(IconFactory.get_icon("download", 14))
        self.btn_download.setVisible(False)
        self.btn_download.clicked.connect(self.update_manager.start_download)
        btn_row.addWidget(self.btn_download)

        self.btn_restart = QPushButton(tr("updater.btn_restart_update"), self)
        self.btn_restart.setIcon(IconFactory.get_icon("refresh", 14))
        self.btn_restart.setVisible(False)
        self.btn_restart.clicked.connect(self._on_restart_clicked)
        btn_row.addWidget(self.btn_restart)

        layout.addLayout(btn_row)

    def _connect_signals(self) -> None:
        um = self.update_manager
        um.check_started.connect(self._on_check_started)
        um.update_available.connect(self._on_update_available)
        um.up_to_date.connect(self._on_up_to_date)
        um.download_progress.connect(self._on_download_progress)
        um.download_ready.connect(self._on_download_ready)
        um.error_occurred.connect(self._on_error)
        um.state_changed.connect(lambda _s: self._update_buttons())

    def refresh_from_manager(self) -> None:
        um = self.update_manager
        self.lbl_current_ver.setText(um.current_version)
        self.lbl_distribution.setText(tr(um.distribution.display_label_key))
        if um.latest_release is not None:
            self._populate_release(um.latest_release, um.latest_artifact)
        if um.state == "checking":
            self.lbl_status.setText(tr("updater.status_checking"))
        elif um.state == "downloading":
            self.progress_bar.setVisible(True)
            done, total, speed, eta = um.last_progress
            if done > 0 or total > 0:
                self._on_download_progress(done, total, speed, eta)
            else:
                self.lbl_status.setText(tr("updater.status_downloading"))
        elif um.state == "verifying":
            self.progress_bar.setVisible(True)
            self.progress_bar.setRange(0, 0)
            self.lbl_status.setText(tr("updater.status_verifying"))
        elif um.state == "installing":
            self.progress_bar.setVisible(True)
            self.progress_bar.setRange(0, 0)
            self.lbl_status.setText(tr("updater.status_installing"))
        elif um.state == "ready":
            self.progress_bar.setVisible(True)
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(100)
            self.lbl_status.setText(tr("updater.status_ready"))
        elif um.state == "error" and um.last_error:
            self.lbl_status.setText(um.last_error)
        elif um.latest_release is None:
            self.lbl_status.setText(tr("updater.status_up_to_date", version=um.current_version))
        self._update_buttons()

    def _populate_release(
        self, release: UpdateRelease, artifact: Optional[UpdateArtifact]
    ) -> None:
        self.lbl_new_ver.setText(release.version)
        self.lbl_date.setText((release.published_at or "—")[:10])
        if artifact is not None:
            self.lbl_size.setText(f"{_fmt_bytes(artifact.size_bytes)} ({artifact.filename})")
        else:
            self.lbl_size.setText(tr("updater.no_compatible_pkg_short"))
        lang = get_localization().get_language()
        notes = extract_localized_release_notes(release.body_markdown, lang)
        self.txt_notes.setMarkdown(notes or tr("updater.no_release_notes"))

    def _update_buttons(self) -> None:
        st = self.update_manager.state
        has_art = self.update_manager.latest_artifact is not None
        has_release_url = bool(self.update_manager.get_safe_release_url())
        self.btn_check.setEnabled(st not in ("checking", "downloading", "verifying", "installing"))
        self.btn_download.setVisible(st == "available" and has_art)
        self.btn_cancel.setVisible(st == "downloading")
        self.btn_retry.setVisible(st == "error")
        self.btn_open_release.setVisible(
            has_release_url and (st == "error" or (st == "available" and not has_art))
        )
        self.btn_restart.setVisible(st == "ready")
        self.btn_next_launch.setVisible(st == "ready")
        if st == "verifying":
            self.progress_bar.setVisible(True)
            self.progress_bar.setRange(0, 0)
            self.lbl_status.setText(tr("updater.status_verifying"))
        elif st == "installing":
            self.progress_bar.setVisible(True)
            self.progress_bar.setRange(0, 0)
            self.lbl_status.setText(tr("updater.status_installing"))

    def _on_check_started(self) -> None:
        self.progress_bar.setVisible(False)
        self.lbl_status.setText(tr("updater.status_checking"))
        self._update_buttons()

    def _on_update_available(
        self, release: UpdateRelease, artifact: Optional[UpdateArtifact]
    ) -> None:
        self._populate_release(release, artifact)
        if artifact is None:
            self.lbl_status.setText(tr("updater.err_no_compatible_pkg"))
        else:
            self.lbl_status.setText(tr("updater.status_available", version=release.version))
        self._update_buttons()

    def _on_up_to_date(self, version: str) -> None:
        self.lbl_new_ver.setText(version)
        self.lbl_size.setText("—")
        self.lbl_date.setText("—")
        self.txt_notes.setPlainText("")
        self.lbl_status.setText(tr("updater.status_up_to_date", version=version))
        self._update_buttons()

    def _on_download_progress(
        self, downloaded: int, total: int, speed_bps: float, eta_sec: float
    ) -> None:
        self.progress_bar.setVisible(True)
        if total > 0:
            pct = int(min(100, round(downloaded * 100.0 / total)))
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(pct)
            self.lbl_status.setText(
                tr(
                    "updater.status_progress",
                    done=_fmt_bytes(downloaded),
                    total=_fmt_bytes(total),
                    speed=f"{_fmt_bytes(int(speed_bps))}/s",
                    eta=_fmt_eta(eta_sec),
                )
            )
        else:
            self.progress_bar.setRange(0, 0)
            self.lbl_status.setText(
                tr("updater.status_progress_unknown", done=_fmt_bytes(downloaded))
            )

    def _on_download_ready(self, _staged_path: str) -> None:
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self.lbl_status.setText(tr("updater.status_ready"))
        self._update_buttons()

    def _on_error(self, msg: str) -> None:
        self.progress_bar.setVisible(False)
        self.lbl_status.setText(msg)
        self._update_buttons()

    def _on_open_release_clicked(self) -> None:
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices
        url = self.update_manager.get_safe_release_url()
        if url:
            QDesktopServices.openUrl(QUrl(url))

    def _on_retry_clicked(self) -> None:
        self.update_manager.retry_last_operation()

    def _on_next_launch_clicked(self) -> None:
        if self.update_manager.schedule_install_on_next_launch():
            self.lbl_status.setText(tr("updater.status_scheduled_next_launch"))
            self.accept()

    def _on_restart_clicked(self) -> None:
        if self._on_restart_requested is not None:
            self.accept()
            self._on_restart_requested()
            return
        ok, err = self.update_manager.install_now(relaunch=True)
        if not ok:
            QMessageBox.warning(self, tr("updater.dialog_title"), err)
        else:
            self.accept()
