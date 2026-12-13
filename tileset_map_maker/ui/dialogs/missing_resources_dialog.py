# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import hashlib
import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from PIL import Image
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ...core.asset_manager import AssetManager
from ...core.localization import tr
from ...models.asset import Asset

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif"}


@dataclass
class ResourceMatchCandidate:
    """Result of matching a missing Asset against a candidate file on disk."""

    asset_id: str
    matched_path: str
    confidence: str  # "sha256" | "name_size" | "ambiguous"
    confirmed: bool = False


def _file_sha256(path: str) -> str:
    hasher = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def _image_dimensions(path: str) -> Optional[Tuple[int, int]]:
    try:
        with Image.open(path) as im:
            return int(im.width), int(im.height)
    except Exception:
        return None


def scan_folder_for_missing_assets(
    missing_assets: List[Asset], folder_path: str
) -> Dict[str, ResourceMatchCandidate]:
    """
    Recursively scans folder_path and matches missing assets using:
    1. Exact SHA-256 content hash (auto-confirmed)
    2. Exact case-insensitive filename + matching pixel dimensions (auto-confirmed if unique)
    3. Filename-only match (flagged as ambiguous, requires manual confirmation)
    Never blindly assigns a file by filename alone when dimensions don't match.
    """
    if not folder_path or not os.path.isdir(folder_path) or not missing_assets:
        return {}

    needed_hashes = {
        a.content_hash: a for a in missing_assets if getattr(a, "content_hash", "")
    }
    by_filename: Dict[str, List[str]] = {}
    all_image_files: List[str] = []

    for root, _dirs, files in os.walk(folder_path):
        for fname in files:
            ext = os.path.splitext(fname)[1].lower()
            if ext not in IMAGE_EXTENSIONS:
                continue
            full_path = os.path.join(root, fname)
            all_image_files.append(full_path)
            by_filename.setdefault(fname.casefold(), []).append(full_path)

    results: Dict[str, ResourceMatchCandidate] = {}

    # Pass 1: Exact SHA-256 match (highest confidence)
    if needed_hashes:
        hash_to_path: Dict[str, str] = {}
        for fpath in all_image_files:
            try:
                digest = _file_sha256(fpath)
            except OSError:
                continue
            if digest in needed_hashes and digest not in hash_to_path:
                hash_to_path[digest] = fpath
        for asset in missing_assets:
            if asset.content_hash and asset.content_hash in hash_to_path:
                results[asset.id] = ResourceMatchCandidate(
                    asset_id=asset.id,
                    matched_path=hash_to_path[asset.content_hash],
                    confidence="sha256",
                    confirmed=True,
                )

    # Pass 2: Filename + dimensions match (or ambiguous filename-only flag)
    for asset in missing_assets:
        if asset.id in results:
            continue
        expected_fname = (
            asset.original_filename
            or os.path.basename((asset.file_path or "").replace("\\", "/"))
        )
        if not expected_fname:
            continue
        candidates = by_filename.get(expected_fname.casefold(), [])
        if not candidates:
            continue

        dim_matches: List[str] = []
        if asset.width > 0 and asset.height > 0:
            for cand in candidates:
                dims = _image_dimensions(cand)
                if dims == (asset.width, asset.height):
                    dim_matches.append(cand)

        if len(dim_matches) == 1:
            results[asset.id] = ResourceMatchCandidate(
                asset_id=asset.id,
                matched_path=dim_matches[0],
                confidence="name_size",
                confirmed=True,
            )
        else:
            # Ambiguous: multiple candidates or dimensions don't match -> require explicit user confirmation
            pick = dim_matches[0] if dim_matches else candidates[0]
            results[asset.id] = ResourceMatchCandidate(
                asset_id=asset.id,
                matched_path=pick,
                confidence="ambiguous",
                confirmed=False,
            )

    return results


