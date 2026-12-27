import os
import time
from pathlib import Path
from threading import Event

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox, QPushButton

from src.core.player_transfer import TransferCancelled
from src.ui import send_book_dialog

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows transfer support")


@pytest.fixture
def selected_dialog(tmp_path, qtbot, monkeypatch):
    source = tmp_path / "source.mp3"
    source.write_bytes(b"example")
    destination = tmp_path / "destination"
    destination.mkdir()
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: ())
    monkeypatch.setattr(
        send_book_dialog.QFileDialog, "getExistingDirectory", lambda *args: str(destination)
    )
    dialog = send_book_dialog.SendBookDialog(source, "Test audiobook")
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(dialog.destinations.hasFocus)
    assert not dialog.send_button.isEnabled()
    qtbot.keyClick(dialog.destinations, Qt.Key.Key_Tab)
    assert dialog.focusWidget() is dialog.browse_button
    qtbot.keyClick(dialog.browse_button, Qt.Key.Key_Space)
    assert dialog.send_button.isEnabled()
    qtbot.waitUntil(dialog.send_button.hasFocus)
    return dialog, destination


def test_confirm_and_copy_to_browsed_folder(selected_dialog, qtbot, monkeypatch):
    dialog, destination = selected_dialog
    confirmations = []

    def confirm(_dialog, _height, **options):
        confirmations.append(options)
        assert options["default_button"] == QMessageBox.StandardButton.Cancel
        assert "Test audiobook" in options["text"]
        assert str(destination / "Test audiobook") in options["text"]
        assert "1 file(s), 7 bytes" in options["text"]
        assert options["button_texts"][QMessageBox.StandardButton.Yes] == "Send Book"
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(send_book_dialog, "exec_styled_message_box", confirm)
    qtbot.keyClick(dialog.send_button, Qt.Key.Key_Space)
    qtbot.waitUntil(lambda: "Book copied" in dialog.status.text())
    assert len(confirmations) == 1
    assert dialog.progress.value() == 100
    assert dialog.send_button.text() == "Send"
    assert not dialog.send_button.isEnabled()
    qtbot.waitUntil(dialog.close_button.hasFocus)
    assert (destination / "Test audiobook" / "001 - source.mp3").read_bytes() == b"example"


def test_declining_confirmation_creates_no_book(selected_dialog, qtbot, monkeypatch):
    dialog, destination = selected_dialog
    monkeypatch.setattr(
        send_book_dialog, "exec_styled_message_box",
        lambda *args, **kwargs: QMessageBox.StandardButton.Cancel,
    )
    dialog.send_button.click()
    qtbot.waitUntil(lambda: dialog.status.text() == "Transfer canceled before copying.")
    assert list(destination.iterdir()) == []


def test_escape_cancels_background_copy(selected_dialog, qtbot, monkeypatch):
    dialog, destination = selected_dialog
    started = Event()

    def copy(_plan, *, cancelled, progress):
        started.set()
        progress(1)
        deadline = time.monotonic() + 3
        while not cancelled() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert cancelled()
        raise TransferCancelled()

    monkeypatch.setattr(send_book_dialog, "copy_book", copy)
    replies = iter((QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes))
    cancellation_prompts = []

    def answer(*args, **options):
        if options["title"] == "Cancel book transfer?":
            assert options["default_button"] == QMessageBox.StandardButton.No
            assert options["buttons"] == QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            cancellation_prompts.append(options["title"])
            return next(replies)
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(send_book_dialog, "exec_styled_message_box", answer)
    dialog.send_button.click()
    qtbot.waitUntil(started.is_set)
    assert not dialog.close_button.isVisible()
    assert "Press Escape to cancel" in dialog.status.text()
    qtbot.keyClick(dialog, Qt.Key.Key_Escape)
    assert not dialog._task.cancelled.is_set()
    qtbot.keyClick(dialog, Qt.Key.Key_Escape)
    assert len(cancellation_prompts) == 2
    qtbot.waitUntil(lambda: dialog.status.text() == "Transfer canceled.")
    assert dialog.isVisible()
    assert dialog.close_button.isVisible()
    assert dialog.close_button.text() == "Close"
    assert list(destination.iterdir()) == []


def test_error_returns_control_to_dialog(selected_dialog, qtbot, monkeypatch):
    dialog, destination = selected_dialog

    def fail(*args, **kwargs):
        raise OSError("The destination was removed.")

    monkeypatch.setattr(send_book_dialog, "prepare_transfer", fail)
    dialog.send_button.click()
    qtbot.waitUntil(lambda: "The destination was removed." in dialog.status.text())
    assert dialog.send_button.isEnabled()
    assert dialog.close_button.isEnabled()
    assert list(destination.iterdir()) == []


def test_closing_restores_originating_focus(qtbot, monkeypatch, tmp_path):
    origin = QPushButton("Open Send")
    qtbot.addWidget(origin)
    origin.show()
    origin.activateWindow()
    origin.setFocus()
    qtbot.waitUntil(origin.hasFocus)

    def run(dialog):
        dialog.show()
        dialog.reject()

    monkeypatch.setattr(send_book_dialog.SendBookDialog, "exec", run)
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: ())
    send_book_dialog.show_send_book_dialog(Path(tmp_path), "Test book", origin)
    qtbot.waitUntil(origin.hasFocus)


