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
        assert options["default_button"] == QMessageBox.StandardButton.Yes
        assert "Test audiobook" in options["text"]
        assert options["text"].startswith("Test audiobook\nDevice: ")
        assert "1 file, 0.00 MB." in options["text"]
        assert options["text"].endswith("Press Escape to cancel.")
        assert options["escape_only_button"] == QMessageBox.StandardButton.Cancel
        assert options["button_texts"][QMessageBox.StandardButton.Yes] == "Transfer"
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(send_book_dialog, "exec_styled_message_box", confirm)
    qtbot.keyClick(dialog.send_button, Qt.Key.Key_Space)
    qtbot.waitUntil(lambda: "Book transferred" in dialog.status.text())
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
@pytest.mark.parametrize("keyboard", [False, True])
def test_send_from_abcs(entry, keyboard, main_window, tmp_path, qtbot, monkeypatch):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from src.core.player_preferences import PlayerPreferences, remember_destination, save_player_preferences
    from src.core.player_transfer import PlayerProfile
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
            theme_manager=window.theme_manager,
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

    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: ())
    monkeypatch.setattr(
        send_book_dialog.QFileDialog, "getExistingDirectory", lambda *args: str(destination)
    )
    openings = []
    original_show = send_book_dialog.SendBookDialog.showEvent

    def record_opening(dialog, event):
        openings.append((
            dialog.windowTitle(),
            dialog.confirmation_text.text(),
            dialog.status_bar.isHidden(),
            dialog._announce_focus_on_show,
        ))
        original_show(dialog, event)

    monkeypatch.setattr(send_book_dialog.SendBookDialog, "showEvent", record_opening)
    outcomes = []

    def exercise_modal():
        modal = QApplication.activeModalWidget()
        if isinstance(modal, QMessageBox):
            outcomes.append(f"Unexpected extra popup: {modal.windowTitle()}")
            modal.reject()
        elif isinstance(modal, send_book_dialog.SendBookDialog):
            if modal.status.text().startswith("Book transferred"):
                outcomes.append(modal.status.text())
                modal.reject()
            elif modal.send_button.isVisible() and modal.send_button.isEnabled():
                assert modal.windowTitle() == "Confirm book transfer"
                assert modal.send_button.text() == "Transfer"
                assert not modal.close_button.isVisible()
                if not modal.send_button.hasFocus():
                    return  # Wait for Qt to activate the new dialog.
                assert not modal.destinations.isVisible()
                summary = modal.confirmation_text.text()
                assert summary.startswith("Transfer Book\nBy Transfer Author\nDevice: ")
                assert summary.count("Transfer Book") == 1
                assert summary.endswith("1 file, 0.00 MB.\nPress Escape to cancel.")
                outcomes.append("single confirmation")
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

    assert len(openings) == 1
    title, summary, status_hidden, repeats_focus = openings[0]
    assert title == "Confirm book transfer"
    assert summary.startswith("Transfer Book\nBy Transfer Author")
    assert status_hidden and not repeats_focus
    assert outcomes[0] == "single confirmation"
    assert "Book transferred" in outcomes[-1]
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
    qtbot.waitUntil(lambda: "Book transferred" in dialog.status.text())
    assert (destination / "Test audiobook").is_dir()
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
    confirmations = []

    def confirm(*args, **options):
        confirmations.append(options["text"])
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(send_book_dialog, "exec_styled_message_box", confirm)
    dialog.send_button.click()
    qtbot.waitUntil(lambda: "Book transferred" in dialog.status.text())
    assert confirmations[0].startswith("Test audiobook\nDevice: Victor Reader Stream 3\n")
    assert (shelf / "Test audiobook" / "001 - source.mp3").read_bytes() == b"example"
    assert dialog.status.text() == (
        "Book transferred to Victor Reader Stream 3. "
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
        assert "saved destination is unavailable" in dialog.status.text()


@pytest.mark.parametrize("profile_name, instruction", [
    ("SD_CARD", "Insert the saved SD card (SDXC)."),
    ("STREAM_3_SD", "Insert the SD card for Victor Reader Stream 3."),
    ("NLS_DA2_USB", "Connect NLS Digital Advanced Player 2."),
    ("USB_STICK", "Connect SDXC."),
])
def test_retry_confirms_only_the_saved_device_after_it_reconnects(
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
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: tuple(mounted))
    saved = SavedDestination(card.label, PlayerProfile[profile_name], card.root, card.serial, card.filesystem, Path())
    dialog = send_book_dialog.SendBookDialog(
        source, "Book", preferences=PlayerPreferences((saved,), 0),
        confirm_saved_destination=True,
    )
    qtbot.addWidget(dialog)
    dialog.show()
    assert dialog.send_button.isHidden()
    assert dialog.destinations.isHidden()
    assert dialog.browse_button.isHidden()
    assert dialog.close_button.isHidden()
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

    assert dialog.refresh_button.isHidden()
    assert dialog.destinations.isHidden()
    assert dialog.send_button.isVisible()
    assert dialog.send_button.text() == "Transfer"
    assert dialog._pending_plan.staging_parent == card.root
    assert list(stick.root.iterdir()) == []


def test_send_without_selected_player_explains_preferences(main_window, monkeypatch):
    from src.database.models import Book

    messages = []
    monkeypatch.setattr(
        send_book_dialog, "exec_styled_message_box",
        lambda *args, **options: messages.append(options["text"]),
    )
    send_book_dialog.send_saved_book(main_window, Book(title="Book"), "")
    assert len(messages) == 1
    assert "You must select a player in Preferences > Audio Players" in messages[0]


@pytest.mark.parametrize("confirm_overwrite", [False, True])
def test_existing_book_requires_overwrite_or_escape(selected_dialog, qtbot, monkeypatch, confirm_overwrite):
    dialog, destination = selected_dialog
    existing = destination / "Test audiobook"
    existing.mkdir()
    old = existing / "old.mp3"
    old.write_bytes(b"old")
    prompts = []

    def respond(*args, **options):
        prompts.append(options)
        return QMessageBox.StandardButton.Yes if confirm_overwrite else QMessageBox.StandardButton.No

    monkeypatch.setattr(send_book_dialog, "exec_styled_message_box", respond)
    dialog.send_button.click()
    qtbot.waitUntil(lambda: dialog._task is None and len(prompts) == 1)
    assert prompts[0]["title"] == "Overwrite existing book?"
    assert prompts[0]["buttons"] == QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
    assert prompts[0]["button_texts"][QMessageBox.StandardButton.Yes] == "Yes"
    assert prompts[0]["default_button"] == QMessageBox.StandardButton.No
    assert "Yes replaces the existing copy. No keeps it." in prompts[0]["text"]
    assert "Press Escape to cancel" in prompts[0]["text"]
    if confirm_overwrite:
        assert (existing / "001 - source.mp3").read_bytes() == b"example"
        assert not old.exists()
    else:
        assert old.read_bytes() == b"old"


@pytest.mark.parametrize("decline", ["Escape", "No", "Enter"])
def test_direct_overwrite_decline_keeps_old_copy(tmp_path, qtbot, monkeypatch, decline):
    from src.core.player_preferences import PlayerPreferences, remember_destination
    from src.core.player_transfer import PlayerProfile

    source = tmp_path / "source.mp3"
    source.write_bytes(b"new")
    destination = tmp_path / "destination"
    existing = destination / "Book"
    existing.mkdir(parents=True)
    old = existing / "old.mp3"
    old.write_bytes(b"old")
    player = remember_destination("Test player", PlayerProfile.FOLDER, destination)
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: ())
    dialog = send_book_dialog.SendBookDialog(
        source, "Book", preferences=PlayerPreferences((player,), 0),
        confirm_saved_destination=True,
    )
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(lambda: dialog.send_button.isVisible() and dialog.send_button.isEnabled())
    assert dialog.windowTitle() == "Overwrite existing book?"
    assert dialog.send_button.text() == "Yes"
    assert not dialog.destinations.isVisible()
    assert dialog.close_button.isVisible()
    assert dialog.close_button.text() == "No"
    assert dialog.close_button.isDefault()
    qtbot.waitUntil(dialog.close_button.hasFocus)
    if decline == "No":
        dialog.close_button.click()
    else:
        key = Qt.Key.Key_Escape if decline == "Escape" else Qt.Key.Key_Return
        qtbot.keyClick(dialog.close_button, key)
    assert not dialog.isVisible()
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
        plan.book_folder.mkdir()
        return plan.book_folder

    def answer(*args, **options):
        if options["title"] != "Cancel book transfer?":
            return QMessageBox.StandardButton.Yes
        permit_checkpoint.set()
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
    qtbot.waitUntil(lambda: "Book transferred" in dialog.status.text())
    assert (destination / "Test audiobook").is_dir()


