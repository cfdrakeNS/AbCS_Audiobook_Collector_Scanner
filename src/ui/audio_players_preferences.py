"""Audio Players settings page and its destination editor."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from src.accessibility.icon_helper import get_app_icon
from src.accessibility.key_filters import blocks_plain_combo_arrow, is_unmapped_alt_letter
from src.accessibility.shortcut_helpers import exec_f1_shortcuts_dialog
from src.accessibility.style_helpers import (
    build_accessible_button_style,
    build_accessible_combo_box_style, exec_styled_message_box,
)
from src.core.player_preferences import PlayerPreferences, SavedDestination, remember_destination
from src.core.player_transfer import PlayerProfile
from src.core.player_volumes import WindowsVolume, discover_removable_volumes
from src.ui.accessible_dialog import AccessibleDialog
from src.ui.help_router import install_shift_f1_help


class AudioPlayersPreferences(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.preferences = PlayerPreferences()
        self.destinations = QComboBox()
        self.destinations.setAccessibleName("Player for Send")
        self.destinations.setAccessibleDescription("Choose which saved player Send Book to Player will use.")
        self.destinations.installEventFilter(self)
        self.details = QLabel(textFormat=Qt.TextFormat.PlainText)
        self.details.setWordWrap(True)

        layout = QVBoxLayout(self)
        label = QLabel("Player for Send")
        label.setBuddy(self.destinations)
        layout.addWidget(label)
        layout.addWidget(self.destinations)
        layout.addWidget(self.details)

        actions = QHBoxLayout()
        self.add_button = self._action("Add…", "Save a new player destination.", self._add, actions)
        self.edit_button = self._action("Edit…", "Edit the selected destination.", self._edit, actions)
        self.forget_button = self._action(
            "Forget", "Remove the selected destination from Preferences.", self._forget, actions,
        )
        actions.addStretch()
        layout.addLayout(actions)

        layout.addStretch()
        self.destinations.currentIndexChanged.connect(self._selection_changed)
        self.set_preferences(PlayerPreferences())

    def apply_styles(self) -> None:
        height = self.owner.scaler.get_scaled_size(20)
        self.destinations.setStyleSheet(build_accessible_combo_box_style(height))
        style = build_accessible_button_style(height)
        for button in (self.add_button, self.edit_button, self.forget_button):
            button.setStyleSheet(style)

    def _action(self, title, description, callback, layout):
        button = QPushButton(title)
        button.setAccessibleName(title.rstrip("…"))
        button.setAccessibleDescription(description)
        button.setAutoDefault(False)
        button.clicked.connect(callback)
        layout.addWidget(button)
        return button

    def eventFilter(self, source, event):
        if source is self.destinations and blocks_plain_combo_arrow(event):
            return True
        return super().eventFilter(source, event)

    def set_preferences(self, preferences: PlayerPreferences) -> None:
        self.preferences = preferences
        self.destinations.blockSignals(True)
        self.destinations.clear()
        self.destinations.addItem("No player selected", None)
        for index, destination in enumerate(preferences.destinations):
            self.destinations.addItem(destination.name, index)
        active = preferences.default_index
        self.destinations.setCurrentIndex(0 if active is None else active + 1)
        self.destinations.blockSignals(False)
        self._selection_changed()

    def _selection_changed(self) -> None:
        index = self.destinations.currentData()
        self.preferences = replace(self.preferences, default_index=index)
        selected = index is not None
        self.edit_button.setEnabled(selected)
        self.forget_button.setEnabled(selected)
        if selected:
            item = self.preferences.destinations[index]
            self.details.setText(f"{item.profile.value}. Last folder: {item.last_folder}")
            self.destinations.setAccessibleDescription(self.details.text())
        else:
            self.details.clear()
            self.destinations.setAccessibleDescription("Select a saved player or add a destination.")

    def _add(self) -> None:
        self._edit_destination(None)

    def _edit(self) -> None:
        self._edit_destination(self.destinations.currentData())

    def _edit_destination(self, index: int | None) -> None:
        items = list(self.preferences.destinations)
        original = items[index] if index is not None else None
        existing = {item.name.casefold() for number, item in enumerate(items) if number != index}
        previous = self.focusWidget()
        editor = _DestinationEditor(self.owner, original, existing)
        try:
            if editor.exec() != QDialog.DialogCode.Accepted:
                if previous is not None:
                    previous.setFocus()
                return
            if index is None:
                index = len(items)
                items.append(editor.destination)
            else:
                items[index] = editor.destination
            self.set_preferences(PlayerPreferences(tuple(items), index))
            self.destinations.setFocus()
            self.owner.set_status("Destination updated. Save preferences to keep the change.", announce=True)
        finally:
            editor.deleteLater()

    def _forget(self) -> None:
        index = self.destinations.currentData()
        items = list(self.preferences.destinations)
        removed = items.pop(index)
        self.set_preferences(PlayerPreferences(tuple(items)))
        self.destinations.setFocus()
        self.owner.set_status(f"Forgot {removed.name}. Save preferences to keep the change.", announce=True)


class _DestinationEditor(AccessibleDialog):
    help_doc_override = "10_preferences.md"

    def __init__(self, owner, destination: SavedDestination | None, existing_names: set[str]):
        super().__init__(owner)
        self.scaler = owner.scaler
        self.destination = destination
        self.existing_names = existing_names
        self.setWindowTitle("Edit destination" if destination else "Add destination")
        self.setAccessibleName(self.windowTitle())
        self.setAccessibleDescription("Choose the player, then select a drive or browse to a device. Press Escape to cancel.")
        self.setWindowIcon(get_app_icon())
        self.setModal(True)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        height = self.scaler.get_scaled_size(20)
        self.profile = QComboBox()
        self.profile.setAccessibleName("Player or folder")
        self.profile.setAccessibleDescription("Folder layout for this destination.")
        self.profile.setStyleSheet(build_accessible_combo_box_style(height))
        for profile in PlayerProfile:
            self.profile.addItem(profile.value, profile)
        if destination:
            self.profile.setCurrentIndex(self.profile.findData(destination.profile))
        profile_label = QLabel("Player or folder")
        profile_label.setBuddy(self.profile)
        form.addRow(profile_label, self.profile)

        self.devices = QComboBox()
        self.devices.setAccessibleName("Device")
        self.devices.setAccessibleDescription("Select a removable drive by its name and drive letter.")
        self.devices.setStyleSheet(build_accessible_combo_box_style(height))
        self.devices.addItem("Select a device")
        try:
            volumes = discover_removable_volumes()
        except OSError:
            volumes = ()
        initial_index = 0
        for volume in volumes:
            self.devices.addItem(volume.display_name, volume)
            if destination and volume.root == destination.volume_root and volume.serial == destination.volume_serial:
                initial_index = self.devices.count() - 1
        self.devices.setCurrentIndex(initial_index)
        device_label = QLabel("Device")
        device_label.setBuddy(self.devices)
        form.addRow(device_label, self.devices)

        self.browse = QPushButton("Browse to device…")
        self.browse.setAccessibleName("Browse to device")
        self.browse.setAccessibleDescription("Locate a device by drive letter or choose a folder on it.")
        self.browse.clicked.connect(self._browse)
        form.addRow("", self.browse)

        self.folder = QLabel(str(destination.last_folder) if destination else "Select a drive or browse to a device.")
        self.folder.setTextFormat(Qt.TextFormat.PlainText)
        self.folder.setWordWrap(True)
        form.addRow(QLabel("Selected location"), self.folder)

        self.name = QLineEdit(destination.name if destination else "")
        self.name.setAccessibleName("Name, optional")
        self.name.setAccessibleDescription("Leave blank to use the device name or drive letter.")
        for control in (self.devices, self.profile, self.name):
            control.installEventFilter(self)
        name_label = QLabel("Name (optional)")
        name_label.setBuddy(self.name)
        form.addRow(name_label, self.name)
        layout.addLayout(form)

        layout.addWidget(QLabel("Press Escape to cancel."))
        actions = QHBoxLayout()
        actions.addStretch()
        apply = QPushButton("OK")
        apply.setAccessibleName("OK")
        apply.setAccessibleDescription("Keep this destination in Preferences.")
        apply.clicked.connect(self._accept_destination)
        for button in (self.browse, apply):
            button.setAutoDefault(False)
            button.setDefault(False)
            button.setStyleSheet(build_accessible_button_style(height))
        actions.addWidget(apply)
        layout.addLayout(actions)
        self.devices.currentIndexChanged.connect(self._select_device)
        self._help = install_shift_f1_help(self)
        self._shortcuts = QShortcut(QKeySequence("F1"), self)
        self._shortcuts.activated.connect(self._show_shortcuts)
        self.setTabOrder(self.profile, self.devices)
        self.setTabOrder(self.devices, self.browse)
        self.setTabOrder(self.browse, self.name)
        self.setTabOrder(self.name, apply)

    def _show_shortcuts(self) -> None:
        exec_f1_shortcuts_dialog(
            self, f"Keyboard Shortcuts - {self.windowTitle()}",
            [
                ("Alt+Down", "Open the focused device or player list"),
                ("Escape", "Discard changes to this destination"),
                ("Shift+F1", "Show Preferences help"),
            ],
        )

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            focused = self.focusWidget()
            if isinstance(focused, QPushButton) and focused.isEnabled():
                focused.click()
            event.accept()
            return
        super().keyPressEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self.profile.setFocus)

    def eventFilter(self, source, event):
        if source is self.name and is_unmapped_alt_letter(event, ()):
            return True
        if source in (self.devices, self.profile) and blocks_plain_combo_arrow(event):
            return True
        return super().eventFilter(source, event)

    def _warn(self, text: str) -> None:
        exec_styled_message_box(
            self, self.scaler.get_scaled_size(20), icon=QMessageBox.Icon.Warning,
            title=self.windowTitle(), text=text, scaler=self.scaler, window_icon=self.windowIcon(),
        )

    def _select_device(self) -> None:
        volume = self.devices.currentData()
        if volume is None:
            return
        self.destination = None
        self.folder.setText("Select a drive or browse to a device.")
        self._set_folder(volume.root, expected=volume)

    def _browse(self) -> None:
        start = str(self.destination.volume_root) if self.destination else ""
        folder = QFileDialog.getExistingDirectory(self, "Locate the device or a folder on it", start)
        if folder:
            self._set_folder(Path(folder))

    def _set_folder(self, folder: Path, *, expected: WindowsVolume | None = None) -> None:
        try:
            destination = remember_destination("", self.profile.currentData(), folder)
            if expected and (
                destination.volume_root != expected.root or destination.volume_serial != expected.serial
            ):
                raise OSError("The selected device changed. Browse to select it again.")
        except (OSError, ValueError) as error:
            self._warn(f"Could not select this destination. {error}")
            self.browse.setFocus()
            return
        self.destination = destination
        index = next(
            (i for i in range(1, self.devices.count())
             if (volume := self.devices.itemData(i)).root == destination.volume_root
             and volume.serial == destination.volume_serial),
            0,
        )
        self.devices.blockSignals(True)
        self.devices.setCurrentIndex(index)
        self.devices.blockSignals(False)
        self.folder.setText(str(destination.last_folder))
        self.browse.setAccessibleDescription(f"Selected location: {destination.last_folder}")

    def _accept_destination(self) -> None:
        if self.destination is None:
            self._warn("Select a drive or use Browse to device.")
            self.browse.setFocus()
            return
        name = self.name.text().strip()
        if name and name.casefold() in self.existing_names:
            self._warn("Enter a unique name or leave it blank to use the device name.")
            self.name.setFocus()
            return
        if not name:
            base = self.destination.name
            name = base
            number = 2
            while name.casefold() in self.existing_names:
                name = f"{base} ({number})"
                number += 1
        self.destination = replace(self.destination, name=name, profile=self.profile.currentData())
        self.accept()
