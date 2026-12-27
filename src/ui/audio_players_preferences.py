"""Audio Players settings page and its destination editor."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from src.accessibility.icon_helper import get_app_icon
from src.accessibility.key_filters import blocks_plain_combo_arrow, is_unmapped_alt_letter
from src.accessibility.shortcut_helpers import exec_f1_shortcuts_dialog
from src.accessibility.style_helpers import (
    build_accessible_button_style, build_accessible_checkbox_style,
    build_accessible_combo_box_style, exec_styled_message_box,
)
from src.core.player_preferences import PlayerPreferences, SavedDestination, remember_destination
from src.core.player_transfer import PlayerProfile
from src.ui.accessible_dialog import AccessibleDialog
from src.ui.help_router import install_shift_f1_help


class AudioPlayersPreferences(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.preferences = PlayerPreferences()
        self.destinations = QComboBox()
        self.destinations.setAccessibleName("Saved destinations")
        self.destinations.setAccessibleDescription("Destinations available in Send Book to Player.")
        self.destinations.installEventFilter(self)
        self.details = QLabel(textFormat=Qt.TextFormat.PlainText)
        self.details.setWordWrap(True)

        layout = QVBoxLayout(self)
        label = QLabel("Saved destinations")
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

        self.default_check = QCheckBox("Use this player for Send")
        self.default_check.setAccessibleName("Use this player for Send")
        self.default_check.setAccessibleDescription("Use this player profile for Send and preselect its destination when available.")
        self.default_check.clicked.connect(self._set_default)
        layout.addWidget(self.default_check)
        layout.addStretch()
        self.destinations.currentIndexChanged.connect(self._selection_changed)
        self.set_preferences(PlayerPreferences())

    def apply_styles(self) -> None:
        height = self.owner.scaler.get_scaled_size(20)
        self.destinations.setStyleSheet(build_accessible_combo_box_style(height))
        style = build_accessible_button_style(height)
        for button in (self.add_button, self.edit_button, self.forget_button):
            button.setStyleSheet(style)
        self.default_check.setStyleSheet(build_accessible_checkbox_style("palette(highlight)"))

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

    def set_preferences(self, preferences: PlayerPreferences, index: int = 0) -> None:
        self.preferences = preferences
        self.destinations.blockSignals(True)
        self.destinations.clear()
        for number, destination in enumerate(preferences.destinations):
            label = destination.name
            if number == preferences.default_index:
                label += " (selected player)"
            self.destinations.addItem(label)
        if not preferences.destinations:
            self.destinations.addItem("No saved destinations")
        self.destinations.setCurrentIndex(min(index, self.destinations.count() - 1))
        self.destinations.blockSignals(False)
        self._selection_changed()

    def _selection_changed(self) -> None:
        index = self.destinations.currentIndex()
        selected = 0 <= index < len(self.preferences.destinations)
        for control in (self.edit_button, self.forget_button, self.default_check):
            control.setEnabled(selected)
        self.default_check.setChecked(selected and index == self.preferences.default_index)
        if selected:
            item = self.preferences.destinations[index]
            self.details.setText(f"{item.profile.value}. Last folder: {item.last_folder}")
            self.destinations.setAccessibleDescription(self.details.text())
        else:
            self.details.setText("")
            self.destinations.setAccessibleDescription("Add a destination to save it for future transfers.")

    def _add(self) -> None:
        self._edit_destination(None)

    def _edit(self) -> None:
        self._edit_destination(self.destinations.currentIndex())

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
            self.set_preferences(PlayerPreferences(tuple(items), self.preferences.default_index), index)
            self.destinations.setFocus()
            self.owner.set_status("Destination updated. Save preferences to keep the change.", announce=True)
        finally:
            editor.deleteLater()

    def _forget(self) -> None:
        index = self.destinations.currentIndex()
        items = list(self.preferences.destinations)
        removed = items.pop(index)
        default = self.preferences.default_index
        if default == index:
            default = None
        elif default is not None and index < default:
            default -= 1
        self.set_preferences(PlayerPreferences(tuple(items), default), index)
        self.destinations.setFocus()
        self.owner.set_status(f"Forgot {removed.name}. Save preferences to keep the change.", announce=True)

    def _set_default(self, checked: bool) -> None:
        index = self.destinations.currentIndex()
        default = index if checked else None
        self.set_preferences(replace(self.preferences, default_index=default), index)
        message = "Player selected for Send." if checked else "Player selection cleared."
        self.owner.set_status(message, announce=True)


class _DestinationEditor(AccessibleDialog):
    help_doc_override = "10_preferences.md"

    def __init__(self, owner, destination: SavedDestination | None, existing_names: set[str]):
        super().__init__(owner)
        self.scaler = owner.scaler
        self.destination = destination
        self.existing_names = existing_names
        self.setWindowTitle("Edit destination" if destination else "Add destination")
        self.setAccessibleName(self.windowTitle())
        self.setAccessibleDescription("Name a folder to use for future book transfers.")
        self.setWindowIcon(get_app_icon())
        self.setModal(True)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(destination.name if destination else "")
        self.name.setAccessibleName("Destination name")
        self.name.setAccessibleDescription("Name shown in Preferences and Send.")
        self.name.installEventFilter(self)
        form.addRow(QLabel("Name"), self.name)
        self.profile = QComboBox()
        self.profile.setAccessibleName("Player or folder")
        self.profile.setAccessibleDescription("Folder layout for this destination.")
        self.profile.setStyleSheet(build_accessible_combo_box_style(self.scaler.get_scaled_size(20)))
        for profile in PlayerProfile:
            self.profile.addItem(profile.value, profile)
        if destination:
            self.profile.setCurrentIndex(self.profile.findData(destination.profile))
        self.profile.installEventFilter(self)
        form.addRow(QLabel("Player or folder"), self.profile)
        self.folder = QLabel(str(destination.last_folder) if destination else "Choose a folder.")
        self.folder.setTextFormat(Qt.TextFormat.PlainText)
        self.folder.setWordWrap(True)
        form.addRow(QLabel("Folder"), self.folder)
        layout.addLayout(form)

        actions = QHBoxLayout()
        self.browse = QPushButton("Browse…")
        self.browse.setAccessibleName("Browse")
        self.browse.setAccessibleDescription("Choose the destination folder on the mounted volume.")
        self.browse.clicked.connect(self._browse)
        apply = QPushButton("OK")
        apply.setAccessibleName("OK")
        apply.setAccessibleDescription("Keep this destination in Preferences.")
        apply.clicked.connect(self._accept_destination)
        for button in (self.browse, apply):
            button.setAutoDefault(False)
            button.setDefault(False)
            button.setStyleSheet(build_accessible_button_style(self.scaler.get_scaled_size(20)))
            actions.addWidget(button)
        layout.addLayout(actions)
        self._help = install_shift_f1_help(self)
        self._shortcuts = QShortcut(QKeySequence("F1"), self)
        self._shortcuts.activated.connect(self._show_shortcuts)
        self.setTabOrder(self.name, self.profile)
        self.setTabOrder(self.profile, self.browse)
        self.setTabOrder(self.browse, apply)

    def _show_shortcuts(self) -> None:
        exec_f1_shortcuts_dialog(
            self, f"Keyboard Shortcuts - {self.windowTitle()}",
            [
                ("Alt+Down", "Open the player profile list"),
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
        QTimer.singleShot(0, self.name.setFocus)

    def eventFilter(self, source, event):
        if source is self.name and is_unmapped_alt_letter(event, ()):
            return True
        if source is self.profile and blocks_plain_combo_arrow(event):
            return True
        return super().eventFilter(source, event)

    def _warn(self, text: str) -> None:
        exec_styled_message_box(
            self, self.scaler.get_scaled_size(20), icon=QMessageBox.Icon.Warning,
            title=self.windowTitle(), text=text, scaler=self.scaler, window_icon=self.windowIcon(),
        )

    def _browse(self) -> None:
        start = str(self.destination.volume_root) if self.destination else ""
        folder = QFileDialog.getExistingDirectory(self, "Choose a player destination", start)
        if not folder:
            return
        try:
            self.destination = remember_destination(
                self.name.text().strip(), self.profile.currentData(), Path(folder)
            )
        except (OSError, ValueError) as error:
            self._warn(f"Could not select this folder. {error}")
            self.browse.setFocus()
            return
        self.folder.setText(str(self.destination.last_folder))
        self.browse.setAccessibleDescription(f"Selected folder: {self.destination.last_folder}")

    def _accept_destination(self) -> None:
        name = self.name.text().strip()
        if not name or name.casefold() in self.existing_names:
            self._warn("Enter a unique name for this destination.")
            self.name.setFocus()
            return
        if self.destination is None:
            self._warn("Browse to choose a destination folder.")
            self.browse.setFocus()
            return
        self.destination = replace(self.destination, name=name, profile=self.profile.currentData())
        self.accept()
