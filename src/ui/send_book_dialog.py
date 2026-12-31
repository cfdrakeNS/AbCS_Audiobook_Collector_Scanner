"""Accessible destination selection, confirmation and progress for Send."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
import shutil
import sys
from threading import Event

from PySide6.QtCore import QThread, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStatusBar,
    QVBoxLayout,
)

from src.accessibility.accessible_events import (
    announce_status_message,
    configure_status_bar_accessibility,
    read_status_bar_message,
)
from src.accessibility.icon_helper import get_app_icon
from src.accessibility.key_filters import blocks_plain_combo_arrow
from src.accessibility.shortcut_helpers import exec_f1_shortcuts_dialog
from src.accessibility.shortcuts import ShortcutContext, get_shortcut_manager, shortcuts_for_context
from src.accessibility.style_helpers import (
    MESSAGE_BOX_CANCEL_SCAN_ICONS,
    MESSAGE_BOX_DELETE_CONFIRM_ICONS,
    apply_visual_tooltip_map,
    build_accessible_button_style,
    build_accessible_combo_box_style,
    configure_compact_dialog_layout,
    exec_styled_message_box,
)
from src.core.library_root import IMPORT_DEFAULT_DIRECTORY_KEY
from src.core.player_preferences import (
    PlayerPreferences, load_player_preferences, resolve_saved_destination,
)
from src.core.android_transfer import AndroidTransferPlan, copy_to_android, prepare_android_transfer
from src.core.portable_devices import PortableDevice, discover_devices
from src.core.send_destination import (
    ANDROID_SETTING as LAST_ANDROID_DESTINATION_SETTING,
    KIND_SETTING as LAST_DESTINATION_KIND_SETTING,
    SETTING as LAST_VOLUME_DESTINATION_SETTING,
    resolve_saved_android_destination,
    resolve_saved_volume_destination,
    save_android_destination,
    save_volume_destination,
)
from src.core.player_transfer import (
    DestinationUnavailable,
    MissingOtherBooksShelf,
    PlayerProfile,
    TransferCancelled,
    TransferPlan,
    PublishedWithCleanupNeeded,
    copy_book,
    prepare_transfer,
    resolve_send_source,
)
from src.core.player_volumes import discover_removable_volumes, volume_for_folder
from src.ui.accessible_dialog import AccessibleDialog
from src.ui.help_router import install_shift_f1_help
from src.utils.settings_helpers import app_settings


class _TransferTask(QThread):
    progress = Signal(int)

    def __init__(
        self,
        operation: Callable[
            [Callable[[], bool], Callable[[int], None]],
            Path | TransferPlan | AndroidTransferPlan,
        ],
        parent,
    ):
        super().__init__(parent)
        self.operation = operation
        self.cancelled = Event()
        self._may_continue = Event()
        self._may_continue.set()
        self.result: Path | TransferPlan | AndroidTransferPlan | None = None
        self.error: Exception | None = None

    def pause(self) -> None:
        self._may_continue.clear()

    def resume(self) -> None:
        self._may_continue.set()

    def _check_cancelled(self) -> bool:
        self._may_continue.wait()
        return self.cancelled.is_set()

    def run(self) -> None:
        try:
            self.result = self.operation(self._check_cancelled, self.progress.emit)
        except Exception as error:
            self.error = error


class SendBookDialog(AccessibleDialog):
    def __init__(
        self, source: Path, title: str, parent=None, *,
        author: str = "", preferences=PlayerPreferences(), confirm_saved_destination: bool = False,
        preferred_android_device_id: str = "",
    ):
        super().__init__(parent)
        self.scaler = getattr(parent, "scaler", None)
        self._control_height = self.scaler.get_scaled_size(20) if self.scaler else 20
        self.source = source
        self.title = title.strip() or source.stem
        self.author = author.strip()
        self._task: _TransferTask | None = None
        self._confirming_cancel = False
        self._sent = False
        self._completion_message: str | None = None
        self._device_name = ""
        self._last_destination_missing = False
        self._close_after_cancel = False
        self._direct = False
        self._player = preferences.default
        self._preferred_android_device_id = preferred_android_device_id
        self._transfer_android = False
        self._saved_only = confirm_saved_destination and self._player is not None
        self._profile = self._player.profile if self._player is not None else PlayerProfile.FOLDER
        self._allow_browse = self._profile is PlayerProfile.FOLDER
        self._announce_focus_on_show = False

        self.setWindowTitle("Send Book to Player")
        self.setAccessibleName("Send Book to Player")
        self.setAccessibleDescription(
            "Copy a saved MP3, M4A, or M4B audiobook to a selected USB drive, SD card, or Android device."
        )
        self.setWindowIcon(get_app_icon())
        self.setModal(True)
        scale = self.scaler.get_scaled_size if self.scaler is not None else int
        text_width = max(scale(420), 360)
        layout = QVBoxLayout(self)
        configure_compact_dialog_layout(layout, self.scaler)
        title_label = QLabel(self.title, textFormat=Qt.TextFormat.PlainText)
        title_label.setWordWrap(True)
        title_label.setMinimumWidth(text_width)
        title_label.setMaximumWidth(text_width)
        layout.addWidget(title_label)
        label = QLabel("Send to:")
        destination_row = QHBoxLayout()
        destination_row.addWidget(label)
        self.destinations = QComboBox()
        self.destinations.setAccessibleName("Send to")
        self.destinations.setAccessibleDescription(
            "Choose a writable USB drive, SD card, or connected Android phone or tablet."
        )
        self.destinations.setStyleSheet(build_accessible_combo_box_style(self._control_height))
        self.destinations.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.destinations.setMinimumContentsLength(20)
        self.destinations.installEventFilter(self)
        label.setBuddy(self.destinations)
        destination_row.addWidget(self.destinations, 1)
        layout.addLayout(destination_row)

        self.browse_button = QPushButton("Browse…")
        self.browse_button.setVisible(self._allow_browse)
        self.refresh_button = QPushButton("Refresh")

        self.progress = QProgressBar()
        self.progress.setMaximumHeight(self._control_height)
        self.progress.setAccessibleName("Book copy progress")
        self.progress.setAccessibleDescription("Percentage of audiobook data copied.")
        self.progress.hide()
        layout.addWidget(self.progress)
        self.status_bar = QStatusBar()
        self.status_bar.setSizeGripEnabled(False)
        configure_status_bar_accessibility(self.status_bar)
        self.status = QLabel(textFormat=Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setMinimumWidth(text_width)
        self.status.setMaximumWidth(text_width)
        self.status_bar.addPermanentWidget(self.status, 1)
        layout.addWidget(self.status_bar)

        buttons = QHBoxLayout()
        self.send_button = QPushButton("Send")
        button_style = build_accessible_button_style(self._control_height)
        for button, name in (
            (self.browse_button, "Browse"),
            (self.refresh_button, "Refresh"),
            (self.send_button, "Send"),
        ):
            button.setAccessibleName(name)
            button.setStyleSheet(button_style)
            button.setAutoDefault(False)
            button.setDefault(False)
        apply_visual_tooltip_map({
            self.browse_button: ("Choose a folder", "Choose a folder, starting at the selected drive."),
            self.refresh_button: ("Refresh the drive list", "Check for connected removable drives."),
            self.send_button: ("Send the book", "Copy this book to the selected destination."),
        })
        buttons.addWidget(self.browse_button)
        buttons.addWidget(self.refresh_button)
        buttons.addStretch()
        buttons.addWidget(self.send_button)
        layout.addLayout(buttons)

        self.browse_button.clicked.connect(self._browse)
        self.refresh_button.clicked.connect(
            self._retry_saved if self._saved_only else self._refresh_destinations
        )
        self.destinations.currentIndexChanged.connect(self._selection_changed)
        self.send_button.clicked.connect(self._send)
        self._status_shortcut = QShortcut(QKeySequence("Alt+/"), self)
        self._status_shortcut.activated.connect(self._read_status)
        self._f1_shortcut = QShortcut(QKeySequence("F1"), self)
        self._f1_shortcut.activated.connect(self._show_shortcuts)
        self._help_shortcut = install_shift_f1_help(self)
        self.setTabOrder(self.destinations, self.browse_button)
        self.setTabOrder(self.browse_button, self.refresh_button)
        self.setTabOrder(self.refresh_button, self.send_button)
        self._refresh(preselect_default=True)
        if self._saved_only:
            for control in (title_label, label, self.destinations, self.browse_button, self.send_button):
                control.hide()
            self.setAccessibleDescription("")
        if self._saved_only and self.destinations.currentData() is not None:
            self._direct = True
            self.refresh_button.hide()

        actions = {"send_button": self.send_button.click}
        if self._saved_only:
            actions["refresh_button"] = self.refresh_button.click
        else:
            actions.update({
                "destinations": self.destinations.setFocus,
                "refresh_button": self.refresh_button.click,
            })
            if self._allow_browse:
                actions["browse_button"] = self.browse_button.click
        get_shortcut_manager().register_alt_shortcuts(self, ShortcutContext.SEND_BOOK_DIALOG, actions)

    def showEvent(self, event):
        super().showEvent(event)
        if self._direct:
            QTimer.singleShot(0, self._start_saved_destination)
        else:
            QTimer.singleShot(0, self._focus_initial_control)

    def _refresh_destinations(self) -> None:
        was_missing = self._last_destination_missing
        self._refresh(preselect_default=self._player is None)
        if (
            self._player is None
            and self.isVisible()
            and self.destinations.currentData() is not None
        ):
            self.send_button.setFocus(Qt.FocusReason.OtherFocusReason)
        if was_missing and self.isVisible():
            selection = self.destinations.currentData()
            if selection is None:
                self._status(self.status.text(), read=True)
            else:
                self._status(self._connected_destination_message(selection), read=True)

    def _connected_destination_message(
        self, selection: tuple[Path, int, Path] | PortableDevice,
    ) -> str:
        if isinstance(selection, PortableDevice):
            return (
                f"Android device reported by Windows as {selection.name} "
                "connected successfully."
            )
        if self._player is not None:
            name = self._profile.player_name if self._profile.named_player else self._player.name
        else:
            name = self.destinations.currentText().split(" — ", 1)[0]
            if name.startswith("Saved folder on "):
                name = name.removeprefix("Saved folder on ").split(": ", 1)[0]
        return f"{name or 'The saved destination'} connected successfully."

    def _focus_initial_control(self) -> None:
        if not self.isVisible():
            return
        if self.refresh_button.text() == "Retry" or self._last_destination_missing:
            target = self.refresh_button
        elif self.destinations.currentData() is not None:
            target = self.send_button
        else:
            target = self.destinations
        self.raise_()
        self.activateWindow()
        QApplication.processEvents()
        target.setFocus(Qt.FocusReason.OtherFocusReason)
        status_message = self.status.text().strip()
        if status_message:
            self._status(status_message, read=True)

    def _start_saved_destination(self) -> None:
        if not self.isVisible() or not self._direct or self._task is not None:
            return
        try:
            self._copy(self._prepare_plan(self.destinations.currentData()))
        except (OSError, ValueError) as error:
            self._saved_destination_failed(f"Could not prepare the transfer. {error}")

    def _show_saved_retry(self) -> None:
        self._direct = False
        self.refresh_button.setText("Retry")
        self.refresh_button.setAccessibleName("Retry")
        self.refresh_button.show()

    def _saved_destination_failed(self, message: str) -> None:
        self._show_saved_retry()
        self._status(f"{message} Press Escape to cancel.", read=True)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            focused = self.focusWidget()
            if isinstance(focused, QPushButton) and focused.isEnabled():
                focused.click()
                event.accept()
                return
        super().keyPressEvent(event)

    def eventFilter(self, source, event):
        if source is self.destinations and blocks_plain_combo_arrow(event):
            return True
        return super().eventFilter(source, event)

    def _show_shortcuts(self) -> None:
        shortcuts = shortcuts_for_context(ShortcutContext.SEND_BOOK_DIALOG)
        controls = {
            "destinations": self.destinations,
            "browse_button": self.browse_button,
            "refresh_button": self.refresh_button,
            "send_button": self.send_button,
        }
        descriptions = {}
        if self.refresh_button.text() == "Retry":
            descriptions["refresh_button"] = "Retry the saved device"
        rows = [
            (f"Alt+{key}", descriptions.get(control, description))
            for key, (description, control) in shortcuts.items()
            if controls[control].isVisible() and controls[control].isEnabled()
        ]
        if self.destinations.isVisible() and self.destinations.isEnabled():
            rows.append(("Alt+Down", "Open the destination list"))
        exec_f1_shortcuts_dialog(
            self, "Keyboard Shortcuts - Send Book to Player",
            [
                *rows,
                ("Escape", "Close this dialog or ask to cancel an active transfer"),
                ("Alt+/", "Read current status and progress"),
                ("Shift+F1", "Show Send help"),
            ],
        )

    def _read_status(self) -> None:
        text = self.status.text()
        if self.progress.isVisible() and self.progress.value() < 100:
            text = f"{text} {self.progress.value()} percent copied."
        read_status_bar_message(self.status_bar, announce_text=text, update_visible=False)

    def _status(
        self, text: str, *, read: bool = False, restore_focus: bool = True,
    ) -> None:
        self.status.setText(text)
        status_height = self.status.heightForWidth(self.status.width())
        if status_height < 0:
            status_height = self.status.sizeHint().height()
        if status_height >= 0:
            self.status.setFixedHeight(status_height)
        announce_status_message(
            self.status_bar, text, move_focus=read and self.isVisible(),
            restore_focus=restore_focus, update_visible=False,
        )

    def _refresh(self, *, preselect_default: bool = False) -> None:
        self.destinations.clear()
        self.destinations.addItem("Select a destination")
        if self._profile is PlayerProfile.ANDROID_USB:
            self._refresh_android()
            return
        discovery_error = None
        try:
            volumes = discover_removable_volumes()
        except OSError as error:
            volumes = ()
            discovery_error = error
        for volume in volumes:
            self.destinations.addItem(
                self._volume_display_name(volume),
                (volume.root, volume.serial, volume.root),
            )

        android_devices = ()
        android_error = None
        if self._player is None and sys.platform == "win32":
            try:
                android_devices = discover_devices()
            except OSError as error:
                android_error = error
            for device in android_devices:
                self.destinations.addItem(
                    f"Android phone or tablet — {device.name} (name reported by Windows)",
                    device,
                )

        self.refresh_button.setText("Refresh")
        self.refresh_button.setAccessibleName("Refresh")
        self.refresh_button.setAccessibleDescription(
            "Check for connected USB drives, SD cards, and Android devices."
        )
        if discovery_error is not None:
            self._status(f"Could not check connected USB drives and SD cards. {discovery_error}")
        elif self._player is None:
            settings = app_settings()
            if self._preferred_android_device_id:
                save_android_destination(settings, self._preferred_android_device_id)
                settings.setValue(LAST_DESTINATION_KIND_SETTING, "android")
            has_saved_volume = bool(
                settings.value(LAST_VOLUME_DESTINATION_SETTING, "", type=str)
            )
            has_saved_android = bool(
                settings.value(LAST_ANDROID_DESTINATION_SETTING, "", type=str)
            )
            kind = settings.value(LAST_DESTINATION_KIND_SETTING, "", type=str)
            if not kind:
                kind = "volume" if has_saved_volume else "android" if has_saved_android else ""

            if kind == "android":
                android = resolve_saved_android_destination(settings, android_devices)
                if android is None and self._preferred_android_device_id:
                    android = next(
                        (device for device in android_devices
                         if device.identifier.casefold() == self._preferred_android_device_id.casefold()),
                        None,
                    )
                if android is not None:
                    row = self.destinations.findData(android)
                    if preselect_default:
                        self.destinations.setCurrentIndex(row)
                    self._last_destination_missing = False
                    self._status("")
                else:
                    self._last_destination_missing = has_saved_android
                    if has_saved_android:
                        self.refresh_button.setAccessibleDescription(
                            "Connect the last used Android device, unlock it, then choose Refresh."
                        )
                        self._status(
                            "The last used Android device was not found. It may not be connected. "
                            "Connect and unlock it, then choose Refresh, or select another destination."
                        )
                    elif android_error is not None:
                        self._status(f"Could not check Android devices. {android_error}")
                    elif volumes:
                        self._status("")
                    else:
                        self._status(
                            "No writable destination was found. Connect a USB drive, SD card, "
                            "or Android device, then choose Refresh."
                        )
            elif kind == "volume" or has_saved_volume:
                resolved = resolve_saved_volume_destination(settings, volumes)
                if resolved is not None:
                    self._last_destination_missing = False
                    folder, volume = resolved
                    selection = (folder, volume.serial, volume.root)
                    row = next(
                        (index for index in range(1, self.destinations.count())
                         if self.destinations.itemData(index) == selection),
                        -1,
                    )
                    if row < 0:
                        row = self.destinations.count()
                        self.destinations.addItem(
                            f"Saved folder on {self._volume_display_name(volume)}: {folder}",
                            selection,
                        )
                    if preselect_default:
                        self.destinations.setCurrentIndex(row)
                    self._status("")
                else:
                    self._last_destination_missing = True
                    self.refresh_button.setAccessibleDescription(
                        "Connect the last used USB drive or SD card, then choose Refresh."
                    )
                    self._status(
                        "The last used USB drive or SD card was not found. It may not be connected. "
                        "Connect it, then choose Refresh, or select another destination."
                    )
            elif android_error is not None and not volumes and not android_devices:
                self._status(f"Could not check Android devices. {android_error}")
            elif android_error is not None:
                self._status(
                    f"Could not check Android devices. {android_error} "
                    "USB drives and SD cards remain available."
                )
            elif volumes or android_devices:
                self._status("")
            else:
                self._status(
                    "No writable destination was found. Connect a USB drive, SD card, "
                    "or Android device, then choose Refresh."
                )
        elif self._player is not None:
            resolved = resolve_saved_destination(self._player, volumes)
            needs_retry = resolved is None
            refresh_label = "Retry" if needs_retry else "Refresh"
            self.refresh_button.setText(refresh_label)
            self.refresh_button.setAccessibleName(refresh_label)
            if resolved is not None:
                folder, volume = resolved
                selection = (folder, volume.serial, volume.root)
                row = next(
                    (index for index in range(1, self.destinations.count())
                     if self.destinations.itemData(index) == selection),
                    -1,
                )
                if row < 0:
                    row = self.destinations.count()
                    self.destinations.addItem(f"Saved folder on {volume.display_name}: {folder}", selection)
                if preselect_default:
                    self.destinations.setCurrentIndex(row)
                    self._status("Saved destination selected. Review the current folder before sending.")
                else:
                    self._status("Choose the destination drive.")
            else:
                name = self._profile.player_name if self._profile.named_player else self._player.name
                name = name or self._profile.player_name
                if self._profile.method in ("SD card", "microSD card"):
                    instruction = (
                        f"Insert the {self._profile.method} for {name}."
                        if self._profile.named_player else f"Insert the saved {self._profile.method} ({name})."
                    )
                else:
                    instruction = f"Connect {name}."
                self.refresh_button.setAccessibleDescription(instruction)
                message = (
                    f"The saved destination for {name} was not found. "
                    f"The device or media may not be connected. {instruction} Then choose Retry."
                )
                if self._saved_only:
                    message = f"{message} Press Escape to cancel."
                self._status(message)
        self._selection_changed()

    @staticmethod
    def _volume_display_name(volume) -> str:
        try:
            usage = shutil.disk_usage(volume.root)
            free = f"{usage.free / 1_000_000_000:.1f} GB free of {usage.total / 1_000_000_000:.1f} GB"
        except OSError:
            free = "capacity unavailable"
        filesystem = volume.filesystem or "unknown filesystem"
        return f"{volume.display_name} — {filesystem}, {free}"


    def _refresh_android(self) -> None:
        try:
            devices = discover_devices()
        except OSError:
            devices = ()
        for device in devices:
            if device.identifier.casefold() == self._player.device_id.casefold():
                self.destinations.addItem(device.name, device)
                self.destinations.setCurrentIndex(1)
                return
        reported_name = self._player.name or "saved Android device"
        instruction = (
            f"The Android device reported by Windows as {reported_name} was not found. "
            "It may not be connected. Connect and unlock it, and enable USB File Transfer."
        )
        self.refresh_button.setText("Retry")
        self.refresh_button.setAccessibleName("Retry")
        self.refresh_button.setAccessibleDescription(
            f"Connect and unlock the Android device reported by Windows as {reported_name}, "
            "enable USB File Transfer, then choose Retry."
        )
        self._status(f"{instruction} Then choose Retry. Press Escape to cancel.")

    def _retry_saved(self) -> None:
        if self._direct or self._task is not None:
            return
        self._refresh(preselect_default=True)
        selection = self.destinations.currentData()
        if selection is None:
            self._status(self.status.text(), read=True)
            return
        self._status(self._connected_destination_message(selection), read=True)
        try:
            plan = self._prepare_plan(selection)
            self._direct = True
            self._copy(plan)
        except (OSError, ValueError) as error:
            self._saved_destination_failed(f"Could not prepare the transfer. {error}")

    def _browse(self) -> None:
        if not self._allow_browse:
            return
        selected = self.destinations.currentData()
        if not isinstance(selected, tuple):
            self._status("Select a USB drive or SD card before choosing a folder.", read=True)
            self.destinations.setFocus()
            return
        selected_folder, serial, root = selected
        start = str(selected_folder)
        folder = QFileDialog.getExistingDirectory(self, "Choose a destination folder", start)
        if not folder:
            return
        try:
            path = Path(folder).resolve(strict=True)
            volume = volume_for_folder(path)
            if not path.is_relative_to(root) or volume.root != root or volume.serial != serial:
                raise ValueError("Choose a folder on the selected USB drive or SD card.")
            if volume.read_only:
                raise PermissionError("The selected volume is read-only.")
            mounted = discover_removable_volumes()
            matches = [
                candidate for candidate in mounted
                if candidate.root == root and candidate.serial == serial and not candidate.read_only
            ]
            if len(matches) != 1:
                raise OSError("The selected USB drive or SD card is no longer available.")
            save_volume_destination(app_settings(), path, matches[0])
        except (OSError, ValueError) as error:
            self._status(f"Could not select the folder. {error}", read=True)
            return
        selection = (path, volume.serial, volume.root)
        index = next(
            (index for index in range(self.destinations.count())
             if self.destinations.itemData(index) == selection),
            -1,
        )
        if index < 0:
            self.destinations.addItem(str(path), selection)
            index = self.destinations.count() - 1
        self.destinations.setCurrentIndex(index)
        self.send_button.setFocus()
        self._status(f"Selected {volume.display_name}. Folder {path}.", read=True)

    def _selection_changed(self) -> None:
        selection = self.destinations.currentData()
        ready = selection is not None
        self.send_button.setEnabled(not self._sent and self._task is None and ready)
        if self._allow_browse:
            is_volume = isinstance(selection, tuple)
            self.browse_button.setEnabled(is_volume and not self._sent)
            if isinstance(selection, PortableDevice):
                self.browse_button.setAccessibleDescription(
                    "Browse is available only for USB drives and SD cards."
                )
                settings = app_settings()
                save_android_destination(settings, selection.identifier)
                settings.setValue(LAST_DESTINATION_KIND_SETTING, "android")
                self._last_destination_missing = False
                self._status("")
            elif is_volume:
                self.browse_button.setAccessibleDescription(
                    "Choose a folder on the selected USB drive or SD card."
                )
                folder, serial, root = selection
                try:
                    volume = next(
                        item for item in discover_removable_volumes()
                        if item.root == root and item.serial == serial
                    )
                    settings = app_settings()
                    save_volume_destination(settings, folder, volume)
                    settings.setValue(LAST_DESTINATION_KIND_SETTING, "volume")
                    self._last_destination_missing = False
                    self._status("")
                except (OSError, StopIteration, ValueError):
                    self._status(
                        "The selected USB drive or SD card is unavailable. Refresh the list and choose it again."
                    )

    def _send(self) -> None:
        if not self._saved_only:
            self._prepare()

    def _ask_overwrite(self, text: str) -> bool:
        yes = QMessageBox.StandardButton.Yes
        no = QMessageBox.StandardButton.No
        return exec_styled_message_box(
            self, self._control_height, icon=QMessageBox.Icon.Question,
            title="Overwrite existing book?", text=text,
            scaler=self.scaler, window_icon=self.windowIcon(),
            buttons=yes | no,
            default_button=no,
            button_accessibility={
                yes: ("Yes", "Replace the existing book."),
                no: ("No", "Keep the existing book."),
            },
            escape_button=no,
            button_icon_roles=MESSAGE_BOX_DELETE_CONFIRM_ICONS,
        ) == QMessageBox.StandardButton.Yes

    def _prepare(self) -> None:
        selection = self.destinations.currentData()
        if self._sent or self._task is not None or selection is None:
            return
        source, title, profile = self.source, self.title, self._profile

        def prepare(_cancelled, _progress):
            if isinstance(selection, PortableDevice):
                return prepare_android_transfer(source, title, selection)
            folder, serial, _root = selection
            return prepare_transfer(
                source, folder, title, expected_volume_serial=serial, profile=profile,
                single_file_direct=profile is PlayerProfile.FOLDER,
            )

        self.progress.hide()
        self._start(
            "Checking the book and destination. Press Escape to cancel.",
            prepare,
            announce=False,
        )

    def _prepare_plan(self, selection: tuple[Path, int, Path] | PortableDevice) -> TransferPlan | AndroidTransferPlan:
        if isinstance(selection, PortableDevice):
            return prepare_android_transfer(self.source, self.title, selection)
        folder, serial, _root = selection
        return prepare_transfer(
            self.source, folder, self.title, expected_volume_serial=serial, profile=self._profile,
            single_file_direct=self._profile is PlayerProfile.FOLDER,
        )

    def _start(self, message: str, operation, *, announce: bool = True) -> None:
        task = self._task = _TransferTask(operation, self)
        self.raise_()
        self.activateWindow()
        for control in (self.destinations, self.browse_button, self.refresh_button, self.send_button):
            control.setEnabled(False)
        self._status(message, read=announce, restore_focus=not announce)
        task.progress.connect(self._set_progress, Qt.ConnectionType.QueuedConnection)
        task.finished.connect(self._finished, Qt.ConnectionType.QueuedConnection)
        task.start()

    @Slot(int)
    def _set_progress(self, percent: int) -> None:
        self.progress.setValue(percent)
        self.progress.setFocus()

    def _copy(self, plan: TransferPlan | AndroidTransferPlan) -> None:
        if isinstance(plan, AndroidTransferPlan):
            self._device_name = plan.device.name
            self._confirm_copy(plan)
            return
        try:
            volume = volume_for_folder(plan.staging_parent)
            if volume.serial != plan.staging_parent_identity[2]:
                raise OSError("The destination changed. Select it again before sending.")
        except OSError as error:
            message = (
                "The selected destination is unavailable or has changed. "
                "Reconnect the drive if you removed it, then select the destination again."
            )
            if self._direct:
                self._saved_destination_failed(message)
                return
            self._status(message, read=True)
            return

        device_name = (
            plan.profile.player_name if plan.profile.named_player
            else volume.label.strip() or str(volume.root)
        )
        self._device_name = device_name
        self._confirm_copy(plan)

    def _confirm_copy(self, plan: TransferPlan | AndroidTransferPlan) -> None:
        if plan.existing_book is None:
            self._start_copy(plan)
            return

        count = len(plan.tracks)
        unit = "file" if count == 1 else "files"
        lines = [f"Replace the existing copy of {self.title}?"]
        if self.author:
            lines.append(f"By {self.author}")
        lines.extend([
            f"Device: {self._device_name}",
            f"{count:,} {unit}, {plan.total_bytes / 1_000_000:,.2f} MB.",
        ])
        if isinstance(plan, AndroidTransferPlan):
            destination = Path("Internal storage") / "Audiobooks" / plan.title
            destination_label = "Folder"
        else:
            destination = plan.book_folder
            destination_label = "File" if plan.single_file else "Folder"
        lines.append(f"{destination_label}: {destination}.")
        lines.extend(("Yes replaces the existing copy. No keeps it.", "Press Escape to keep the existing copy."))

        if self._ask_overwrite("\n".join(lines)):
            self._start_copy(plan)
        else:
            if self._direct:
                self._direct = False
                self.refresh_button.show()
            self._status("Existing book kept. Transfer canceled.", read=True)

    def _start_copy(self, plan: TransferPlan | AndroidTransferPlan) -> None:
        overwrite = plan.existing_book is not None
        self._transfer_android = isinstance(plan, AndroidTransferPlan)

        def copy(cancelled, progress):
            reported = 0

            def update(processed):
                nonlocal reported
                percent = min(99, processed * 100 // max(1, plan.total_bytes))
                if percent >= reported + 5:
                    reported = percent
                    progress(percent)

            if isinstance(plan, AndroidTransferPlan):
                return copy_to_android(plan, overwrite=overwrite, cancelled=cancelled, progress=update)
            return copy_book(plan, overwrite=overwrite, cancelled=cancelled, progress=update)

        self.progress.setValue(0)
        self.progress.show()
        if self._direct:
            self.refresh_button.hide()
        self._start("Sending book. Press Escape to cancel.", copy)

    @Slot()
    def _finished(self) -> None:
        task = self._task
        if task is None or not task.isFinished() or self._confirming_cancel:
            return
        self._task = None
        self._sent = isinstance(task.result, Path) or isinstance(task.error, PublishedWithCleanupNeeded)
        for control in (self.destinations, self.browse_button, self.refresh_button):
            control.setEnabled(not self._sent)
        self._selection_changed()
        task.deleteLater()
        if self._close_after_cancel and not self._sent and (
            isinstance(task.error, TransferCancelled)
            or (task.cancelled.is_set() and task.error is None)
        ):
            self._close_after_cancel = False
            self.reject()
            return
        self._close_after_cancel = False

        if isinstance(task.result, (TransferPlan, AndroidTransferPlan)):
            self._copy(task.result)
            return

        if self._sent:
            self._close_after_cancel = False
            self.progress.setValue(100)
            self.progress.hide()
            message = f"{self.title} successfully sent to {self._device_name}."
            if self._transfer_android:
                message += " The book is in Internal storage / Audiobooks."
            elif self._profile is PlayerProfile.STREAM_3_SD:
                message += " Safely eject the SD card, insert it in your player, and open Other Books."
            elif self._profile is PlayerProfile.NLS_DA2_USB:
                message += " Safely eject the USB drive, connect it to the DA2, and open Bookshelf."
            elif self._profile.other_books:
                message += " Safely eject the media, connect it to the Stratus M, and open Other Books."
            elif self._profile is PlayerProfile.SENSEPLAYER_MICROSD:
                message += " Safely eject the microSD card, insert it in your player, and open the book folder in File Manager."
            elif self._profile in (PlayerProfile.JOY_SD, PlayerProfile.JOY_USB, PlayerProfile.JOY_PLAYER):
                message += " Safely eject the media and connect it to your Joy Player."
            else:
                message += " Safely eject removable media before removing it."
            if isinstance(task.error, PublishedWithCleanupNeeded):
                message += f" AbCS could not finish cleanup at {task.error.cleanup_path}."
            self._completion_message = message
            self._status(message)
            self.accept()
            return

        self.raise_()
        self.activateWindow()
        if self._direct:
            self._show_saved_retry()
        else:
            self.status.setFocusPolicy(Qt.NoFocus)
            self.send_button.setFocus()

        if isinstance(task.error, TransferCancelled) or (task.cancelled.is_set() and task.error is None):
            self.progress.hide()
            self._status("Transfer canceled.", read=True)
        elif isinstance(task.error, MissingOtherBooksShelf):
            self.progress.hide()
            self._status(str(task.error), read=True)
        elif task.error is not None:
            self.progress.hide()
            message = (
                str(task.error) if isinstance(task.error, DestinationUnavailable)
                else f"Could not send the book. {task.error}"
            )
            self._status(message, read=True)

    def reject(self) -> None:
        if self._task is None:
            super().reject()
            return
        task = self._task
        if task.cancelled.is_set() or self._confirming_cancel:
            return
        if task.isFinished():
            self._finished()
            return

        self._confirming_cancel = True
        task.pause()
        try:
            answer = exec_styled_message_box(
                self, self._control_height,
                icon=QMessageBox.Icon.Question, title="Cancel book transfer?",
                text="Cancel this transfer? Choose No or press Escape to resume.",
                buttons=QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                default_button=QMessageBox.StandardButton.No,
                button_accessibility={
                    QMessageBox.StandardButton.Yes: ("Yes", "Cancel this transfer."),
                    QMessageBox.StandardButton.No: ("No", "Continue this transfer."),
                },
                button_icon_roles=MESSAGE_BOX_CANCEL_SCAN_ICONS,
                scaler=self.scaler, window_icon=self.windowIcon(),
            )
            if answer == QMessageBox.StandardButton.Yes:
                task.cancelled.set()
                self._close_after_cancel = True
        finally:
            self._confirming_cancel = False
            task.resume()

        if task.isFinished():
            self._finished()
        else:
            if task.cancelled.is_set():
                self._status("Canceling. Waiting for the transfer to stop…", read=True)
            else:
                self.status.setFocus()


def show_send_book_dialog(
    source: Path, title: str, parent=None, *,
    author: str = "", preferences=PlayerPreferences(), preferred_android_device_id: str = "",
) -> None:
    """Run the dialog and restore focus to the control that opened it."""
    previous = QApplication.focusWidget()
    dialog = SendBookDialog(
        source, title, parent, author=author, preferences=preferences,
        confirm_saved_destination=preferences.default is not None,
        preferred_android_device_id=preferred_android_device_id,
    )
    completion_message = None
    try:
        dialog.exec()
        completion_message = dialog._completion_message
    finally:
        dialog.deleteLater()
        if previous is not None:
            previous.setFocus()
    if completion_message:
        scaler = getattr(parent, "scaler", None)
        scaled_height = scaler.get_scaled_size(20) if scaler is not None else 20
        exec_styled_message_box(
            parent,
            scaled_height,
            icon=QMessageBox.Information,
            title="Book Sent",
            text=completion_message,
            buttons=QMessageBox.Ok,
            default_button=QMessageBox.Ok,
            escape_button=QMessageBox.Ok,
        )


def send_saved_book(parent, book, collection_root: str) -> None:
    """Open Send using the saved record and the same import setting as Listen."""
    settings = app_settings()
    saved_preferences = load_player_preferences(settings)
    saved_android = (
        saved_preferences.default
        if saved_preferences.default is not None
        and saved_preferences.default.profile is PlayerProfile.ANDROID_USB
        else None
    )
    preferred_android_device_id = ""
    if saved_android is not None and sys.platform == "win32":
        if not settings.value(LAST_DESTINATION_KIND_SETTING, "", type=str):
            preferred_android_device_id = saved_android.device_id
    try:
        import_dir = settings.value(IMPORT_DEFAULT_DIRECTORY_KEY, "", type=str)
    except TypeError:
        import_dir = settings.value(IMPORT_DEFAULT_DIRECTORY_KEY, "")
    try:
        source = resolve_send_source(
            book.book_id, book.path or "", collection_root, import_dir or ""
        )
    except (OSError, ValueError) as error:
        _report_send_error(parent, str(error))
        return
    show_send_book_dialog(
        source, book.title or "", parent, author=book.author_name or "",
        preferred_android_device_id=preferred_android_device_id,
    )


def _report_send_error(parent, message: str) -> None:
    exec_styled_message_box(
        parent, parent.scaler.get_scaled_size(20),
        icon=QMessageBox.Icon.Warning, title="Send Book to Player", text=message,
    )
    parent.set_status(message, announce=False)
