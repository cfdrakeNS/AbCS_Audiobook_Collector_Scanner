import os
import time
from pathlib import Path
from threading import Event

import pytest
from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

from src.core.player_transfer import TransferCancelled
from src.ui import send_book_dialog

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows transfer support")


@pytest.fixture
def selected_dialog(tmp_path, qtbot, monkeypatch, isolated_qsettings):
    from src.core.player_volumes import volume_for_folder
    from src.core.player_volumes import WindowsVolume

    source = tmp_path / "source.mp3"
    source.write_bytes(b"example")
    destination = tmp_path / "destination"
    destination.mkdir()
    actual_volume = volume_for_folder(destination)
    volume = WindowsVolume(
        actual_volume.root, "Test USB or SD", actual_volume.serial,
        actual_volume.filesystem, False,
    )
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: (volume,))
    monkeypatch.setattr(
        send_book_dialog.QFileDialog, "getExistingDirectory", lambda *args: str(destination)
    )
    dialog = send_book_dialog.SendBookDialog(source, "Test audiobook")
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(dialog.destinations.hasFocus)
    assert dialog.status.text() == ""
    assert not dialog.send_button.isEnabled()
    dialog.destinations.setCurrentIndex(1)
    qtbot.keyClick(dialog.destinations, Qt.Key.Key_Tab)
    assert dialog.focusWidget() is dialog.browse_button
    qtbot.keyClick(dialog.browse_button, Qt.Key.Key_Space)
    assert dialog.send_button.isEnabled()
    qtbot.waitUntil(dialog.send_button.hasFocus)
    return dialog, destination


def test_remembered_destination_is_preselected_and_send_gets_initial_focus(
    tmp_path, qtbot, monkeypatch, isolated_qsettings,
):
    from src.core.player_volumes import WindowsVolume, volume_for_folder
    from src.core.send_destination import save_volume_destination
    from src.utils.settings_helpers import app_settings

    destination = tmp_path / "destination"
    destination.mkdir()
    actual_volume = volume_for_folder(destination)
    volume = WindowsVolume(
        actual_volume.root, "Remembered USB", actual_volume.serial,
        actual_volume.filesystem, False,
    )
    save_volume_destination(app_settings(), destination, volume)
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: (volume,))

    dialog = send_book_dialog.SendBookDialog(tmp_path / "source.mp3", "Test audiobook")
    qtbot.addWidget(dialog)
    dialog.show()

    assert dialog.destinations.accessibleName() == "Send to"
    assert dialog.destinations.currentData() == (
        destination, volume.serial, volume.root,
    )
    assert dialog.send_button.isEnabled()
    assert dialog.status.text() == ""
    qtbot.waitUntil(dialog.send_button.hasFocus)


def test_missing_remembered_destination_requests_reconnect(
    tmp_path, qtbot, monkeypatch, isolated_qsettings,
):
    import json

    from src.core.player_volumes import WindowsVolume, volume_for_folder
    from src.core.send_destination import SETTING
    from src.utils.settings_helpers import app_settings

    other_drive = tmp_path / "other-drive"
    other_drive.mkdir()
    actual_volume = volume_for_folder(other_drive)
    volume = WindowsVolume(
        actual_volume.root, "Other USB", actual_volume.serial,
        actual_volume.filesystem, False,
    )
    app_settings().setValue(SETTING, json.dumps({
        "serial": volume.serial + 1,
        "filesystem": volume.filesystem,
        "relative_folder": "",
    }))
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: (volume,))
    announcements = []
    monkeypatch.setattr(
        send_book_dialog,
        "announce_status_message",
        lambda _status_bar, message, **kwargs: announcements.append(
            (message, kwargs.get("move_focus", False))
        ),
    )

    dialog = send_book_dialog.SendBookDialog(tmp_path / "source.mp3", "Test audiobook")
    qtbot.addWidget(dialog)
    dialog.show()

    assert dialog.destinations.currentData() is None
    assert not dialog.send_button.isEnabled()
    assert "last used USB drive or SD card was not found" in dialog.status.text()
    assert dialog.refresh_button.accessibleDescription() == (
        "Connect the last used USB drive or SD card, then choose Refresh."
    )
    qtbot.waitUntil(dialog.refresh_button.hasFocus)
    expected_status = (
        "The last used USB drive or SD card was not found. It may not be connected. "
        "Connect it, then choose Refresh, or select another destination."
    )
    qtbot.waitUntil(lambda: (expected_status, True) in announcements)

    dialog.refresh_button.click()
    qtbot.waitUntil(lambda: announcements.count((expected_status, True)) == 2)


