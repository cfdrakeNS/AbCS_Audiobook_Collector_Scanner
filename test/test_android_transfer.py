from contextlib import contextmanager
from dataclasses import replace

import pytest
from PySide6.QtWidgets import QPushButton

from src.core import android_transfer, player_preferences
from src.core.player_transfer import PlayerProfile
from src.core.portable_devices import DeviceObject, PortableDevice
from src.ui import audio_players_preferences, send_book_dialog
from src.ui.preferences_window import PreferencesWindow


class PhoneStorage:
    def __init__(self):
        self.entries = {"storage": []}
        self.files = {}

    def internal_storage(self):
        return "storage", 1_000_000

    def children(self, parent):
        return self.entries[parent]

    def create_folder(self, parent, name):
        identifier = f"folder-{len(self.entries)}"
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


def test_android_setup_retry_and_send(tmp_path, qtbot, ui_scaler, theme_manager, isolated_qsettings, monkeypatch):
    phone = PortableDevice("Galaxy S23", "test-android-usb")
    mounted = [phone]
    storage = PhoneStorage()

    @contextmanager
    def open_phone(identifier, *, write=False):
        assert identifier == phone.identifier
        yield storage

    monkeypatch.setattr(android_transfer, "open_device", open_phone)
    monkeypatch.setattr(audio_players_preferences, "discover_devices", lambda: tuple(mounted))
    monkeypatch.setattr(send_book_dialog, "discover_devices", lambda: tuple(mounted))
    shortcut_rows = []
    monkeypatch.setattr(send_book_dialog, "exec_f1_shortcuts_dialog", lambda _owner, _title, rows: shortcut_rows.append(dict(rows)))
    owner = PreferencesWindow(ui_scaler, theme_manager)
    qtbot.addWidget(owner)
    editor = audio_players_preferences._DestinationEditor(owner, None)
    qtbot.addWidget(editor)
    editor.show()
    editor.profile.setCurrentIndex(editor.profile.findData(PlayerProfile.ANDROID_USB))
    assert editor.devices.itemText(1) == "Galaxy S23"
    editor.devices.setCurrentIndex(1)
    next(button for button in editor.findChildren(QPushButton) if button.text() == "OK").click()
    settings = player_preferences.PlayerPreferences((editor.destination,), 0)
    player_preferences.save_player_preferences(isolated_qsettings, settings)
    saved = player_preferences.load_player_preferences(isolated_qsettings)
    assert saved == settings
    source = tmp_path / "book"
    source.mkdir()
    (source / "01.mp3").write_bytes(b"opening")
    (source / "02.mp3").write_bytes(b"ending")

    mounted.clear()
    dialog = send_book_dialog.SendBookDialog(
        source, "Test book", owner, preferences=saved, confirm_saved_destination=True,
    )
    qtbot.addWidget(dialog)
    dialog.show()
    assert dialog.refresh_button.text() == "Retry"
    assert "Galaxy S23" in dialog.status.text()
    assert dialog.destinations.isHidden()
    dialog._show_shortcuts()
    assert shortcut_rows[-1]["Alt+R"] == "Retry the saved device"
    assert "Alt+S" not in shortcut_rows[-1]
    mounted.append(phone)
    dialog.refresh_button.click()
    assert "Galaxy S23" in dialog.confirmation_text.text()
    assert "AbCS will create the Audiobooks folder" in dialog.confirmation_text.text()
    assert storage.entries == {"storage": []}
    dialog._show_shortcuts()
    assert shortcut_rows[-1]["Alt+S"] == "Transfer the book"
    assert "Alt+R" not in shortcut_rows[-1]
    dialog.send_button.click()
    qtbot.waitUntil(lambda: dialog.status.text().startswith("Book transferred to Galaxy S23."))
    dialog._show_shortcuts()
    assert "Alt+S" not in shortcut_rows[-1]
    shelf, = storage.children("storage")
    book, = storage.children(shelf.identifier)
    assert (shelf.name, book.name) == ("Audiobooks", "Test book")
    assert [(item.name, storage.files[item.identifier]) for item in storage.children(book.identifier)] == [
        ("001 - 01.mp3", b"opening"), ("002 - 02.mp3", b"ending"),
    ]
    with pytest.raises(FileExistsError):
        android_transfer.prepare_android_transfer(source, "Test book", phone)