@pytest.mark.parametrize("entry", ["File menu", "Book Details"])
def test_send_from_abcs(entry, main_window, tmp_path, qtbot, monkeypatch):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from src.database.models import Book
    from src.database.queries import AuthorQueries, BookQueries
    from src.ui.book_details import BookDetailsWindow

    window = main_window
    window.table.setCurrentCell(-1, -1)
    window._update_preview_action_enabled()
    assert not window.send_book_action.isEnabled()
    source = tmp_path / "audio.mp3"
    source.write_bytes(b"audio")
    destination = tmp_path / "destination"
    destination.mkdir()
    author = AuthorQueries(window.db).insert("Transfer Author")
    books = BookQueries(window.db)
    book_id = books.insert(Book(title="Transfer Book", author_id=author, path=str(source)))
    window.refresh_books()
    row = next(i for i, book in enumerate(window.books) if book.book_id == book_id)
    window.table.setCurrentCell(row, 1)
    window._update_preview_action_enabled()
    assert window.send_book_action.isEnabled()
    assert window.send_book_action in window.menuBar().actions()[0].menu().actions()
    assert window.preview_action.shortcut().toString() == "Ctrl+L"

    if entry == "File menu":
        start = window.send_book_action.trigger
    else:
        details = BookDetailsWindow(
            window.db, window.scaler, book=books.get_by_id(book_id),
            theme_manager=window.theme_manager,
        )
        qtbot.addWidget(details)
        details.show()
        assert details.send_book_button.isEnabled()
        start = details.send_book_button.click

    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: ())
    monkeypatch.setattr(
        send_book_dialog.QFileDialog, "getExistingDirectory", lambda *args: str(destination)
    )
    outcomes = []

    def exercise_modal():
        modal = QApplication.activeModalWidget()
        if isinstance(modal, QMessageBox):
            if modal.windowTitle() == "Confirm book transfer":
                outcomes.append(modal.defaultButton() is modal.button(QMessageBox.StandardButton.Cancel))
                modal.button(QMessageBox.StandardButton.Yes).click()
            else:
                outcomes.append(modal.text())
                modal.reject()
        elif isinstance(modal, send_book_dialog.SendBookDialog):
            if modal.status.text().startswith("Book copied"):
                outcomes.append(modal.status.text())
                modal.reject()
            elif modal.destinations.currentData() is None:
                modal.browse_button.click()
                modal.send_button.click()

    def dismiss_modal():
        while (modal := QApplication.activeModalWidget()) is not None:
            modal.reject()
            if QApplication.activeModalWidget() is modal:
                break

    timer = QTimer()
    timer.timeout.connect(exercise_modal)
    timer.start(20)
    timeout = QTimer()
    timeout.setSingleShot(True)
    timeout.timeout.connect(dismiss_modal)
    timeout.start(4000)
    try:
        start()
    finally:
        timer.stop()
        timeout.stop()

    assert outcomes[0] is True
    assert "Book copied" in outcomes[-1]
    assert (destination / "Transfer Book" / "001 - audio.mp3").read_bytes() == b"audio"


def test_browse_starts_at_selected_drive_root_and_uses_shared_shortcut(qtbot, monkeypatch, tmp_path):
    from src.core.player_volumes import WindowsVolume

    root = Path("F:/")
    monkeypatch.setattr(
        send_book_dialog, "discover_removable_volumes",
        lambda: (WindowsVolume(root, "Test drive", 42, "exFAT", False),),
    )
    picker_starts = []
    monkeypatch.setattr(
        send_book_dialog.QFileDialog, "getExistingDirectory",
        lambda parent, title, start: picker_starts.append(start) or "",
    )
    dialog = send_book_dialog.SendBookDialog(tmp_path / "source.mp3", "Test audiobook")
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(dialog.destinations.hasFocus)

    qtbot.keyClick(dialog.destinations, Qt.Key.Key_Down)
    assert dialog.destinations.currentIndex() == 0
    qtbot.keyClick(dialog.destinations, Qt.Key.Key_B, Qt.KeyboardModifier.AltModifier)
    assert picker_starts == [""]

    dialog.destinations.setCurrentIndex(1)
    qtbot.keyClick(dialog.destinations, Qt.Key.Key_B, Qt.KeyboardModifier.AltModifier)
    assert picker_starts == ["", str(root)]
    assert dialog.destinations.currentIndex() == 1
    assert dialog.send_button.isEnabled()


def test_transfer_that_finishes_during_cancel_confirmation_reports_success(
    selected_dialog, qtbot, monkeypatch
):
    dialog, destination = selected_dialog
    started = Event()
    finish = Event()

    def copy(plan, **kwargs):
        started.set()
        if not finish.wait(3):
            raise TimeoutError("Cancellation confirmation did not open.")
        plan.book_folder.mkdir()
        return plan.book_folder

    def answer(*args, **options):
        if options["title"] == "Cancel book transfer?":
            finish.set()
            task = dialog._task
            qtbot.waitUntil(task.isFinished)
            return QMessageBox.StandardButton.Yes
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(send_book_dialog, "copy_book", copy)
    monkeypatch.setattr(send_book_dialog, "exec_styled_message_box", answer)
    dialog.send_button.click()
    qtbot.waitUntil(started.is_set)
    qtbot.keyClick(dialog, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: "Book copied" in dialog.status.text())
    assert (destination / "Test audiobook").is_dir()
    assert not dialog.send_button.isEnabled()