def test_refreshing_remembered_destination_moves_focus_to_send(
    tmp_path, qtbot, monkeypatch, isolated_qsettings,
):
    from src.core.player_volumes import WindowsVolume, volume_for_folder
    from src.core.send_destination import save_volume_destination
    from src.utils.settings_helpers import app_settings

    destination = tmp_path / "destination"
    destination.mkdir()
    actual_volume = volume_for_folder(destination)
    volume = WindowsVolume(
        actual_volume.root, "Remembered USB", actual_volume.serial,
        actual_volume.filesystem, False,
    )
    save_volume_destination(app_settings(), destination, volume)
    mounted = []
    announcements = []
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: tuple(mounted))
    monkeypatch.setattr(
        send_book_dialog,
        "announce_status_message",
        lambda _status_bar, message, **kwargs: announcements.append(
            (message, kwargs.get("move_focus", False))
        ),
    )

    dialog = send_book_dialog.SendBookDialog(tmp_path / "source.mp3", "Test audiobook")
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(dialog.refresh_button.hasFocus)
    assert dialog.destinations.currentData() is None

    mounted.append(volume)
    dialog.refresh_button.click()

    assert dialog.destinations.currentData() == (
        destination, volume.serial, volume.root,
    )
    assert dialog.send_button.isEnabled()
    qtbot.waitUntil(dialog.send_button.hasFocus)
    qtbot.waitUntil(
        lambda: any(
            message.startswith("Remembered USB (") and message.endswith("connected successfully.")
            and move_focus
            for message, move_focus in announcements
        )
    )
    assert dialog.status.text().startswith("Remembered USB (")
    assert dialog.status.text().endswith("connected successfully.")


def test_scaled_send_dialog_layout_emits_no_negative_label_sizes(
    tmp_path, qtbot, monkeypatch, ui_scaler, isolated_qsettings,
):
    from PySide6.QtCore import qInstallMessageHandler
    from PySide6.QtWidgets import QWidget

    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: ())
    owner = QWidget()
    owner.scaler = ui_scaler
    qtbot.addWidget(owner)
    messages = []
    previous_handler = qInstallMessageHandler(
        lambda _mode, _context, message: messages.append(str(message))
    )
    try:
        dialog = send_book_dialog.SendBookDialog(
            tmp_path / "source.mp3", "Test audiobook", parent=owner,
        )
        qtbot.addWidget(dialog)
        dialog.show()
        QApplication.processEvents()
        dialog.close()
    finally:
        qInstallMessageHandler(previous_handler)

    assert not any(
        "Negative sizes" in message
        or "QWindowsWindow::setGeometry: Unable to set geometry" in message
        for message in messages
    )


def test_styled_cancel_popup_has_no_native_button_geometry_warning(
    tmp_path, qtbot, monkeypatch, ui_scaler, isolated_qsettings,
):
    from PySide6.QtCore import QTimer, qInstallMessageHandler

    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: ())
    owner = QPushButton("Owner")
    owner.scaler = ui_scaler
    dialog = send_book_dialog.SendBookDialog(
        tmp_path / "source.mp3", "Test audiobook", parent=owner,
    )
    qtbot.addWidget(owner)
    qtbot.addWidget(dialog)
    warnings = []
    previous_handler = qInstallMessageHandler(
        lambda _mode, _context, message: warnings.append(str(message))
    )

    def close_popup():
        popup = QApplication.activeModalWidget()
        if isinstance(popup, QMessageBox):
            popup.accept()

    try:
        dialog.show()
        QApplication.processEvents()
        QTimer.singleShot(100, close_popup)
        send_book_dialog.exec_styled_message_box(
            dialog,
            22,
            icon=QMessageBox.Question,
            title="Cancel book transfer?",
            text="Cancel this transfer?",
            buttons=QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            default_button=QMessageBox.StandardButton.No,
            button_icon_roles=send_book_dialog.MESSAGE_BOX_CANCEL_SCAN_ICONS,
        )
        dialog.close()
    finally:
        qInstallMessageHandler(previous_handler)

    assert not any(
        "QWindowsWindow::setGeometry: Unable to set geometry" in warning
        and "QPushButtonClassWindow" in warning
        for warning in warnings
    )


def test_send_copies_to_browsed_folder_without_confirmation(selected_dialog, qtbot, monkeypatch):
    dialog, destination = selected_dialog
    status_announcements = []
    original_announce = send_book_dialog.announce_status_message

    def record_announcement(status_bar, message, **kwargs):
        status_announcements.append((message, kwargs.get("move_focus", False)))
        return original_announce(status_bar, message, **kwargs)

    monkeypatch.setattr(send_book_dialog, "announce_status_message", record_announcement)
    monkeypatch.setattr(
        send_book_dialog, "exec_styled_message_box",
        lambda *args, **kwargs: pytest.fail("A new-book transfer must not show a confirmation popup."),
    )
    qtbot.keyClick(dialog.send_button, Qt.Key.Key_Space)
    qtbot.waitUntil(lambda: "successfully sent" in dialog.status.text())
    assert (
        "Checking the book and destination. Press Escape to cancel.",
        False,
    ) in status_announcements
    assert not any(
        message.startswith("Checking the book and destination") and move_focus
        for message, move_focus in status_announcements
    )
    assert dialog.progress.value() == 100
    assert dialog.send_button.text() == "Send"
    assert not dialog.send_button.isEnabled()
    assert not hasattr(dialog, "close_button")
    qtbot.waitUntil(lambda: not dialog.isVisible())
    assert (destination / "Test audiobook.mp3").read_bytes() == b"example"


