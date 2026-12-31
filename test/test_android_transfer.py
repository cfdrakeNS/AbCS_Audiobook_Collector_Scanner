from contextlib import contextmanager
from dataclasses import replace
from itertools import count

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from src.core import android_transfer, player_preferences
from src.core.player_transfer import OverwriteRecoveryNeeded
from src.core.portable_devices import DeviceObject, PortableDevice
from src.ui import send_book_dialog


class PhoneStorage:
    def __init__(self):
        self.entries = {"storage": []}
        self.files = {}
        self.folder_ids = count()

    def internal_storage(self):
        return "storage", 1_000_000

    def children(self, parent):
        return self.entries[parent]

    def create_folder(self, parent, name):
        identifier = f"folder-{next(self.folder_ids)}"
        self.entries[parent].append(DeviceObject(identifier, name, True, None))
        self.entries[identifier] = []
        return identifier

    def write_track(self, parent, track, check_cancelled, progress):
        check_cancelled()
        contents = track.source.read_bytes()
        identifier = f"track-{len(self.files)}"
        self.files[identifier] = contents
        self.entries[parent].append(DeviceObject(identifier, track.name, False, len(contents)))
        progress(len(contents))

    def rename(self, identifier, name):
        for children in self.entries.values():
            for index, item in enumerate(children):
                if item.identifier == identifier:
                    children[index] = replace(item, name=name)
                    return
        raise OSError("Object not found")

    def delete_tree(self, identifier):
        for children in self.entries.values():
            children[:] = [item for item in children if item.identifier != identifier]
        del self.entries[identifier]


def test_legacy_android_destination_retry_and_send(tmp_path, qtbot, isolated_qsettings, monkeypatch):
    phone = PortableDevice("Galaxy S23", "test-android-usb")
    mounted = [phone]
    storage = PhoneStorage()

    @contextmanager
    def open_phone(identifier, *, write=False):
        assert identifier == phone.identifier
        yield storage

    monkeypatch.setattr(android_transfer, "open_device", open_phone)
    monkeypatch.setattr(send_book_dialog, "discover_devices", lambda: tuple(mounted))
    shortcut_rows = []
    monkeypatch.setattr(send_book_dialog, "exec_f1_shortcuts_dialog", lambda _owner, _title, rows: shortcut_rows.append(dict(rows)))
    settings = player_preferences.PlayerPreferences(
        (player_preferences.remember_android(phone),), 0
    )
    player_preferences.save_player_preferences(isolated_qsettings, settings)
    saved = player_preferences.load_player_preferences(isolated_qsettings)
    assert saved == settings
    source = tmp_path / "book"
    source.mkdir()
    (source / "01.mp3").write_bytes(b"opening")
    (source / "02.mp3").write_bytes(b"ending")

    mounted.clear()
    dialog = send_book_dialog.SendBookDialog(
        source, "Test book", preferences=saved, confirm_saved_destination=True,
    )
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(lambda: dialog.isActiveWindow() and dialog.refresh_button.hasFocus())
    assert dialog.refresh_button.text() == "Retry"
    assert "Galaxy S23" in dialog.status.text()
    assert dialog.destinations.isHidden()
    dialog._show_shortcuts()
    assert shortcut_rows[-1]["Alt+R"] == "Retry the saved device"
    assert "Alt+S" not in shortcut_rows[-1]
    mounted.append(phone)
    dialog.refresh_button.click()
    qtbot.waitUntil(
        lambda: dialog.status.text().startswith("Test book successfully sent to Galaxy S23.")
    )
    assert not hasattr(dialog, "close_button")
    dialog._show_shortcuts()
    assert "Alt+S" not in shortcut_rows[-1]
    shelf, = storage.children("storage")
    book, = storage.children(shelf.identifier)
    assert (shelf.name, book.name) == ("Audiobooks", "Test book")
    assert [(item.name, storage.files[item.identifier]) for item in storage.children(book.identifier)] == [
        ("001 - 01.mp3", b"opening"), ("002 - 02.mp3", b"ending"),
    ]
    (source / "01.mp3").write_bytes(b"new opening")

    def open_replacement_dialog(answer):
        response = []
        replacement = send_book_dialog.SendBookDialog(
            source, "Test book", preferences=saved, confirm_saved_destination=True,
        )
        qtbot.addWidget(replacement)

        prompt_timer = QTimer(replacement)

        def answer_prompt():
            popup = QApplication.activeModalWidget()
            if not isinstance(popup, QMessageBox) or popup.windowTitle() != "Overwrite existing book?":
                return
            prompt_timer.stop()
            assert popup.defaultButton() == popup.button(QMessageBox.StandardButton.No)
            popup.finished.connect(response.append)
            QTimer.singleShot(
                1000,
                lambda: popup.done(int(QMessageBox.StandardButton.Cancel)) if popup.isVisible() else None,
            )
            popup.button(answer).click()

        prompt_timer.timeout.connect(answer_prompt)
        prompt_timer.start(10)
        replacement.show()
        qtbot.waitUntil(lambda: response != [])
        assert response == [int(answer)]
        return replacement

    replacement = open_replacement_dialog(QMessageBox.StandardButton.No)
    assert storage.children(shelf.identifier) == [book]
    assert storage.files[storage.children(book.identifier)[0].identifier] == b"opening"
    replacement = open_replacement_dialog(QMessageBox.StandardButton.Yes)
    qtbot.waitUntil(
        lambda: replacement.status.text().startswith("Test book successfully sent to Galaxy S23.")
    )
    replaced, = storage.children(shelf.identifier)
    assert replaced.name == "Test book"
    assert storage.files[storage.children(replaced.identifier)[0].identifier] == b"new opening"


