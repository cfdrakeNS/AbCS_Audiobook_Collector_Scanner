"""Accessible About Dialog for AbCS."""

from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtGui import QPixmap
from PySide6.QtCore import Qt, QTimer

from src.accessibility.graphics_paths import resolve_graphics_path
from src.accessibility.dialog_prose import create_dialog_html_text, prepare_dialog_prose
from src.ui.accessible_dialog import AccessibleDialog


def _get_app_version() -> str:
    try:
        from src.build_config import APP_VERSION

        return f"v{APP_VERSION}"
    except ImportError:
        return "v?.?.?"


class AboutDialog(AccessibleDialog):

    def __init__(self, scaler, parent=None):
        from src.accessibility.icon_helper import get_app_icon
        from src.accessibility.style_helpers import build_accessible_button_style

        super().__init__(parent)
        self.setWindowIcon(get_app_icon())

        self.scaler = scaler
        self.setWindowTitle("About AbCS")
        self.setAccessibleName("About AbCS")
        self.setModal(True)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.setMinimumWidth(self.scaler.get_scaled_size(480))
        self.setMinimumHeight(self.scaler.get_scaled_size(520))
        self.resize(
            self.scaler.get_scaled_size(480),
            self.scaler.get_scaled_size(520),
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            self.scaler.get_scaled_size(24),
            self.scaler.get_scaled_size(6),
            self.scaler.get_scaled_size(24),
            self.scaler.get_scaled_size(18),
        )
        layout.setSpacing(self.scaler.get_scaled_size(8))

        content_widget = QWidget(self)
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        pixmap = QPixmap(resolve_graphics_path("abcs_app_splash.png"))
        if not pixmap.isNull():
            graphic_label = QLabel(self)
            graphic_label.setPixmap(pixmap)
            graphic_label.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
            graphic_label.setFocusPolicy(Qt.NoFocus)
            graphic_label.setContentsMargins(0, 0, 0, 0)
            graphic_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            graphic_label.setMinimumWidth(0)
            content_layout.addWidget(graphic_label, alignment=Qt.AlignHCenter)

        version = _get_app_version()
        about_blocks = [
            ("body", f"AbCS - Audiobook Collector Scanner    {version}"),
            (
                "body",
                "A cross-platform audiobook collection manager with full accessibility support.",
            ),
            ("body", "Published by Aurora Accessibility — auroraaccessibility.com"),
            ("heading", "LICENSE"),
            ("body", "Copyright (c) 2025-2026 C.F. Drake & Contributors"),
            ("body", "Free, source-available software. Free Use and Non-Sale License."),
            ("body", "Free use, including internal business use; modification and free sharing permitted. Sale and paid bundling require written permission."),
            ("body", "Third-party components keep their own licenses. See AbCS_Third_Party_Notices.txt in the AbCS install folder."),
            ("heading", "FEATURES"),
            ("item", "Audiobook management with full metadata."),
            ("item", "ID3 Tag Import from most audio format files."),
            ("item", "Import book lists from CSV, Excel, and ODS spreadsheets."),
            ("item", "Search the web and fetch metadata for one or many books."),
            ("item", "Advanced search and filtering."),
            ("item", "Collections, reading history, and library statistics."),
            ("item", "Want to Read and In Progress tracking with playback resume."),
            ("item", "Listen to audiobooks inside AbCS with playback controls."),
            ("item", "Send Book to Player copies most audiobook formats to removable media (Ctrl+T)."),
            ("item", "Check book paths and browse to repair a book's location."),
            ("item", "Export library metadata to CSV or JSON."),
            ("item", "Embedded audiobook cover art in Listen and Book Details."),
            ("item", "Complete keyboard navigation."),
            ("item", "Screen reader support."),
            ("item", "Scalable UI (50%-200%+)."),
            ("item", "High contrast themes."),
            ("heading", "HELP"),
            (
                "body",
                "Built-in guides explain workflows in plain language for every major window.",
            ),
            ("item", "Help menu, Help... — browse topics and jump to sections."),
            ("item", "Help menu, Website... — product page and downloads."),
            (
                "item",
                "Help menu, Check for updates... — compares this version with the latest GitHub release. Preferences can run the same check after startup. The download page is the AbCS website.",
            ),
            ("item", "Shift+F1 — context-sensitive help for the current window."),
            ("item", "F1 — keyboard shortcuts for the current window."),
            ("heading", "ACCESSIBILITY"),
            ("body", "Designed for users with low vision and screen readers."),
            ("body", "All features include keyboard shortcuts."),
        ]

        about_label = create_dialog_html_text(
            self,
            about_blocks,
            "About information",
            "About AbCS.",
        )
        about_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        font = about_label.font()
        font.setPointSize(self.scaler.get_scaled_size(12))
        about_label.setFont(font)
        about_label.setContentsMargins(0, 0, 0, 0)
        content_layout.addWidget(about_label)

        layout.addWidget(content_widget, stretch=1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        ok_btn = QPushButton("OK", self)
        ok_btn.setAccessibleName("OK")
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self.accept)

        base_height = 20
        scale_pct = (
            self.scaler.current_scale if hasattr(self.scaler, "current_scale") else 150
        )
        scaled_height = int(base_height * (scale_pct / 100.0))
        btn_font = ok_btn.font()
        btn_font.setPointSize(self.scaler.get_scaled_size(12))
        ok_btn.setFont(btn_font)
        ok_btn.setMinimumHeight(max(scaled_height - 4, 14))
        ok_btn.setMaximumHeight(max(scaled_height - 4, 14))
        ok_btn.setStyleSheet(build_accessible_button_style(scaled_height))
        btn_row.addWidget(ok_btn)
        layout.addLayout(btn_row)

        self.about_label = about_label
        self.ok_btn = ok_btn
        prepare_dialog_prose(
            self,
            about_label,
            about_blocks,
            height=self.scaler.get_scaled_size(520),
            width_scale=0.75,
        )
        if not pixmap.isNull():
            content_width = (
                self.width()
                - layout.contentsMargins().left()
                - layout.contentsMargins().right()
            )
            if pixmap.width() > content_width > 0:
                graphic_label.setPixmap(
                    pixmap.scaledToWidth(content_width, Qt.SmoothTransformation)
                )

        QTimer.singleShot(100, lambda: about_label.setFocus(Qt.TabFocusReason))