def test_copy_progress_keeps_focus_on_progress_bar(selected_dialog):
    dialog, _destination = selected_dialog

    dialog.progress.show()
    dialog._set_progress(25)

    assert dialog.progress.value() == 25
    assert dialog.focusWidget() is dialog.progress


def test_escape_cancels_background_copy(selected_dialog, qtbot, monkeypatch):
    dialog, destination = selected_dialog
    started = Event()

    def copy(_plan, *, overwrite, cancelled, progress):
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
    assert not hasattr(dialog, "close_button")
    assert "Press Escape to cancel" in dialog.status.text()
    qtbot.keyClick(dialog, Qt.Key.Key_Escape)
    assert not dialog._task.cancelled.is_set()
    qtbot.keyClick(dialog, Qt.Key.Key_Escape)
    assert len(cancellation_prompts) == 2
    qtbot.waitUntil(lambda: not dialog.isVisible())
    assert list(destination.iterdir()) == []


def test_yes_on_cancel_during_check_closes_without_copy(selected_dialog, qtbot, monkeypatch):
    dialog, destination = selected_dialog
    started = Event()
    finish = Event()
    prepare = send_book_dialog.prepare_transfer

    def prepare_after_cancel(*args, **kwargs):
        started.set()
        if not finish.wait(3):
            raise TimeoutError("Cancellation confirmation did not open.")
        return prepare(*args, **kwargs)

    def answer(*args, **options):
        if options["title"] == "Cancel book transfer?":
            finish.set()
            qtbot.waitUntil(lambda: dialog._task is not None and dialog._task.isFinished())
            return QMessageBox.StandardButton.Yes
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(send_book_dialog, "prepare_transfer", prepare_after_cancel)
    monkeypatch.setattr(
        send_book_dialog, "copy_book",
        lambda *_args, **_kwargs: pytest.fail("A canceled check must not start copying."),
    )
    monkeypatch.setattr(send_book_dialog, "exec_styled_message_box", answer)
    dialog.send_button.click()
    qtbot.waitUntil(started.is_set)
    qtbot.keyClick(dialog, Qt.Key.Key_Escape)

    qtbot.waitUntil(lambda: not dialog.isVisible())
    assert list(destination.iterdir()) == []


def test_error_returns_control_to_dialog(selected_dialog, qtbot, monkeypatch):
    dialog, destination = selected_dialog

    def fail(*args, **kwargs):
        raise OSError("The destination was removed.")

    monkeypatch.setattr(send_book_dialog, "prepare_transfer", fail)
    dialog.send_button.click()
    qtbot.waitUntil(lambda: "The destination was removed." in dialog.status.text())
    assert dialog.send_button.isEnabled()
    assert not hasattr(dialog, "close_button")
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


def test_completion_popup_owns_focus_before_send_returns(qtbot, monkeypatch, tmp_path):
    origin = QPushButton("Open Send")
    qtbot.addWidget(origin)
    origin.show()
    origin.activateWindow()
    origin.setFocus()
    qtbot.waitUntil(origin.hasFocus)

    def complete(dialog):
        dialog._completion_message = "Test book successfully sent to Test USB."

    monkeypatch.setattr(send_book_dialog.SendBookDialog, "exec", complete)
    popup_state = []

    def inspect_and_dismiss_popup():
        popup = QApplication.activeModalWidget()
        focus = QApplication.focusWidget()
        popup_state.append((
            isinstance(popup, QMessageBox),
            focus is not None and popup is not None and (
                focus is popup or popup.isAncestorOf(focus)
            ),
        ))
        if isinstance(popup, QMessageBox):
            popup.done(int(QMessageBox.StandardButton.Ok))

    QTimer.singleShot(100, inspect_and_dismiss_popup)
    send_book_dialog.show_send_book_dialog(Path(tmp_path), "Test book", origin)

    assert popup_state == [(True, True)]