def test_send_dialog_lists_and_remembers_android_alongside_volumes(
    tmp_path, qtbot, isolated_qsettings, monkeypatch,
):
    from src.utils.settings_helpers import app_settings

    phone = PortableDevice("Galaxy S23", "test-android-usb")
    storage = PhoneStorage()

    @contextmanager
    def open_phone(identifier, *, write=False):
        assert identifier == phone.identifier
        yield storage

    monkeypatch.setattr(android_transfer, "open_device", open_phone)
    monkeypatch.setattr(send_book_dialog, "discover_devices", lambda: (phone,))
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: ())

    source = tmp_path / "book"
    source.mkdir()
    (source / "01.mp3").write_bytes(b"opening")
    (source / "02.mp3").write_bytes(b"ending")
    dialog = send_book_dialog.SendBookDialog(source, "Test book")
    qtbot.addWidget(dialog)

    index = dialog.destinations.findData(phone)
    assert index > 0
    assert "name reported by Windows" in dialog.destinations.itemText(index)
    dialog.destinations.setCurrentIndex(index)
    assert not dialog.browse_button.isEnabled()
    dialog.send_button.click()
    qtbot.waitUntil(lambda: dialog.status.text().startswith(
        "Test book successfully sent to Galaxy S23."
    ))

    shelf, = storage.children("storage")
    book, = storage.children(shelf.identifier)
    assert shelf.name == "Audiobooks"
    assert book.name == "Test book"
    settings = app_settings()
    assert settings.value("send/last_destination_kind") == "android"
    assert settings.value("send/last_android_device_id") == phone.identifier

    from src.core.player_volumes import WindowsVolume, volume_for_folder

    actual_volume = volume_for_folder(tmp_path)
    volume = WindowsVolume(
        actual_volume.root, "Other USB", actual_volume.serial,
        actual_volume.filesystem, False,
    )
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: (volume,))
    remembered = send_book_dialog.SendBookDialog(source, "Test book")
    qtbot.addWidget(remembered)
    assert remembered.destinations.currentData() == phone

    monkeypatch.setattr(send_book_dialog, "discover_devices", lambda: ())
    announcements = []
    monkeypatch.setattr(
        send_book_dialog,
        "announce_status_message",
        lambda _status_bar, message, **kwargs: announcements.append(
            (message, kwargs.get("move_focus", False))
        ),
    )
    missing_phone = send_book_dialog.SendBookDialog(source, "Test book")
    qtbot.addWidget(missing_phone)
    missing_phone.show()
    qtbot.waitUntil(missing_phone.refresh_button.hasFocus)
    assert missing_phone.destinations.currentData() is None
    assert not missing_phone.send_button.isEnabled()
    assert "last used Android device was not found" in missing_phone.status.text()

    monkeypatch.setattr(send_book_dialog, "discover_devices", lambda: (phone,))
    missing_phone.refresh_button.click()

    connected_status = (
        "Android device reported by Windows as Galaxy S23 connected successfully."
    )
    qtbot.waitUntil(lambda: (connected_status, True) in announcements)
    assert missing_phone.destinations.currentData() == phone
    assert missing_phone.status.text() == connected_status