class MissingResourcesDialog(QDialog):
    """
    Dialog for locating and relinking missing tileset/image resources
    when opening legacy or incomplete .tmmap projects.
    """

    def __init__(self, asset_manager: AssetManager, parent=None):
        super().__init__(parent)
        self.asset_manager = asset_manager
        self._missing_assets: List[Asset] = []
        self._candidates: Dict[str, ResourceMatchCandidate] = {}
        self.relinked_count: int = 0

        self.setWindowTitle(tr("dialog.missing_resources.title"))
        self.resize(820, 460)
        self._build_ui()
        self._reload_missing()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        self.lbl_info = QLabel(tr("dialog.missing_resources.description"))
        self.lbl_info.setWordWrap(True)
        layout.addWidget(self.lbl_info)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            [
                tr("dialog.missing_resources.col_asset"),
                tr("dialog.missing_resources.col_expected"),
                tr("dialog.missing_resources.col_size"),
                tr("dialog.missing_resources.col_status"),
                tr("dialog.missing_resources.col_resolved"),
            ]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)

        action_row = QHBoxLayout()
        self.btn_locate = QPushButton(tr("dialog.missing_resources.btn_locate"))
        self.btn_locate.clicked.connect(self._on_locate_file)
        action_row.addWidget(self.btn_locate)

        self.btn_scan = QPushButton(tr("dialog.missing_resources.btn_scan_folder"))
        self.btn_scan.clicked.connect(self._on_scan_folder)
        action_row.addWidget(self.btn_scan)

        self.btn_confirm_ambiguous = QPushButton(
            tr("dialog.missing_resources.btn_confirm_match")
        )
        self.btn_confirm_ambiguous.clicked.connect(self._on_confirm_selected)
        action_row.addWidget(self.btn_confirm_ambiguous)

        self.btn_recheck = QPushButton(tr("dialog.missing_resources.btn_recheck"))
        self.btn_recheck.clicked.connect(self._reload_missing)
        action_row.addWidget(self.btn_recheck)
        action_row.addStretch()
        layout.addLayout(action_row)

        footer = QHBoxLayout()
        self.lbl_summary = QLabel("")
        footer.addWidget(self.lbl_summary)
        footer.addStretch()

        self.btn_apply = QPushButton(tr("dialog.missing_resources.btn_apply"))
        self.btn_apply.clicked.connect(self._on_apply)
        footer.addWidget(self.btn_apply)

        self.btn_close = QPushButton(tr("dialog.missing_resources.btn_close"))
        self.btn_close.clicked.connect(self.reject)
        footer.addWidget(self.btn_close)
        layout.addLayout(footer)

    def _reload_missing(self) -> None:
        self._missing_assets = self.asset_manager.get_missing_assets()
        self._populate_table()

    def _populate_table(self) -> None:
        self.table.setRowCount(len(self._missing_assets))
        confirmed_count = 0
        for row, asset in enumerate(self._missing_assets):
            cand = self._candidates.get(asset.id)
            expected_label = asset.original_filename or asset.file_path or asset.name
            size_label = (
                f"{asset.width}×{asset.height}"
                if asset.width > 0 and asset.height > 0
                else "—"
            )
            if cand is None:
                status_text = tr("dialog.missing_resources.status_missing")
                resolved_text = ""
            elif cand.confirmed and cand.confidence == "sha256":
                status_text = tr("dialog.missing_resources.status_matched_hash")
                resolved_text = cand.matched_path
                confirmed_count += 1
            elif cand.confirmed:
                status_text = tr("dialog.missing_resources.status_matched_name_size")
                resolved_text = cand.matched_path
                confirmed_count += 1
            else:
                status_text = tr("dialog.missing_resources.status_ambiguous")
                resolved_text = cand.matched_path

            item_name = QTableWidgetItem(asset.name)
            item_name.setData(Qt.ItemDataRole.UserRole, asset.id)
            self.table.setItem(row, 0, item_name)
            self.table.setItem(row, 1, QTableWidgetItem(expected_label))
            self.table.setItem(row, 2, QTableWidgetItem(size_label))
            self.table.setItem(row, 3, QTableWidgetItem(status_text))
            self.table.setItem(row, 4, QTableWidgetItem(resolved_text))

        self.lbl_summary.setText(
            tr(
                "dialog.missing_resources.summary",
                missing=len(self._missing_assets),
                matched=confirmed_count,
            )
        )
        self.btn_apply.setEnabled(confirmed_count > 0)

    def _selected_asset(self) -> Optional[Asset]:
        row = self.table.currentRow()
        if 0 <= row < len(self._missing_assets):
            return self._missing_assets[row]
        return None

    def _on_locate_file(self) -> None:
        asset = self._selected_asset()
        if asset is None:
            return
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            tr("dialog.missing_resources.locate_title", name=asset.name),
            "",
            "Images (*.png *.jpg *.jpeg *.bmp *.webp *.gif);;All Files (*)",
        )
        if not file_path:
            return
        self._candidates[asset.id] = ResourceMatchCandidate(
            asset_id=asset.id,
            matched_path=os.path.abspath(file_path),
            confidence="manual",
            confirmed=True,
        )
        self._populate_table()

    def _on_scan_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, tr("dialog.missing_resources.scan_title"), ""
        )
        if not folder:
            return
        found = scan_folder_for_missing_assets(self._missing_assets, folder)
        for aid, cand in found.items():
            # Preserve already-confirmed matches unless new match is SHA-256
            existing = self._candidates.get(aid)
            if existing is None or (not existing.confirmed) or cand.confidence == "sha256":
                self._candidates[aid] = cand
        self._populate_table()

    def _on_confirm_selected(self) -> None:
        asset = self._selected_asset()
        if asset is None:
            return
        cand = self._candidates.get(asset.id)
        if cand is None or cand.confirmed:
            return
        cand.confirmed = True
        self._populate_table()

    def _on_apply(self) -> None:
        relinked = 0
        for asset in list(self._missing_assets):
            cand = self._candidates.get(asset.id)
            if cand and cand.confirmed and os.path.isfile(cand.matched_path):
                if self.asset_manager.relink_asset(asset.id, cand.matched_path):
                    relinked += 1
                    self._candidates.pop(asset.id, None)
        self.relinked_count += relinked
        self._reload_missing()
        if not self._missing_assets:
            self.accept()
        elif relinked > 0:
            QMessageBox.information(
                self,
                tr("dialog.missing_resources.title"),
                tr(
                    "dialog.missing_resources.partial_relink",
                    relinked=relinked,
                    remaining=len(self._missing_assets),
                ),
            )