@pytest.mark.parametrize("entry", ["File menu", "Book Details"])
@pytest.mark.parametrize("keyboard", [False, True])
def test_send_from_abcs(entry, keyboard, main_window, tmp_path, qtbot, monkeypatch):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from src.core.player_preferences import PlayerPreferences, remember_destination, save_player_preferences
    from src.core.player_transfer import PlayerProfile
    from src.core.player_volumes import WindowsVolume, volume_for_folder
    from src.database.models import Book
    from src.utils.settings_helpers import app_settings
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
    player = remember_destination("Test player", PlayerProfile.FOLDER, destination)
    save_player_preferences(app_settings(), PlayerPreferences((player,), 0))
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
        assert window.send_book_action.shortcut().toString() == "Ctrl+T"
        target = window
        start = window.send_book_action.trigger
    else:
        details = BookDetailsWindow(
            window.db, window.scaler, book=books.get_by_id(book_id),
            theme_manager=window.theme_manager, parent=window,
        )
        qtbot.addWidget(details)
        details.show()
        assert details.send_book_button.isEnabled()
        assert details.send_book_shortcut.key().toString() == "Ctrl+T"
        assert ("Ctrl+T", "Send Book to Player") in details._shortcut_help_rows()
        target = details
        start = details.send_book_button.click

    if keyboard:
        target.show()
        target.activateWindow()
        qtbot.waitUntil(target.isActiveWindow)
        start = lambda: qtbot.keyClick(target, Qt.Key.Key_T, Qt.KeyboardModifier.ControlModifier)

    actual_volume = volume_for_folder(destination)
    volume = WindowsVolume(
        actual_volume.root, "Test USB", actual_volume.serial,
        actual_volume.filesystem, False,
    )
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: (volume,))
    monkeypatch.setattr(
        send_book_dialog.QFileDialog, "getExistingDirectory", lambda *args: str(destination)
    )
    openings = []
    original_show = send_book_dialog.SendBookDialog.showEvent

    def record_opening(dialog, event):
        openings.append((
            dialog.windowTitle(),
            dialog.status_bar.isHidden(),
            getattr(dialog, "_announce_focus_on_show", True),
        ))
        original_show(dialog, event)

    monkeypatch.setattr(send_book_dialog.SendBookDialog, "showEvent", record_opening)
    outcomes = []
    completion_popups = []
    states = []
    completion_order = []

    original_message_box = send_book_dialog.exec_styled_message_box

    def capture_completion_popup(parent, scaled_height, **options):
        if options.get("title") == "Book Sent":
            completion_popups.append((parent, scaled_height, options))
            completion_order.append("popup")
            return int(QMessageBox.Ok)
        return original_message_box(parent, scaled_height, **options)

    monkeypatch.setattr(send_book_dialog, "exec_styled_message_box", capture_completion_popup)

    def exercise_modal():
        modal = QApplication.activeModalWidget()
        if not isinstance(modal, QMessageBox):
            modal = next(
                (
                    widget for widget in QApplication.topLevelWidgets()
                    if isinstance(widget, QMessageBox) and widget.isVisible()
                ),
                modal,
            )
        if isinstance(modal, QMessageBox):
            outcomes.append(f"Unexpected popup: {modal.windowTitle()}")
            modal.reject()
        elif isinstance(modal, send_book_dialog.SendBookDialog):
            if not states:
                states.append((
                    modal.destinations.count(), modal.destinations.currentIndex(),
                    modal.status.text(), modal.send_button.isEnabled(),
                ))
            if modal.destinations.currentIndex() == 0 and modal.destinations.count() > 1:
                modal.destinations.setCurrentIndex(1)
            elif modal.send_button.isEnabled():
                if modal.browse_button.isEnabled() and modal.destinations.currentData()[0] != destination:
                    modal.browse_button.click()
                if not modal.send_button.hasFocus():
                    modal.send_button.setFocus()
                modal.send_button.click()

    def dismiss_modal():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QMessageBox) and widget.isVisible():
                widget.reject()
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
        completion_order.append("returned")
        qtbot.waitUntil(lambda: bool(completion_popups or outcomes), timeout=5000)
    finally:
        timer.stop()
        timeout.stop()

    assert len(openings) == 1
    title, status_hidden, repeats_focus = openings[0]
    assert title == "Send Book to Player"
    assert not status_hidden and not repeats_focus
    assert not outcomes, states
    assert len(completion_popups) == 1
    assert completion_order == ["popup", "returned"]
    popup_parent, _scaled_height, popup = completion_popups[0]
    assert popup_parent is target
    assert popup["icon"] == QMessageBox.Information
    assert popup["text"].startswith("Transfer Book successfully sent to ")
    assert popup["buttons"] == QMessageBox.Ok
    assert popup["default_button"] == QMessageBox.Ok
    assert popup["escape_button"] == QMessageBox.Ok
    assert not any(
        isinstance(widget, send_book_dialog.SendBookDialog) and widget.isVisible()
        for widget in QApplication.topLevelWidgets()
    )
    assert (destination / "Transfer Book.mp3").read_bytes() == b"audio"