def test_send_migrates_legacy_android_identity_to_destination_picker(
    tmp_path, qtbot, main_window, isolated_qsettings, monkeypatch,
):
    from src.core.player_preferences import PlayerPreferences, remember_android, save_player_preferences
    from src.database.models import Book
    from src.utils.settings_helpers import app_settings

    phone = PortableDevice("OS-reported phone", "legacy-android-id")
    source = tmp_path / "book.mp3"
    source.write_bytes(b"audio")
    save_player_preferences(
        app_settings(),
        PlayerPreferences((remember_android(phone),), 0),
    )
    monkeypatch.setattr(send_book_dialog, "discover_devices", lambda: (phone,))
    monkeypatch.setattr(send_book_dialog, "discover_removable_volumes", lambda: ())
    monkeypatch.setattr(send_book_dialog, "resolve_send_source", lambda *_args: source)

    opened = []
    monkeypatch.setattr(
        send_book_dialog.SendBookDialog, "exec",
        lambda dialog: opened.append((dialog.destinations.currentData(), dialog.send_button.isHidden())),
    )
    send_book_dialog.send_saved_book(main_window, Book(title="Book"), "")

    assert opened == [(phone, False)]
    assert app_settings().value("send/last_destination_kind") == "android"
    assert app_settings().value("send/last_android_device_id") == phone.identifier


@pytest.mark.parametrize("failure", ["disconnect", "publish", "disconnect at publication"])
def test_android_replacement_keeps_previous_copy_on_failure(tmp_path, monkeypatch, failure):
    phone = PortableDevice("Galaxy S23", "test-android-usb")
    storage = PhoneStorage()
    shelf = storage.create_folder("storage", "Audiobooks")
    previous = storage.create_folder(shelf, "Test book")
    storage.entries[previous].append(DeviceObject("old", "001 - track.mp3", False, 3))
    storage.files["old"] = b"old"
    source = tmp_path / "track.mp3"
    source.write_bytes(b"replacement")

    @contextmanager
    def open_phone(_identifier, *, write=False):
        yield storage

    monkeypatch.setattr(android_transfer, "open_device", open_phone)
    plan = android_transfer.prepare_android_transfer(source, "Test book", phone)
    with pytest.raises(FileExistsError, match="Confirm replacing"):
        android_transfer.copy_to_android(plan, cancelled=lambda: False, progress=lambda _count: None)

    rename = storage.rename
    connected = True

    def fail_rename(identifier, name):
        nonlocal connected
        if identifier != previous and name == "Test book":
            if failure == "disconnect at publication":
                connected = False
            raise OSError("Could not publish the replacement")
        rename(identifier, name)

    children = storage.children
    write_track = storage.write_track
    def disconnect(*args):
        nonlocal connected
        write_track(*args)
        connected = False
        raise OSError("Cable disconnected")

    def list_children(parent):
        if not connected:
            raise OSError("Cable disconnected")
        return children(parent)

    if failure == "disconnect":
        monkeypatch.setattr(storage, "write_track", disconnect)
    else:
        monkeypatch.setattr(storage, "rename", fail_rename)
    monkeypatch.setattr(storage, "children", list_children)

    expected_error = OverwriteRecoveryNeeded if failure == "disconnect at publication" else OSError
    with pytest.raises(expected_error, match="Cable disconnected|Could not publish|The replacement stopped"):
        android_transfer.copy_to_android(plan, overwrite=True, cancelled=lambda: False, progress=lambda _count: None)

    connected = True
    books = storage.children(shelf)
    if failure == "disconnect at publication":
        backup, = [book for book in books if book.name.startswith("AbCS previous ")]
        assert backup.identifier == previous
        assert storage.files[storage.children(previous)[0].identifier] == b"old"
        assert any(book.name.startswith("AbCS transfer ") for book in books)
        return
    assert [(book.identifier, book.name) for book in books if book.name == "Test book"] == [(previous, "Test book")]
    assert storage.files[storage.children(previous)[0].identifier] == b"old"
    assert not any(book.name.startswith("AbCS previous ") for book in books)
