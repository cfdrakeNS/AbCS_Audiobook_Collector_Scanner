"""Smoke tests for small accessible dialogs."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication, QTextEdit

from src.database.models import Statistics
from src.ui.about_dialogue import AboutDialog
from src.ui.accessible_dialog import AccessibleDialog
from src.ui.license_dialogue import LicenseDialog
from src.ui.setup_dialogue import SetupDialog
from src.ui.statistics_dialog import StatisticsDialog


def _close_after_focus_timer(qtbot, dialog, wait_ms: int = 150) -> None:
    """Let constructor focus timers fire while the widget is still alive."""
    qtbot.wait(wait_ms)
    dialog.close()


def _assert_prose_fits(dialog, widget) -> None:
    """Each paragraph is one line and fits in the dialog without wrapping."""
    dialog.show()
    QApplication.processEvents()
    assert widget.lineWrapMode() == QTextEdit.LineWrapMode.NoWrap
    assert widget.document().idealWidth() <= widget.viewport().width() + 8


def test_about_dialog_stays_narrow_when_shown(ui_scaler, qtbot):
    dialog = AboutDialog(ui_scaler)
    qtbot.addWidget(dialog)
    width = dialog.width()
    dialog.show()
    QApplication.processEvents()
    assert abs(dialog.width() - width) <= 4
    _assert_prose_fits(dialog, dialog.about_label)
    about_text = " ".join(dialog.about_label.toPlainText().split())
    assert "Send Book to Player copies most audiobook formats to removable media (Ctrl+T)." in about_text
    _close_after_focus_timer(qtbot, dialog)


def test_about_license_and_setup_prose_fit(ui_scaler, qtbot):
    about = AboutDialog(ui_scaler)
    license_dialog = LicenseDialog(ui_scaler)
    setup = SetupDialog(ui_scaler)
    qtbot.addWidget(about)
    qtbot.addWidget(license_dialog)
    qtbot.addWidget(setup)
    _assert_prose_fits(about, about.about_label)
    _assert_prose_fits(license_dialog, license_dialog.license_label)
    _assert_prose_fits(setup, setup.setup_label)
    _close_after_focus_timer(qtbot, about)
    _close_after_focus_timer(qtbot, license_dialog)
    _close_after_focus_timer(qtbot, setup)


def test_about_dialog_accessible_name(ui_scaler, qtbot):
    dialog = AboutDialog(ui_scaler)
    qtbot.addWidget(dialog)
    assert dialog.windowTitle() == "About AbCS"
    assert dialog.accessibleName() == "About AbCS"
    _close_after_focus_timer(qtbot, dialog)


def test_license_dialog_accessible_name(ui_scaler, qtbot):
    dialog = LicenseDialog(ui_scaler)
    qtbot.addWidget(dialog)
    assert dialog.windowTitle() == "AbCS License"
    assert dialog.accessibleName() == "AbCS License"
    _close_after_focus_timer(qtbot, dialog)


def test_setup_dialog_accessible_name(ui_scaler, qtbot):
    dialog = SetupDialog(ui_scaler)
    qtbot.addWidget(dialog)
    assert dialog.windowTitle() == "Welcome to AbCS"
    assert dialog.accessibleName() == "Welcome to AbCS"
    _close_after_focus_timer(qtbot, dialog)


def test_setup_dialog_delete_before_focus_timer(ui_scaler, qtbot):
    """Closing the empty-database welcome immediately must not focus a dead widget."""
    dialog = SetupDialog(ui_scaler)
    dialog.deleteLater()
    qtbot.wait(150)


def test_statistics_dialog_accessible_name(ui_scaler, qtbot):
    stats = Statistics(
        total_books=3,
        total_authors=2,
        total_series=1,
        total_genres=1,
        total_collections=1,
        books_read=1,
        books_unread=2,
        books_want_to_read=1,
        books_in_progress=1,
        books_with_plot=2,
        books_without_plot=1,
        total_time_hours=10,
        total_hours_read=4,
        collection_breakdown=[("Main", 3)],
    )
    dialog = StatisticsDialog(stats, ui_scaler)
    qtbot.addWidget(dialog)
    assert dialog.windowTitle() == "Library Statistics"
    assert dialog.accessibleName() == "Library Statistics Dialog"
    labels = [
        dialog.table.item(row, 0).text() for row in range(dialog.table.rowCount())
    ]
    assert "Books Want to Read" in labels
    assert "Books In Progress" in labels
    assert "Books With Plot" in labels
    assert "Books Without Plot" in labels
    want_row = labels.index("Books Want to Read")
    progress_row = labels.index("Books In Progress")
    plot_row = labels.index("Books With Plot")
    no_plot_row = labels.index("Books Without Plot")
    assert dialog.table.item(want_row, 1).text() == "1"
    assert dialog.table.item(progress_row, 1).text() == "1"
    assert dialog.table.item(plot_row, 1).text() == "2"
    assert dialog.table.item(no_plot_row, 1).text() == "1"
    _close_after_focus_timer(qtbot, dialog)


def test_accessible_dialog_base_constructible(qtbot):
    dialog = AccessibleDialog()
    qtbot.addWidget(dialog)
    dialog.setWindowTitle("Accessible Base")
    dialog.setAccessibleName("Accessible Base")
    assert dialog.accessibleName() == "Accessible Base"
    dialog.close()


def test_accessible_dialog_focus_refire_stays_inside_dialog(qtbot, qapp):
    """Refire must not clearFocus to nothing (JAWS then speaks the owner)."""
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QComboBox, QVBoxLayout

    dialog = AccessibleDialog()
    qtbot.addWidget(dialog)
    layout = QVBoxLayout(dialog)
    combo = QComboBox()
    combo.addItems(["One", "Two"])
    layout.addWidget(combo)

    seen = []

    def on_focus(old, new):
        seen.append(
            (
                type(old).__name__ if old is not None else None,
                type(new).__name__ if new is not None else None,
                (new.objectName() if new is not None else ""),
            )
        )

    qapp.focusChanged.connect(on_focus)
    try:
        dialog.show()
        qtbot.waitExposed(dialog)
        combo.setFocus(Qt.TabFocusReason)
        qapp.processEvents()
        assert dialog.focusWidget() is combo
        seen.clear()
        dialog._refire_focus_for_screen_reader()
        qapp.processEvents()
    finally:
        qapp.focusChanged.disconnect(on_focus)

    assert all(new is not None for _old, new, _name in seen)
    assert any(name == "srFocusHold" for _old, _new, name in seen)
    assert dialog.focusWidget() is combo
    dialog.close()


def test_book_list_import_defers_mapping_combos_with_screen_reader(
    qtbot, temp_db, ui_scaler, theme_manager, isolated_qsettings, monkeypatch
):
    from PySide6.QtWidgets import QComboBox

    from src.accessibility import screen_reader
    from src.ui.book_list_import_window import BookListImportWindow

    monkeypatch.setattr(screen_reader, "is_screen_reader_active", lambda: True)
    window = BookListImportWindow(temp_db, ui_scaler, theme_manager)
    qtbot.addWidget(window)
    try:
        assert window.field_mappings == {}
        assert len(window.findChildren(QComboBox)) == 1
        assert window.findChildren(QComboBox)[0] is window.collection_combo
        window._ensure_mapping_combos()
        assert len(window.field_mappings) == len(BookListImportWindow._MAPPING_FIELDS)
    finally:
        window.close()