def test_browse_starts_at_selected_drive_root_and_uses_shared_shortcut(
    qtbot, monkeypatch, tmp_path, isolated_qsettings,
):
    from src.core.player_volumes import WindowsVolume, volume_for_folder

    root = volume_for_folder(tmp_path).root
    monkeypatch.setattr(
        send_book_dialog, "discover_removable_volumes",
        lambda: (WindowsVolume(root, "Test drive", volume_for_folder(tmp_path).serial, "NTFS", False),),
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

    dialog.destinations.setCurrentIndex(1)
    qtbot.keyClick(dialog.destinations, Qt.Key.Key_B, Qt.KeyboardModifier.AltModifier)
    assert picker_starts == [str(root)]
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
        plan.book_folder.write_bytes(b"example")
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
    qtbot.waitUntil(lambda: "successfully sent" in dialog.status.text())
    assert (destination / "Test audiobook.mp3").is_file()
    assert not dialog.send_button.isEnabled()


def test_send_dialog_stream_profile_shows_bookshelf_and_copies(tmp_path, qtbot, monkeypatch):
    from src.core.player_preferences import PlayerPreferences, remember_destination
    from src.core.player_transfer import PlayerProfile

    source = tmp_path / "source.mp3"
    source.write_bytes(b"example")
    card = tmp_path / "card"
    shelf = card / "$VROtherBooks"
    shelf.mkdir(parents=True)
    player = remember_destination("Test card", PlayerProfile.STREAM_3_SD, card)
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: ())
    dialog = send_book_dialog.SendBookDialog(
        source, "Test audiobook", preferences=PlayerPreferences((player,), 0),
    )
    qtbot.addWidget(dialog)
    dialog.show()
    assert not hasattr(dialog, "profiles")
    monkeypatch.setattr(
        send_book_dialog, "exec_styled_message_box",
        lambda *args, **kwargs: pytest.fail("A new-book transfer must not show a confirmation popup."),
    )
    dialog.send_button.click()
    qtbot.waitUntil(lambda: "successfully sent" in dialog.status.text())
    assert (shelf / "Test audiobook.mp3").read_bytes() == b"example"
    assert dialog.status.text() == (
        "Test audiobook successfully sent to Victor Reader Stream 3. "
        "Safely eject the SD card, insert it in your player, and open Other Books."
    )


@pytest.mark.parametrize("mounted", ["same volume", "moved", "replacement", "disconnected", "ambiguous"])
def test_saved_default_requires_matching_volume(tmp_path, qtbot, monkeypatch, mounted):
    from src.core import player_preferences
    from src.core.player_preferences import PlayerPreferences, SavedDestination
    from src.core.player_transfer import PlayerProfile
    from src.core.player_volumes import WindowsVolume

    old_root = tmp_path / "old"
    root = old_root if mounted == "same volume" else tmp_path / "new"
    folder = root / "destination"
    folder.mkdir(parents=True)
    current = WindowsVolume(root, "Stream card", 25 if mounted != "replacement" else 90, "exFAT", False)
    saved = SavedDestination("Stream SD", PlayerProfile.STREAM_3_SD, old_root, 25, "exFAT", Path("destination"))
    volumes = () if mounted == "disconnected" else (current,)
    if mounted == "ambiguous":
        volumes += (WindowsVolume(tmp_path / "other", "Other card", 25, "exFAT", False),)

    def volume_for_path(path):
        if mounted != "disconnected" and path.is_relative_to(root):
            return current
        raise OSError("Drive unavailable")

    monkeypatch.setattr(player_preferences, "volume_for_folder", volume_for_path)
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: volumes)
    dialog = send_book_dialog.SendBookDialog(
        tmp_path / "book.mp3", "Book", preferences=PlayerPreferences((saved,), 0),
    )
    qtbot.addWidget(dialog)
    if mounted in ("same volume", "moved"):
        assert dialog.destinations.currentData()[0] == folder
        assert dialog._profile is PlayerProfile.STREAM_3_SD
        assert dialog.send_button.isEnabled()
    else:
        assert dialog.destinations.currentData() is None
        assert not dialog.send_button.isEnabled()
        assert "saved destination for Victor Reader Stream 3 was not found" in dialog.status.text()


