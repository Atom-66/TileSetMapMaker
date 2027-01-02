# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66

import sys
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ...core.localization import get_localization, tr
from ...core.updater.installer import detect_distribution
from ...version import (
    APP_AUTHOR,
    APP_COPYRIGHT,
    APP_LICENSE_NAME,
    APP_LICENSE_SPDX,
    APP_NAME,
    APP_REPO_URL,
    APP_VERSION,
)
from ..icons import IconFactory
from ..theme_manager import get_theme_manager, parse_color


def _find_project_doc(filename: str) -> Optional[Path]:
    """Locates LICENSE / THIRD_PARTY_NOTICES.md in dev tree or PyInstaller/AppImage bundle."""
    candidates = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        meipass = Path(sys._MEIPASS)
        candidates.extend([meipass / filename, meipass / "licenses" / filename])
    exe_dir = Path(sys.executable).resolve().parent
    candidates.extend([exe_dir / filename, exe_dir / "_internal" / filename])
    repo_root = Path(__file__).resolve().parents[3]
    candidates.append(repo_root / filename)

    for path in candidates:
        if path.is_file():
            return path
    return None


def _read_doc_text(filename: str, fallback: str) -> str:
    path = _find_project_doc(filename)
    if path is not None:
        try:
            return path.read_text(encoding="utf-8")
        except OSError:
            pass
    return fallback


class AboutDialog(QDialog):
    """
    Localized About dialog displaying application info, version, logo,
    authors, GPL-2.0-or-later license details, repository link, full GPL text,
    and third-party component licenses.
    """

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setMinimumSize(620, 480)
        self.resize(660, 520)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(16, 16, 16, 16)
        root_layout.setSpacing(12)

        # Header with logo, title, version
        header_row = QHBoxLayout()
        header_row.setSpacing(14)

        self.lbl_logo = QLabel(self)
        self.lbl_logo.setFixedSize(64, 64)
        self.lbl_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_icon = IconFactory.get_icon("map", size=56)
        self.lbl_logo.setPixmap(logo_icon.pixmap(56, 56))
        header_row.addWidget(self.lbl_logo)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.lbl_title = QLabel(self)
        self.lbl_version = QLabel(self)
        self.lbl_distribution = QLabel(self)
        self.lbl_license_badge = QLabel(self)
        title_col.addWidget(self.lbl_title)
        title_col.addWidget(self.lbl_version)
        title_col.addWidget(self.lbl_distribution)
        title_col.addWidget(self.lbl_license_badge)
        header_row.addLayout(title_col, 1)
        root_layout.addLayout(header_row)

        # Tabs: About / License / Third-Party Notices
        self.tabs = QTabWidget(self)

        # Tab 1: Overview
        tab_info = QWidget(self.tabs)
        info_layout = QVBoxLayout(tab_info)
        info_layout.setContentsMargins(12, 12, 12, 12)
        info_layout.setSpacing(10)

        self.lbl_overview = QLabel(tab_info)
        self.lbl_overview.setWordWrap(True)
        self.lbl_overview.setOpenExternalLinks(True)
        self.lbl_overview.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextBrowserInteraction
        )
        info_layout.addWidget(self.lbl_overview)
        info_layout.addStretch(1)
        self.tabs.addTab(tab_info, "")

        # Tab 2: Full License text (LICENSE)
        tab_license = QWidget(self.tabs)
        lic_layout = QVBoxLayout(tab_license)
        lic_layout.setContentsMargins(8, 8, 8, 8)
        self.txt_license = QPlainTextEdit(tab_license)
        self.txt_license.setReadOnly(True)
        self.txt_license.setPlainText(
            _read_doc_text(
                "LICENSE",
                f"{APP_LICENSE_NAME} ({APP_LICENSE_SPDX})\n\n"
                "https://www.gnu.org/licenses/old-licenses/gpl-2.0.txt",
            )
        )
        lic_layout.addWidget(self.txt_license)
        self.tabs.addTab(tab_license, "")

        # Tab 3: Third-party notices
        tab_third_party = QWidget(self.tabs)
        tp_layout = QVBoxLayout(tab_third_party)
        tp_layout.setContentsMargins(8, 8, 8, 8)
        self.txt_third_party = QPlainTextEdit(tab_third_party)
        self.txt_third_party.setReadOnly(True)
        self.txt_third_party.setPlainText(
            _read_doc_text(
                "THIRD_PARTY_NOTICES.md",
                "PyQt6 (GPL-3.0-only), Qt 6 (LGPL-3.0/GPL-3.0), PyQt6-sip (BSD-2-Clause), "
                "Pillow (MIT-CMU), Tabler Icons (MIT).",
            )
        )
        tp_layout.addWidget(self.txt_third_party)
        self.tabs.addTab(tab_third_party, "")

        root_layout.addWidget(self.tabs, 1)

        # Close button
        self.button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Close, self
        )
        self.button_box.rejected.connect(self.accept)
        root_layout.addWidget(self.button_box)

        self._apply_language()
        get_localization().languageChanged.connect(self._apply_language)
        get_theme_manager().theme_changed.connect(self._on_theme_changed)

    def _on_theme_changed(self, *_args) -> None:
        self._refresh_overview()

    def _refresh_overview(self) -> None:
        muted = parse_color(
            get_theme_manager().get_active_theme().token("text_secondary")
        ).name()
        overview_html = (
            f"<p>{tr('dialog.about.description')}</p>"
            f"<p><b>{tr('dialog.about.authors_label')}:</b> {APP_AUTHOR} ({APP_COPYRIGHT})</p>"
            f"<p><b>{tr('dialog.about.opensource_label')}:</b> {tr('dialog.about.opensource_text')}</p>"
            f"<p><b>{tr('dialog.about.repo_label')}:</b> "
            f"<a href='{APP_REPO_URL}'>{APP_REPO_URL}</a></p>"
            f"<p><b>{tr('dialog.about.user_content_label')}:</b> "
            f"{tr('dialog.about.user_content_text')}</p>"
            f"<p style='color:{muted}; font-size:11px;'>{tr('dialog.about.no_warranty')}</p>"
        )
        self.lbl_overview.setText(overview_html)

    def _apply_language(self, _lang: Optional[str] = None) -> None:
        self.setWindowTitle(tr("dialog.about.title"))
        self.lbl_title.setText(f"<h2 style='margin:0;'>{APP_NAME}</h2>")
        self.lbl_version.setText(
            f"<b>{tr('dialog.about.version')}:</b> {APP_VERSION}"
        )
        dist = detect_distribution()
        self.lbl_distribution.setText(
            f"<b>{tr('dialog.about.distribution')}:</b> {tr(dist.display_label_key)}"
        )
        self.lbl_license_badge.setText(
            f"<b>{tr('dialog.about.license_label')}:</b> {APP_LICENSE_NAME} ({APP_LICENSE_SPDX})"
        )

        self.tabs.setTabText(0, tr("dialog.about.tab_info"))
        self.tabs.setTabText(1, tr("dialog.about.tab_license"))
        self.tabs.setTabText(2, tr("dialog.about.tab_third_party"))

        self._refresh_overview()

        close_btn = self.button_box.button(QDialogButtonBox.StandardButton.Close)
        if close_btn is not None:
            close_btn.setText(tr("common.close"))
