"""Regression tests for July 19 UI polish changes.

Covers:
- Help window Enter no longer triggering zoom out (auto-default buttons)
- Table polish cell borders (with opt-out for list-style tables)
- Primary buttons: bold only, no standing highlight border
- Theme-derived Mid color visible on dark themes
- Import window gating of Add Selected / Export / error filter
- Book List Import gating of Export Errors
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QMessageBox

from src.accessibility.style_helpers import (
    build_accessible_button_style,
    build_accessible_message_box_style,
    build_modern_button_style,
    build_table_polish_style,
)
from src.accessibility.theme_manager import ThemeManager, ThemeName
from helpers.import_window_helpers import (
    apply_suppress_import_confirmations,
    cleanup_window,
)
from src.ui.book_list_import_window import BookListImportWindow
from src.ui.help_window import HelpWindow
from src.ui.import_window import ImportWindow
from src.ui.update_window import UpdateWindow

@pytest.fixture(autouse=True)
def suppress_import_confirmations(monkeypatch):
    """Avoid modal close/cancel prompts during automated test teardown."""
    apply_suppress_import_confirmations(monkeypatch, patch_progress_close=False)

def _close(window):
    """Force-close a window and flush events, mirroring cleanup_window."""
    if hasattr(window, "_clear_dirty"):
        window._clear_dirty()
    if hasattr(window, "_closing_via_handler"):
        window._closing_via_handler = True
    if hasattr(window, "progress_window") and window.progress_window is not None:
        window.progress_window.setVisible(False)
        window.progress_window.close()
        window.progress_window = None
    window.setVisible(False)
    if hasattr(window, "reject"):
        window.reject()
    else:
        window.close()
    # Fully destroy the window so pending singleShot timers and event
    # filters cannot fire against a half-torn-down widget at interpreter
    # exit (observed 0xC0000409 with HelpWindow + ImportWindow otherwise).
    window.deleteLater()
    for _ in range(5):
        QApplication.processEvents()
    QApplication.sendPostedEvents()

def _extract_block(style: str, header: str) -> str:
    """Return the rule body following the first occurrence of header."""
    start = style.index(header)
    open_brace = style.index("{", start)
    close_brace = style.index("}", open_brace)
    return style[open_brace : close_brace + 1]


def test_message_box_style_uses_scaled_pixel_height_not_zoom_pct():
    """Message-box buttons must get pixel height (e.g. 20), not zoom % (e.g. 100)."""
    style = build_accessible_message_box_style(20)
    block = _extract_block(style, "QMessageBox QPushButton")
    assert "min-height: 16px" in block
    assert "max-height: 16px" in block
    assert "min-width: 120px" in style
    assert "min-height: 96px" not in style


def test_message_box_button_minimum_width_tracks_scaled_control_size():
    normal_scale = build_accessible_message_box_style(20)
    intermediate_scale = build_accessible_message_box_style(22)
    large_scale = build_accessible_message_box_style(30)
    accessible_button = build_accessible_button_style(22)
    modern_button = build_modern_button_style(22)
    assert "min-width: 120px" in normal_scale
    assert "min-width: 120px" in intermediate_scale
    assert "min-width: 120px" in large_scale
    assert "min-width: 120px" in accessible_button
    assert "min-width: 120px" in modern_button


@pytest.mark.parametrize("scaled_height", [20, 22, 30])
def test_message_box_button_layout_honors_windows_minimum(qtbot, scaled_height):
    from PySide6.QtCore import qInstallMessageHandler

    message = QMessageBox()
    qtbot.addWidget(message)
    message.setStandardButtons(QMessageBox.Ok)
    message.setStyleSheet(build_accessible_message_box_style(scaled_height))
    warnings = []
    previous_handler = qInstallMessageHandler(
        lambda _mode, _context, warning: warnings.append(str(warning))
    )
    try:
        message.show()
        QApplication.processEvents()
        assert message.button(QMessageBox.Ok).width() >= 120
    finally:
        message.close()
        qInstallMessageHandler(previous_handler)

    assert not any(
        "QWindowsWindow::setGeometry: Unable to set geometry" in warning
        and "QPushButtonClassWindow" in warning
        for warning in warnings
    )


@pytest.mark.parametrize("style_builder", [build_accessible_button_style, build_modern_button_style])
def test_shared_button_styles_honor_windows_minimum(qtbot, style_builder):
    from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget

    parent = QWidget()
    button = QPushButton("OK", parent)
    button.setStyleSheet(style_builder(22))
    layout = QVBoxLayout(parent)
    layout.addWidget(button)
    qtbot.addWidget(parent)
    parent.show()
    QApplication.processEvents()

    assert button.width() >= 120
    parent.close()


# --- Help window: Enter must not activate zoom out ---

def test_help_window_buttons_not_auto_default(ui_scaler, isolated_qsettings):
    window = HelpWindow(ui_scaler)
    try:
        for button in (
            window.zoom_out_button,
            window.zoom_in_button,
            window.close_button,
        ):
            assert button.autoDefault() is False
            assert button.isDefault() is False
    finally:
        _close(window)

# --- Shared table polish: cell borders with opt-out ---

def test_table_polish_default_has_cell_borders():
    style = build_table_polish_style("QTableView")
    item_block = _extract_block(style, "QTableView::item")
    assert "border: 1px solid palette(mid);" in item_block

def test_table_polish_cell_borders_opt_out():
    style = build_table_polish_style("QTableWidget", cell_borders=False)
    item_block = _extract_block(style, "QTableWidget::item")
    assert "border: none;" in item_block
    assert "palette(mid)" not in item_block

# --- Primary buttons: bold only, no standing highlight border ---

def test_primary_button_style_is_bold_without_border():
    style = build_modern_button_style(20)
    primary_block = _extract_block(style, "QPushButton#primaryActionButton")
    assert "font-weight: bold" in primary_block
    assert "border" not in primary_block

# --- Theme Mid role: gridlines visible on dark and light themes ---

@pytest.mark.parametrize(
    "theme_enum",
    [
        ThemeName.DARK,
        ThemeName.HIGH_CONTRAST_DARK,
        ThemeName.OCEANIC_DARK,
        ThemeName.HIGH_CONTRAST_LIGHT,
    ],
)
def test_derived_mid_color_contrasts_with_base(qapp, theme_enum):
    theme = ThemeManager.THEMES[theme_enum]
    palette = theme.apply_to_palette(QPalette())
    mid = ThemeManager._derive_mid_color(palette)
    base = palette.color(QPalette.Base)
    assert abs(mid.lightness() - base.lightness()) >= 40

# --- Import window: gate Add Selected, Export, and error filter ---

def test_import_window_action_buttons_gated(temp_db, ui_scaler, theme_manager, isolated_qsettings):
    window = ImportWindow(temp_db, ui_scaler, theme_manager)
    try:
        # Fresh window: nothing scanned yet
        assert not window.import_selected_button.isEnabled()
        assert not window.export_button.isEnabled()
        assert not window.error_filter_combo.isEnabled()

        # Scan produced only clean rows: buttons enable, filter stays off
        window.scanned_items = [{"status": "OK", "errors": [], "book": {}}]
        window._update_action_buttons_enabled()
        assert window.import_selected_button.isEnabled()
        assert window.export_button.isEnabled()
        assert not window.error_filter_combo.isEnabled()

        # Scan produced an issue: filter enables
        window.scanned_items = [
            {"status": "Warning", "errors": ["W: year missing"], "book": {}}
        ]
        window._update_action_buttons_enabled()
        assert window.error_filter_combo.isEnabled()

        # Filter set to Warning, then issues disappear: reset to All + disable
        warning_index = window.error_filter_combo.findData("warning")
        assert warning_index >= 0
        window.error_filter_combo.setCurrentIndex(warning_index)
        window.scanned_items = []
        window._update_action_buttons_enabled()
        assert not window.error_filter_combo.isEnabled()
        assert window.error_filter_combo.currentData() == "all"
        assert not window.import_selected_button.isEnabled()
        assert not window.export_button.isEnabled()
    finally:
        _close(window)

# --- Book List Import: Export Errors gated on errors existing ---

def test_book_list_import_export_errors_starts_disabled(temp_db, ui_scaler, theme_manager, isolated_qsettings):
    window = BookListImportWindow(temp_db, ui_scaler, theme_manager)
    try:
        assert not window.export_button.isEnabled()
        assert window.import_button.isEnabled()
    finally:
        _close(window)


def test_update_window_highlights_current_cell(qtbot, temp_db, ui_scaler):
    """Arrowing the Update book list highlights the current cell, like the main table."""
    from src.database.models import Book
    from src.database.queries import AuthorQueries, BookQueries, CollectionQueries

    collection_id = CollectionQueries(temp_db).get_all()[0].collection_id
    author_id = AuthorQueries(temp_db).insert("Highlight Author")
    ids = {
        BookQueries(temp_db).insert(
            Book(title=f"Highlight {n}", author_id=author_id, collection_id=collection_id)
        )
        for n in range(2)
    }
    window = UpdateWindow(temp_db, ui_scaler, selected_book_ids=ids)
    qtbot.addWidget(window)
    try:
        window.focus_book_list()
        selected = window.table.selectionModel().selectedIndexes()
        assert [(i.row(), i.column()) for i in selected] == [(0, 0)]
        window.table.setCurrentCell(1, 2)
        selected = window.table.selectionModel().selectedIndexes()
        assert [(i.row(), i.column()) for i in selected] == [(1, 2)]

        # Tab into the list with nothing highlighted: the current cell lights up.
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QFocusEvent

        window.table.clearSelection()
        window.eventFilter(window.table, QFocusEvent(QEvent.FocusIn, Qt.TabFocusReason))
        qtbot.wait(10)
        selected = window.table.selectionModel().selectedIndexes()
        assert [(i.row(), i.column()) for i in selected] == [(1, 2)]
    finally:
        cleanup_window(window)


def test_update_window_series_and_genre_combo_widths_match(qtbot, temp_db, ui_scaler):
    """Series and Genre combos should keep the same minimum width."""
    window = UpdateWindow(temp_db, ui_scaler, selected_book_ids=set())
    qtbot.addWidget(window)

    assert window.series_combo.minimumWidth() == window.genre_combo.minimumWidth()
    assert window.series_combo.minimumWidth() > 0

    # Cleanup
    cleanup_window(window)