@pytest.mark.parametrize("profile_name, instruction", [
    ("SD_CARD", "Insert the saved SD card (SDXC)."),
    ("STREAM_3_SD", "Insert the SD card for Victor Reader Stream 3."),
    ("NLS_DA2_USB", "Connect NLS Digital Advanced Player 2."),
    ("USB_STICK", "Connect SDXC."),
])
def test_retry_sends_only_to_the_saved_device_after_it_reconnects(
    tmp_path, qtbot, monkeypatch, profile_name, instruction,
):
    from src.core import player_preferences
    from src.core.player_preferences import PlayerPreferences, SavedDestination
    from src.core.player_transfer import PlayerProfile
    from src.core.player_volumes import WindowsVolume, volume_for_folder as actual_volume_for_folder

    card_root = tmp_path / "card"
    card_root.mkdir()
    card = WindowsVolume(card_root, "SDXC", actual_volume_for_folder(card_root).serial, "exFAT", False)
    stick = WindowsVolume(tmp_path / "stick", "USB stick", 25, "exFAT", False)
    mounted = [stick]

    def volume_for_folder(path):
        for volume in mounted:
            if path == volume.root:
                return volume
        raise OSError("Drive unavailable")

    (card.root / "$VROtherBooks").mkdir()
    stick.root.mkdir()
    source = tmp_path / "book.mp3"
    source.write_bytes(b"track")
    monkeypatch.setattr(player_preferences, "volume_for_folder", volume_for_folder)
    monkeypatch.setattr(send_book_dialog, "volume_for_folder", volume_for_folder)
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: tuple(mounted))
    saved = SavedDestination(card.label, PlayerProfile[profile_name], card.root, card.serial, card.filesystem, Path())
    dialog = send_book_dialog.SendBookDialog(
        source, "Book", preferences=PlayerPreferences((saved,), 0),
        confirm_saved_destination=True,
    )
    qtbot.addWidget(dialog)
    prepared = []
    monkeypatch.setattr(
        send_book_dialog.SendBookDialog, "_start_copy",
        lambda _self, plan: prepared.append(plan),
    )
    dialog.show()
    assert dialog.send_button.isHidden()
    assert dialog.destinations.isHidden()
    assert dialog.browse_button.isHidden()
    assert not hasattr(dialog, "close_button")
    assert dialog.refresh_button.accessibleName() == "Retry"
    assert instruction in dialog.status.text()
    assert dialog.refresh_button.accessibleDescription() == instruction
    assert "Press Escape to cancel" in dialog.status.text()
    assert "Choose a drive" not in dialog.status.text()

    dialog.refresh_button.click()
    assert dialog.refresh_button.isVisible()
    assert dialog.send_button.isHidden()

    mounted.insert(0, card)
    dialog.refresh_button.click()

    assert prepared
    assert dialog.destinations.isHidden()
    assert dialog.send_button.isHidden()
    assert prepared[0].staging_parent == card.root
    assert list(stick.root.iterdir()) == []


def test_send_without_player_preference_opens_destination_picker(main_window, monkeypatch, tmp_path):
    from src.database.models import Book

    opened = []
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: ())
    monkeypatch.setattr(
        send_book_dialog, "resolve_send_source", lambda *_args: tmp_path / "source.mp3"
    )

    def run(dialog):
        opened.append((dialog._profile.name, dialog.status.text()))

    monkeypatch.setattr(send_book_dialog.SendBookDialog, "exec", run)
    send_book_dialog.send_saved_book(main_window, Book(title="Book"), "")
    assert len(opened) == 1
    assert opened[0][0] == "FOLDER"
    assert "No writable destination was found" in opened[0][1]


def test_volume_discovery_error_is_reported(qtbot, monkeypatch, tmp_path, isolated_qsettings):
    source = tmp_path / "source.mp3"
    source.write_bytes(b"audio")

    def fail_discovery():
        raise OSError("Drive information unavailable.")

    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", fail_discovery)
    dialog = send_book_dialog.SendBookDialog(source, "Test audiobook")
    qtbot.addWidget(dialog)

    assert "Could not check connected USB drives and SD cards." in dialog.status.text()
    assert "Drive information unavailable." in dialog.status.text()
    assert not dialog.send_button.isEnabled()


def test_send_dialog_opens_its_own_help_topic(qtbot, monkeypatch, tmp_path, isolated_qsettings):
    from src.ui.help_router import get_help_doc_filename

    source = tmp_path / "source.mp3"
    source.write_bytes(b"audio")
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: ())
    dialog = send_book_dialog.SendBookDialog(source, "Test audiobook")
    qtbot.addWidget(dialog)

    assert get_help_doc_filename(dialog) == "30_send_book_to_player.md"