def test_missing_stream_bookshelf_shows_spaced_warning(tmp_path, qtbot, monkeypatch):
    from src.core.player_preferences import PlayerPreferences, remember_destination
    from src.core.player_transfer import PlayerProfile

    source = tmp_path / "book.mp3"
    source.write_bytes(b"audio")
    card = tmp_path / "card"
    card.mkdir()
    player = remember_destination("Test card", PlayerProfile.STREAM_3_SD, card)
    warnings = []
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: ())
    monkeypatch.setattr(
        send_book_dialog, "exec_styled_message_box",
        lambda *args, **options: warnings.append(options),
    )
    send_book_dialog.show_send_book_dialog(
        source, "Book", preferences=PlayerPreferences((player,), 0),
    )
    assert len(warnings) == 1
    assert warnings[0]["title"] == "Victor Reader Stream 3"
    assert warnings[0]["icon"] == QMessageBox.Icon.Warning
    assert len(warnings[0]["text"].split("\n\n")) == 3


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
    qtbot.waitUntil(lambda: dialog.send_button.isVisible() and dialog.send_button.isEnabled())
    assert "Device: NLS Digital Advanced Player 2" in dialog.confirmation_text.text()
    confirmation_height = dialog.height()
    dialog.send_button.click()
    qtbot.waitUntil(lambda: "Book transferred" in dialog.status.text())
    qtbot.waitUntil(lambda: dialog.height() < confirmation_height)
    assert not dialog.progress.isVisible()
    assert dialog.status.height() >= dialog.status.heightForWidth(dialog.status.width())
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
    qtbot.waitUntil(dialog.send_button.hasFocus)
    assert f"Device: {profile.player_name}" in dialog.confirmation_text.text()
    qtbot.keyClick(dialog.send_button, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: "Book transferred" in dialog.status.text())
    assert completion in dialog.status.text()
    book = destination / "Test book"
    assert list(destination.iterdir()) == [book]
    assert [track.read_bytes() for track in sorted(book.iterdir())] == [b"first", b"second"]


