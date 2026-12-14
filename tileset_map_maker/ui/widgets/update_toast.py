# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Non-blocking, theme-aware bottom-right toast notification widget for automatic updates."""

from __future__ import annotations

from typing import Callable, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from tileset_map_maker.core.localization import get_localization, tr
from tileset_map_maker.core.updater import (
    MODE_AUTO_NEXT_LAUNCH,
    MODE_MANUAL,
    UpdateArtifact,
    UpdateManager,
    UpdateRelease,
)
from tileset_map_maker.ui.dialogs.update_dialog import _fmt_bytes, _fmt_eta
from tileset_map_maker.ui.icons import IconFactory
from tileset_map_maker.ui.theme_manager import get_theme_manager


class UpdateToastWidget(QFrame):
    """
    Non-blocking bottom-right overlay toast anchored inside MainWindow.
    Never steals keyboard focus, never blocks map painting or floating docks,
    and updates in place across Available -> Downloading -> Verifying -> Ready / Error.
    """

    def __init__(
        self,
        update_manager: UpdateManager,
        *,
        on_restart_requested: Optional[Callable[[], None]] = None,
        on_open_details: Optional[Callable[[], None]] = None,
        parent: QWidget,
    ):
        super().__init__(parent)
        self.update_manager = update_manager
        self._on_restart_requested = on_restart_requested
        self._on_open_details = on_open_details
        self._dismissed_available_version: Optional[str] = None
        self._user_closed_during_download: bool = False
        self._mode_state: str = "hidden"  # available | downloading | verifying | ready | error

        self.setObjectName("UpdateToastWidget")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedWidth(356)
        self.setVisible(False)

        self._build_ui()
        self._apply_theme()
        self._connect_signals()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 10, 10)
        root.setSpacing(6)

        # Header row: icon + title + top-right X button
        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(8)

        self.lbl_icon = QLabel(self)
        self.lbl_icon.setFixedSize(20, 20)
        self.lbl_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hdr.addWidget(self.lbl_icon)

        self.lbl_title = QLabel("", self)
        self.lbl_title.setStyleSheet("font-weight: 600;")
        self.lbl_title.setWordWrap(True)
        hdr.addWidget(self.lbl_title, 1)

        self.btn_close = QToolButton(self)
        self.btn_close.setIcon(IconFactory.get_icon("close", 12))
        self.btn_close.setAutoRaise(True)
        self.btn_close.setFixedSize(22, 22)
        self.btn_close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_close.setToolTip(tr("updater.toast.close_tooltip"))
        self.btn_close.clicked.connect(self._on_close_clicked)
        hdr.addWidget(self.btn_close, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(hdr)

        # Subtitle / detail line (size, stats, or error description)
        self.lbl_detail = QLabel("", self)
        self.lbl_detail.setWordWrap(True)
        root.addWidget(self.lbl_detail)

        # Green progress bar (visible during downloading / verifying)
        self.progress_bar = QProgressBar(self)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFixedHeight(16)
        self.progress_bar.setVisible(False)
        root.addWidget(self.progress_bar)

        # Action buttons row
        self.btn_row_widget = QWidget(self)
        btn_row = QHBoxLayout(self.btn_row_widget)
        btn_row.setContentsMargins(0, 2, 0, 0)
        btn_row.setSpacing(6)

        self.btn_primary = QPushButton("", self)
        self.btn_primary.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_primary.clicked.connect(self._on_primary_clicked)
        btn_row.addWidget(self.btn_primary)

        self.btn_secondary = QPushButton(tr("updater.btn_later"), self)
        self.btn_secondary.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_secondary.clicked.connect(self._on_later_clicked)
        btn_row.addWidget(self.btn_secondary)

        btn_row.addStretch(1)
        root.addWidget(self.btn_row_widget)

    def _apply_theme(self, *_args) -> None:
        theme = get_theme_manager().get_active_theme()
        bg = theme.token("surface", "#1f2430")
        fg = theme.token("text", "#e5e7eb")
        muted = theme.token("text_muted", "#9ca3af")
        border = theme.token("border", "#374151")
        self.setStyleSheet(
            f"QFrame#UpdateToastWidget {{"
            f"  background-color: {bg};"
            f"  color: {fg};"
            f"  border: 1px solid {border};"
            f"  border-radius: 8px;"
            f"}}"
            f"QFrame#UpdateToastWidget QLabel {{ color: {fg}; background: transparent; border: none; }}"
        )
        self.lbl_detail.setStyleSheet(f"color: {muted}; font-size: 11px;")
        self.progress_bar.setStyleSheet(
            "QProgressBar { border: 1px solid rgba(128,128,128,0.4); border-radius: 4px; "
            "background-color: rgba(128,128,128,0.18); color: #ffffff; text-align: center; font-size: 11px; } "
            "QProgressBar::chunk { background-color: #22c55e; border-radius: 3px; }"
        )

    def _connect_signals(self) -> None:
        um = self.update_manager
        um.update_available.connect(self._on_update_available)
        um.download_started.connect(self._on_download_started)
        um.download_progress.connect(self._on_download_progress)
        um.download_ready.connect(self._on_download_ready)
        um.error_occurred.connect(self._on_error)
        um.state_changed.connect(self._on_state_changed)
        get_theme_manager().theme_changed.connect(self._apply_theme)
        get_localization().languageChanged.connect(self._retranslate)

    def reposition(self) -> None:
        """Anchor toast cleanly in the bottom-right corner of MainWindow above status bar."""
        parent = self.parentWidget()
        if parent is None:
            return
        self.adjustSize()
        margin = 14
        sb_h = 0
        if hasattr(parent, "statusBar") and parent.statusBar() is not None and parent.statusBar().isVisible():
            sb_h = parent.statusBar().height()
        x = max(margin, parent.width() - self.width() - margin)
        y = max(margin, parent.height() - sb_h - self.height() - margin)
        self.move(x, y)
        if self.isVisible():
            self.raise_()

    def _show_toast(self) -> None:
        self.setVisible(True)
        self.reposition()

    def _set_header_icon(self, icon_name: str, green_badge: bool = False) -> None:
        pm = IconFactory.get_icon(icon_name, 16).pixmap(16, 16)
        self.lbl_icon.setPixmap(pm)
        if green_badge:
            self.lbl_icon.setStyleSheet(
                "background-color: #16a34a; border-radius: 10px; padding: 2px;"
            )
        else:
            self.lbl_icon.setStyleSheet("background: transparent;")

    # --- UpdateManager signal handlers ---
    def _on_update_available(
        self, release: UpdateRelease, artifact: Optional[UpdateArtifact]
    ) -> None:
        if artifact is None:
            return
        if self.update_manager.state in ("downloading", "verifying", "ready"):
            return
        mode = self.update_manager.get_update_mode()
        if mode == MODE_MANUAL:
            return
        if self._dismissed_available_version == release.version:
            return
        self._mode_state = "available"
        self._set_header_icon("update", green_badge=False)
        self.lbl_title.setText(tr("updater.toast.available_title", version=release.version))
        self.lbl_detail.setText(
            tr("updater.toast.available_detail", size=_fmt_bytes(artifact.size_bytes))
        )
        self.progress_bar.setVisible(False)
        self.btn_primary.setText(tr("updater.toast.btn_download"))
        self.btn_primary.setIcon(IconFactory.get_icon("download", 14))
        self.btn_primary.setVisible(True)
        self.btn_secondary.setText(tr("updater.btn_later"))
        self.btn_secondary.setVisible(True)
        self.btn_row_widget.setVisible(True)
        self._show_toast()

    def _notifications_enabled(self) -> bool:
        try:
            return bool(self.update_manager.config_manager.get_app_setting("update_show_notifications", True))
        except Exception:
            return True

    def _on_download_started(self, release: UpdateRelease, artifact: UpdateArtifact) -> None:
        if not self._notifications_enabled():
            return
        self._user_closed_during_download = False
        self._mode_state = "downloading"
        self._set_header_icon("download", green_badge=False)
        self.lbl_title.setText(tr("updater.toast.downloading_title", version=release.version))
        if artifact.size_bytes > 0:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(0)
            self.lbl_detail.setText(
                tr(
                    "updater.toast.downloading_detail",
                    done=_fmt_bytes(0),
                    total=_fmt_bytes(artifact.size_bytes),
                    speed="0 B/s",
                    eta="—",
                )
            )
        else:
            self.progress_bar.setRange(0, 0)
            self.lbl_detail.setText(tr("updater.status_downloading"))
        self.progress_bar.setVisible(True)
        self.btn_row_widget.setVisible(False)
        self._show_toast()

    def _on_download_progress(
        self, downloaded: int, total: int, speed_bps: float, eta_sec: float
    ) -> None:
        if self._user_closed_during_download or not self._notifications_enabled():
            return
        rel = self.update_manager.latest_release
        ver = rel.version if rel else ""
        self._mode_state = "downloading"
        self.lbl_title.setText(tr("updater.toast.downloading_title", version=ver))
        self.progress_bar.setVisible(True)
        self.btn_row_widget.setVisible(False)
        if total > 0:
            pct = int(min(100, round(downloaded * 100.0 / total)))
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(pct)
            self.lbl_detail.setText(
                tr(
                    "updater.toast.downloading_detail",
                    done=_fmt_bytes(downloaded),
                    total=_fmt_bytes(total),
                    speed=f"{_fmt_bytes(int(speed_bps))}/s",
                    eta=_fmt_eta(eta_sec),
                )
            )
        else:
            self.progress_bar.setRange(0, 0)
            self.lbl_detail.setText(
                tr("updater.status_progress_unknown", done=_fmt_bytes(downloaded))
            )
        if not self.isVisible():
            self._show_toast()
        else:
            self.reposition()

    def _on_state_changed(self, state: str) -> None:
        if state == "verifying" and not self._user_closed_during_download and self._notifications_enabled():
            rel = self.update_manager.latest_release
            ver = rel.version if rel else ""
            self._mode_state = "verifying"
            self.lbl_title.setText(tr("updater.toast.verifying_title", version=ver))
            self.lbl_detail.setText(tr("updater.status_verifying"))
            self.progress_bar.setRange(0, 0)
            self.progress_bar.setVisible(True)
            self.btn_row_widget.setVisible(False)
            self._show_toast()

    def _on_download_ready(self, _staged_path: str) -> None:
        self._user_closed_during_download = False
        rel = self.update_manager.latest_release
        ver = rel.version if rel else self.update_manager.get_latest_known_version()
        self._mode_state = "ready"
        self._set_header_icon("check", green_badge=True)
        self.lbl_title.setText(tr("updater.toast.ready_title", version=ver))
        if self.update_manager.get_update_mode() == MODE_AUTO_NEXT_LAUNCH:
            self.lbl_detail.setText(tr("updater.toast.ready_detail_next_launch"))
        else:
            self.lbl_detail.setText(tr("updater.toast.ready_detail"))
        self.progress_bar.setVisible(False)
        self.btn_primary.setText(tr("updater.toast.btn_restart_install"))
        self.btn_primary.setIcon(IconFactory.get_icon("update", 14))
        self.btn_primary.setVisible(True)
        self.btn_secondary.setText(tr("updater.btn_later"))
        self.btn_secondary.setVisible(True)
        self.btn_row_widget.setVisible(True)
        self._show_toast()

    def _on_error(self, message: str) -> None:
        self._user_closed_during_download = False
        self._mode_state = "error"
        self._set_header_icon("close", green_badge=False)
        self.lbl_title.setText(tr("updater.toast.error_title"))
        self.lbl_detail.setText(message)
        self.progress_bar.setVisible(False)
        self.btn_primary.setText(tr("updater.btn_retry"))
        self.btn_primary.setIcon(IconFactory.get_icon("refresh", 14))
        self.btn_primary.setVisible(True)
        has_release_url = bool(self.update_manager.get_safe_release_url())
        if has_release_url:
            self.btn_secondary.setText(tr("updater.btn_open_release_page"))
            self.btn_secondary.setVisible(True)
        else:
            self.btn_secondary.setVisible(False)
        self.btn_row_widget.setVisible(True)
        self._show_toast()

    # --- Button actions ---
    def _on_close_clicked(self) -> None:
        """Hides the toast ONLY; NEVER cancels an active background download."""
        if self.update_manager.state in ("downloading", "verifying"):
            self._user_closed_during_download = True
        elif self._mode_state == "available" and self.update_manager.latest_release is not None:
            self._dismissed_available_version = self.update_manager.latest_release.version
        self.setVisible(False)

    def _on_later_clicked(self) -> None:
        if self._mode_state == "error":
            from PyQt6.QtCore import QUrl
            from PyQt6.QtGui import QDesktopServices
            url = self.update_manager.get_safe_release_url()
            if url:
                QDesktopServices.openUrl(QUrl(url))
            return
        if self._mode_state == "available" and self.update_manager.latest_release is not None:
            self._dismissed_available_version = self.update_manager.latest_release.version
        self.setVisible(False)

    def _on_primary_clicked(self) -> None:
        if self._mode_state == "available":
            self.update_manager.start_download()
        elif self._mode_state == "ready":
            self.setVisible(False)
            if self._on_restart_requested is not None:
                self._on_restart_requested()
        elif self._mode_state == "error":
            self.update_manager.retry_last_operation()

    def _retranslate(self, *_args) -> None:
        self.btn_close.setToolTip(tr("updater.toast.close_tooltip"))
        self.btn_secondary.setText(tr("updater.btn_later"))
        if not self.isVisible():
            return
        rel = self.update_manager.latest_release
        ver = rel.version if rel else ""
        if self._mode_state == "available" and self.update_manager.latest_artifact is not None:
            self.lbl_title.setText(tr("updater.toast.available_title", version=ver))
            self.lbl_detail.setText(
                tr(
                    "updater.toast.available_detail",
                    size=_fmt_bytes(self.update_manager.latest_artifact.size_bytes),
                )
            )
            self.btn_primary.setText(tr("updater.toast.btn_download"))
        elif self._mode_state == "ready":
            self.lbl_title.setText(tr("updater.toast.ready_title", version=ver))
            self.btn_primary.setText(tr("updater.toast.btn_restart_install"))
        elif self._mode_state == "error":
            self.lbl_title.setText(tr("updater.toast.error_title"))
            self.btn_primary.setText(tr("updater.btn_retry"))
        self.reposition()