@pytest.mark.parametrize("confirm_overwrite", [False, True])
def test_existing_book_requires_overwrite_or_escape(selected_dialog, qtbot, monkeypatch, confirm_overwrite):
    dialog, destination = selected_dialog
    existing = destination / "Test audiobook.mp3"
    old = existing
    old.write_bytes(b"old")
    prompts = []

    def respond(*args, **options):
        prompts.append(options)
        return QMessageBox.StandardButton.Yes if confirm_overwrite else QMessageBox.StandardButton.No

    monkeypatch.setattr(send_book_dialog, "exec_styled_message_box", respond)
    dialog.send_button.click()
    if confirm_overwrite:
        qtbot.waitUntil(lambda: "successfully sent" in dialog.status.text())
    else:
        qtbot.waitUntil(lambda: dialog.status.text() == "Existing book kept. Transfer canceled.")
    assert len(prompts) == 1
    assert prompts[0]["title"] == "Overwrite existing book?"
    assert prompts[0]["buttons"] == QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
    assert prompts[0]["button_accessibility"][QMessageBox.StandardButton.Yes][0] == "Yes"
    assert prompts[0]["default_button"] == QMessageBox.StandardButton.No
    assert prompts[0]["button_icon_roles"] == send_book_dialog.MESSAGE_BOX_DELETE_CONFIRM_ICONS
    assert "Yes replaces the existing copy. No keeps it." in prompts[0]["text"]
    assert "Press Escape to keep the existing copy." in prompts[0]["text"]
    if confirm_overwrite:
        assert existing.read_bytes() == b"example"
    else:
        assert old.read_bytes() == b"old"


@pytest.mark.parametrize("decline", ["Escape", "No"])
def test_overwrite_decline_keeps_old_copy(selected_dialog, qtbot, decline):
    dialog, destination = selected_dialog
    existing = destination / "Test audiobook.mp3"
    old = existing
    old.write_bytes(b"old")

    closed_with = []
    prompt_timer = QTimer(dialog)

    def decline_prompt():
        popup = QApplication.activeModalWidget()
        if not isinstance(popup, QMessageBox) or popup.windowTitle() != "Overwrite existing book?":
            return
        prompt_timer.stop()
        assert popup.defaultButton() == popup.button(QMessageBox.StandardButton.No)
        popup.finished.connect(closed_with.append)
        QTimer.singleShot(
            1000,
            lambda: popup.done(int(QMessageBox.StandardButton.Cancel)) if popup.isVisible() else None,
        )
        if decline == "No":
            popup.button(QMessageBox.StandardButton.No).click()
        else:
            assert popup.escapeButton() == popup.button(QMessageBox.StandardButton.No)
            QTest.keyClick(popup, Qt.Key.Key_Escape)

    prompt_timer.timeout.connect(decline_prompt)
    prompt_timer.start(10)
    dialog.send_button.click()
    qtbot.waitUntil(lambda: closed_with != [])
    assert closed_with == [int(QMessageBox.StandardButton.No)]
    qtbot.waitUntil(lambda: dialog.status.text() == "Existing book kept. Transfer canceled.")
    assert dialog.isVisible()
    assert not hasattr(dialog, "close_button")
    assert old.read_bytes() == b"old"


def test_escape_pauses_copy_until_cancellation_prompt_is_answered(
    selected_dialog, qtbot, monkeypatch,
):
    dialog, destination = selected_dialog
    started = Event()
    permit_checkpoint = Event()
    at_checkpoint = Event()
    continued = Event()

    def copy(plan, *, overwrite, cancelled, progress):
        started.set()
        if not permit_checkpoint.wait(3):
            raise TimeoutError("Cancellation prompt did not open.")
        at_checkpoint.set()
        assert not cancelled()
        continued.set()
        plan.book_folder.write_bytes(b"example")
        return plan.book_folder

    def answer(*args, **options):
        if options["title"] != "Cancel book transfer?":
            return QMessageBox.StandardButton.Yes
        permit_checkpoint.set()
        assert options["button_icon_roles"] == send_book_dialog.MESSAGE_BOX_CANCEL_SCAN_ICONS
        qtbot.waitUntil(at_checkpoint.is_set)
        qtbot.wait(50)
        assert not continued.is_set()
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(send_book_dialog, "copy_book", copy)
    monkeypatch.setattr(send_book_dialog, "exec_styled_message_box", answer)
    dialog.send_button.click()
    qtbot.waitUntil(started.is_set)
    qtbot.keyClick(dialog, Qt.Key.Key_Escape)
    qtbot.waitUntil(continued.is_set)
    qtbot.waitUntil(lambda: "successfully sent" in dialog.status.text())
    assert (destination / "Test audiobook.mp3").is_file()