@pytest.mark.parametrize("transfer", [False, True])
def test_stratus_usb_missing_bookshelf_requires_confirmation(tmp_path, qtbot, monkeypatch, transfer):
    from src.core.player_preferences import PlayerPreferences, remember_destination
    from src.core.player_transfer import PlayerProfile

    source = tmp_path / "book.mp3"
    source.write_bytes(b"test track")
    media = tmp_path / "USB drive"
    media.mkdir()
    player = remember_destination("", PlayerProfile.STRATUS_USB, media)
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: ())
    dialog = send_book_dialog.SendBookDialog(
        source, "Test book", preferences=PlayerPreferences((player,), 0),
        confirm_saved_destination=True,
    )
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(dialog.send_button.hasFocus)
    shelf = media / "$VROtherBooks"
    assert not shelf.exists()
    assert "AbCS will create the Other Books folder" in dialog.confirmation_text.text()
    if transfer:
        dialog.send_button.click()
        qtbot.waitUntil(lambda: "Book transferred to Victor Reader Stratus M." in dialog.status.text())
        assert (shelf / "Test book" / "001 - book.mp3").read_bytes() == b"test track"
    else:
        qtbot.keyClick(dialog.send_button, Qt.Key.Key_Escape)
        assert not dialog.isVisible()
        assert not shelf.exists()
