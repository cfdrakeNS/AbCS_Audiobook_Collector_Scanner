"""Audio Players settings page and its destination editor."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFormLayout,
    QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from src.accessibility.icon_helper import get_app_icon
from src.accessibility.key_filters import blocks_plain_combo_arrow
from src.accessibility.shortcut_helpers import exec_f1_shortcuts_dialog
from src.accessibility.style_helpers import (
    build_accessible_button_style,
    build_accessible_combo_box_style, configure_compact_dialog_layout, exec_styled_message_box,
)
from src.core.player_preferences import PlayerPreferences, SavedDestination, remember_android, remember_destination
from src.core.player_transfer import PlayerProfile
from src.core.player_volumes import WindowsVolume, discover_removable_volumes
from src.core.portable_devices import PortableDevice, discover_devices
from src.ui.accessible_dialog import AccessibleDialog
from src.ui.help_router import install_shift_f1_help


def _profile_label(profile: PlayerProfile) -> str:
    if profile is PlayerProfile.FOLDER:
        return "Saved folder"
    if profile.named_player:
        return f"{profile.player_name} — {profile.method}"
    return profile.player_name


class AudioPlayersPreferences(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.preferences = PlayerPreferences()
        self.details = QLabel(textFormat=Qt.TextFormat.PlainText)
        self.details.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Player for Send"))
        layout.addWidget(self.details)

        actions = QHBoxLayout()
        self.configure_button = QPushButton()
        self.configure_button.setAutoDefault(False)
        self.configure_button.clicked.connect(self._configure)
        actions.addWidget(self.configure_button)

        self.clear_button = QPushButton("Clear player")
        self.clear_button.setAccessibleName("Clear player")
        self.clear_button.setAccessibleDescription("Clear the player used by Send Book to Player.")
        self.clear_button.setAutoDefault(False)
        self.clear_button.clicked.connect(self._clear)
        actions.addWidget(self.clear_button)
        actions.addStretch()
        layout.addLayout(actions)
        layout.addStretch()
        self.set_preferences(PlayerPreferences())

    def apply_styles(self) -> None:
        style = build_accessible_button_style(self.owner.scaler.get_scaled_size(20))
        for button in (self.configure_button, self.clear_button):
            button.setStyleSheet(style)

    def set_preferences(self, preferences: PlayerPreferences) -> None:
        self.preferences = preferences
        active = preferences.default
        action = "Change player" if active else "Set up player"
        self.configure_button.setText(f"{action}…")
        self.configure_button.setAccessibleName(action)
        self.clear_button.setEnabled(active is not None)
        details = (
            f"{_profile_label(active.profile)}. Location: {active.last_folder}"
            if active else "No player configured."
        )
        if active and active.profile is PlayerProfile.ANDROID_USB:
            details = f"{active.name}. Location: Internal storage / Audiobooks"
        self.details.setText(details)
        self.configure_button.setAccessibleDescription(details)

    def _configure(self) -> None:
        index = self.preferences.default_index
        items = list(self.preferences.destinations)
        editor = _DestinationEditor(self.owner, self.preferences.default)
        try:
            accepted = editor.exec() == QDialog.DialogCode.Accepted
            self.configure_button.setFocus()
            if not accepted:
                return
            # Keep entries from older settings, but expose just the active setup.
            if index is None:
                index = len(items)
                items.append(editor.destination)
            else:
                items[index] = editor.destination
            self.set_preferences(PlayerPreferences(tuple(items), index))
            self.owner.set_status("Player updated. Save Preferences to keep the change.", announce=True)
        finally:
            editor.deleteLater()

    def _clear(self) -> None:
        items = list(self.preferences.destinations)
        items.pop(self.preferences.default_index)
        self.set_preferences(PlayerPreferences(tuple(items)))
        self.configure_button.setFocus()
        self.owner.set_status("Player cleared. Save Preferences to keep the change.", announce=True)


class _DestinationEditor(AccessibleDialog):
    help_doc_override = "10_preferences.md"

    def __init__(self, owner, destination: SavedDestination | None):
        super().__init__(owner)
        self.scaler = owner.scaler
        self.destination = destination
        self.setWindowTitle("Change player" if destination else "Set up player")
        self.setAccessibleName(self.windowTitle())
        self.setAccessibleDescription("Choose the player and transfer mode, then the destination. Press Escape to cancel.")
        self.setWindowIcon(get_app_icon())
        self.setModal(True)

        layout = QVBoxLayout(self)
        configure_compact_dialog_layout(layout, self.scaler)
        form = QFormLayout()
        form.setHorizontalSpacing(self.scaler.get_scaled_size(8))
        form.setVerticalSpacing(self.scaler.get_scaled_size(8))
        height = self.scaler.get_scaled_size(20)
        self.profile = QComboBox()
        self.profile.setAccessibleName("Player and transfer mode")
        self.profile.setAccessibleDescription("Choose a player and how to connect its media.")
        self.profile.setStyleSheet(build_accessible_combo_box_style(height))
        self.profile.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.profile.setMinimumContentsLength(30)
        self.profile.addItem("Select a player")
        profiles = list(PlayerProfile.selectable())
        if destination and destination.profile is not PlayerProfile.FOLDER and destination.profile not in profiles:
            profiles.insert(0, destination.profile)
        for profile in profiles:
            self.profile.addItem(_profile_label(profile), profile)
        if destination and destination.profile in profiles:
            self.profile.setCurrentIndex(self.profile.findData(destination.profile))
        profile_label = QLabel("Player and mode")
        profile_label.setBuddy(self.profile)
        form.addRow(profile_label, self.profile)

        self.devices = QComboBox()
        self.devices.setAccessibleName("Destination drive")
        self.devices.setAccessibleDescription("Select a removable drive by its name and drive letter.")
        self.devices.setStyleSheet(build_accessible_combo_box_style(height))
        self.devices.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.devices.setMinimumContentsLength(20)
        self.device_label = QLabel("Destination drive")
        self.device_label.setBuddy(self.devices)
        form.addRow(self.device_label, self.devices)

        self.folder = QLabel(str(destination.last_folder) if destination else "Choose a destination.")
        self.folder.setTextFormat(Qt.TextFormat.PlainText)
        self.folder.setWordWrap(True)
        self.folder.setMaximumWidth(self.scaler.get_scaled_size(360))
        self.location_label = QLabel("Selected location")
        form.addRow(self.location_label, self.folder)

        for control in (self.profile, self.devices):
            control.installEventFilter(self)
        layout.addLayout(form)

        actions = QHBoxLayout()
        actions.addWidget(QLabel("Press Escape to cancel."))
        actions.addStretch()
        apply = QPushButton("OK")
        apply.setAccessibleName("OK")
        apply.setAccessibleDescription("Keep this destination in Preferences.")
        apply.clicked.connect(self._accept_destination)
        apply.setAutoDefault(False)
        apply.setDefault(False)
        apply.setStyleSheet(build_accessible_button_style(height))
        actions.addWidget(apply)
        layout.addLayout(actions)
        self._load_devices()
        self._update_destination_controls()
        self.profile.currentIndexChanged.connect(self._profile_changed)
        self.devices.currentIndexChanged.connect(self._select_device)
        self._help = install_shift_f1_help(self)
        self._shortcuts = QShortcut(QKeySequence("F1"), self)
        self._shortcuts.activated.connect(self._show_shortcuts)
        self.setTabOrder(self.profile, self.devices)
        self.setTabOrder(self.devices, apply)

    def _show_shortcuts(self) -> None:
        exec_f1_shortcuts_dialog(
            self, f"Keyboard Shortcuts - {self.windowTitle()}",
            [
                ("Alt+Down", "Open the focused player or drive list"),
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
        if source in (self.profile, self.devices) and blocks_plain_combo_arrow(event):
            return True
        return super().eventFilter(source, event)

    def _warn(self, text: str) -> None:
        exec_styled_message_box(
            self, self.scaler.get_scaled_size(20), icon=QMessageBox.Icon.Warning,
            title=self.windowTitle(), text=text, scaler=self.scaler, window_icon=self.windowIcon(),
        )

    def _update_destination_controls(self) -> None:
        profile = self.profile.currentData()
        use_drive = profile is not None
        self.device_label.setVisible(use_drive)
        self.devices.setVisible(use_drive)
        # Normal drive choices already show the location. Keep older saved paths visible.
        show_location = (
            self.destination is not None
            and (self.destination.relative_folder.parts or self.devices.currentIndex() == 0)
        )
        self.location_label.setVisible(bool(show_location))
        self.folder.setVisible(bool(show_location))

    def _profile_changed(self) -> None:
        self.destination = None
        self.folder.setText("Choose a destination.")
        self._load_devices()
        self._update_destination_controls()

    def _load_devices(self) -> None:
        android = self.profile.currentData() is PlayerProfile.ANDROID_USB
        name = "Destination phone or tablet" if android else "Destination drive"
        self.device_label.setText(name)
        self.devices.setAccessibleName(name)
        self.devices.setAccessibleDescription(
            "Select the unlocked device connected in USB File Transfer mode."
            if android else "Select a removable drive by its name and drive letter."
        )
        try:
            devices = discover_devices() if android else discover_removable_volumes()
        except OSError:
            devices = ()
        self.devices.blockSignals(True)
        self.devices.clear()
        if android:
            self.devices.addItem("Select a device" if devices else "No USB file transfer device found")
        else:
            self.devices.addItem("Select a drive" if devices else "No removable drives found")
        selected = 0
        for device in devices:
            if isinstance(device, PortableDevice):
                self.devices.addItem(device.name, device)
                matches = self.destination and self.destination.device_id == device.identifier
            else:
                self.devices.addItem(device.display_name, device)
                matches = self.destination and (
                    self.destination.volume_root == device.root and self.destination.volume_serial == device.serial
                )
            if matches:
                selected = self.devices.count() - 1
        self.devices.setCurrentIndex(selected)
        self.devices.blockSignals(False)

    def _select_device(self) -> None:
        volume = self.devices.currentData()
        self.destination = None
        self.folder.setText("Choose a destination drive.")
        if isinstance(volume, PortableDevice):
            self.destination = remember_android(volume)
            self.folder.setText("Internal storage / Audiobooks")
        elif volume is not None:
            self._set_folder(volume.root, expected=volume)
        self._update_destination_controls()

    def _set_folder(self, folder: Path, *, expected: WindowsVolume) -> None:
        try:
            destination = remember_destination("", self.profile.currentData(), folder)
            if (
                destination.volume_root != expected.root or destination.volume_serial != expected.serial
            ):
                raise OSError("The selected device changed. Reopen the editor and select it again.")
        except (OSError, ValueError) as error:
            self._warn(f"Could not select this destination. {error}")
            self.devices.setFocus()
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
        self._update_destination_controls()

    def _accept_destination(self) -> None:
        profile = self.profile.currentData()
        if profile is None:
            self._warn("Select a player and transfer mode.")
            self.profile.setFocus()
            return
        if self.destination is None:
            if profile is PlayerProfile.ANDROID_USB:
                self._warn("Select your phone or tablet. If it is missing, unlock it, enable USB File Transfer, and reopen this editor.")
            else:
                self._warn("Select a destination drive. If it is missing, reconnect it and reopen this editor.")
            self.devices.setFocus()
            return
        self.accept()