def test_missing_stream_bookshelf_is_created_for_send(tmp_path, qtbot, monkeypatch):
    from src.core.player_preferences import PlayerPreferences, remember_destination
    from src.core.player_transfer import PlayerProfile

    source = tmp_path / "book.mp3"
    source.write_bytes(b"audio")
    card = tmp_path / "card"
    card.mkdir()
    player = remember_destination("Test card", PlayerProfile.STREAM_3_SD, card)
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: ())
    monkeypatch.setattr(
        send_book_dialog, "exec_styled_message_box",
        lambda *args, **kwargs: pytest.fail("A transfer preparation error should stay in the Send dialog."),
    )
    dialog = send_book_dialog.SendBookDialog(
        source, "Book", preferences=PlayerPreferences((player,), 0),
        confirm_saved_destination=True,
    )
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(lambda: "successfully sent" in dialog.status.text())
    assert (card / "$VROtherBooks" / "Book.mp3").read_bytes() == b"audio"
    assert not dialog.refresh_button.isVisible()
    assert not hasattr(dialog, "close_button")


def test_da2_usb_profile_sends_one_book_folder_and_names_bookshelf(tmp_path, qtbot, monkeypatch):
    from src.core.player_preferences import PlayerPreferences, remember_destination
    from src.core.player_transfer import PlayerProfile

    source = tmp_path / "source"
    source.mkdir()
    (source / "02.mp3").write_bytes(b"second")
    (source / "01.mp3").write_bytes(b"first")
    usb = tmp_path / "USB drive"
    usb.mkdir()
    player = remember_destination("Test DA2", PlayerProfile.NLS_DA2_USB, usb)
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: ())
    dialog = send_book_dialog.SendBookDialog(
        source, "Test book", author="Test author",
        preferences=PlayerPreferences((player,), 0), confirm_saved_destination=True,
    )
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(lambda: "successfully sent" in dialog.status.text())
    assert not dialog.progress.isVisible()
    assert dialog.status.height() >= dialog.status.heightForWidth(dialog.status.width())
    assert not hasattr(dialog, "close_button")
    assert dialog.status.text().endswith("Safely eject the USB drive, connect it to the DA2, and open Bookshelf.")
    book = usb / "Test book"
    assert list(usb.iterdir()) == [book]
    assert [(track.name, track.read_bytes()) for track in sorted(book.iterdir())] == [
        ("001 - 01.mp3", b"first"),
        ("002 - 02.mp3", b"second"),
    ]


@pytest.mark.parametrize(
    ("profile_name", "bookshelf", "completion"),
    [
        ("STRATUS_SD", "$VROtherBooks", "open Other Books"),
        ("STRATUS_USB", "$VROtherBooks", "open Other Books"),
        ("STRATUS_M", "$VROtherBooks", "open Other Books"),
        ("SENSEPLAYER_MICROSD", "", "open the book folder in File Manager"),
        ("JOY_SD", "", "connect it to your Joy Player"),
        ("JOY_USB", "", "connect it to your Joy Player"),
    ],
)
def test_additional_removable_player_profiles(
    tmp_path, qtbot, monkeypatch, profile_name, bookshelf, completion,
):
    from src.core.player_preferences import PlayerPreferences, remember_destination
    from src.core.player_transfer import PlayerProfile

    profile = PlayerProfile[profile_name]
    source = tmp_path / "source"
    source.mkdir()
    (source / "02.mp3").write_bytes(b"second")
    (source / "01.mp3").write_bytes(b"first")
    media = tmp_path / "test media"
    destination = media / bookshelf
    destination.mkdir(parents=True)
    player = remember_destination("Test player", profile, media)
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: ())
    dialog = send_book_dialog.SendBookDialog(
        source, "Test book", preferences=PlayerPreferences((player,), 0),
        confirm_saved_destination=True,
    )
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(lambda: "successfully sent" in dialog.status.text())
    assert not hasattr(dialog, "close_button")
    assert completion in dialog.status.text()
    book = destination / "Test book"
    assert list(destination.iterdir()) == [book]
    assert [track.read_bytes() for track in sorted(book.iterdir())] == [b"first", b"second"]


def test_stratus_usb_missing_bookshelf_is_created_for_direct_send(tmp_path, qtbot, monkeypatch):
    from src.core.player_preferences import PlayerPreferences, remember_destination
    from src.core.player_transfer import PlayerProfile

    source = tmp_path / "book.mp3"
    source.write_bytes(b"test track")
    media = tmp_path / "USB drive"
    media.mkdir()
    player = remember_destination("", PlayerProfile.STRATUS_USB, media)
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: ())
    monkeypatch.setattr(
        send_book_dialog, "exec_styled_message_box",
        lambda *args, **kwargs: pytest.fail("A new-book transfer must not show a confirmation popup."),
    )
    dialog = send_book_dialog.SendBookDialog(
        source, "Test book", preferences=PlayerPreferences((player,), 0),
        confirm_saved_destination=True,
    )
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(
        lambda: "Test book successfully sent to Victor Reader Stratus M." in dialog.status.text()
    )
    shelf = media / "$VROtherBooks" / "Test book"
    assert (shelf / "001 - book.mp3").read_bytes() == b"test track"
    assert not hasattr(dialog, "close_button")
