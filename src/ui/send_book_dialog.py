"""Accessible destination selection, confirmation and progress for Send."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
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
    apply_visual_tooltip_map,
    build_accessible_button_style,
    build_accessible_combo_box_style,
    configure_compact_dialog_layout,
    exec_styled_message_box,
)
from src.core.library_root import IMPORT_DEFAULT_DIRECTORY_KEY
from src.core.player_preferences import PlayerPreferences, load_player_preferences, resolve_saved_destination
from src.core.android_transfer import AndroidTransferPlan, copy_to_android, prepare_android_transfer
from src.core.portable_devices import PortableDevice, discover_devices
from src.core.player_transfer import (
    DestinationUnavailable,
    MissingOtherBooksShelf,
    PlayerProfile,
    PublishedWithBackup,
    TransferCancelled,
    TransferPlan,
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
        self, operation: Callable[[Callable[[], bool], Callable[[int], None]], Path | TransferPlan],
        parent,
    ):
        super().__init__(parent)
        self.operation = operation
        self.cancelled = Event()
        self._may_continue = Event()
        self._may_continue.set()
        self.result: Path | TransferPlan | None = None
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
    help_doc_override = "26_listen_to_a_book.md"

    def __init__(
        self, source: Path, title: str, parent=None, *,
        author: str = "", preferences=PlayerPreferences(), confirm_saved_destination: bool = False,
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
        self._device_name = ""
        self._direct = False
        self._pending_plan: TransferPlan | AndroidTransferPlan | None = None
        self.opening_error: OSError | ValueError | None = None
        self._player = preferences.default
        self._saved_only = confirm_saved_destination and self._player is not None
        self._profile = self._player.profile if self._player is not None else PlayerProfile.FOLDER
        self._allow_browse = self._profile is PlayerProfile.FOLDER

        self.setWindowTitle("Send Book to Player")
        self.setAccessibleName("Send Book to Player")
        self.setAccessibleDescription("Copy a saved MP3 audiobook to a selected drive or folder.")
        self.setWindowIcon(get_app_icon())
        self.setModal(True)
        scale = self.scaler.get_scaled_size if self.scaler is not None else int
        text_width = max(scale(420), 360)
        layout = QVBoxLayout(self)
        configure_compact_dialog_layout(layout, self.scaler)
        title_label = QLabel(self.title, textFormat=Qt.TextFormat.PlainText)
        title_label.setWordWrap(True)
        title_label.setFixedWidth(text_width)
        layout.addWidget(title_label)
        self.confirmation_text = QLabel(textFormat=Qt.TextFormat.PlainText)
        self.confirmation_text.setWordWrap(True)
        self.confirmation_text.setFixedWidth(text_width)
        self.confirmation_text.setFocusPolicy(Qt.StrongFocus)
        self.confirmation_text.hide()
        layout.addWidget(self.confirmation_text)
        label = QLabel("Destination")
        destination_row = QHBoxLayout()
        destination_row.addWidget(label)
        self.destinations = QComboBox()
        self.destinations.setAccessibleName("Destination")
        self.destinations.setAccessibleDescription("Removable drive or browsed folder for this copy.")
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
        self.status.setFixedWidth(text_width)
        self.status_bar.addPermanentWidget(self.status, 1)
        layout.addWidget(self.status_bar)

        buttons = QHBoxLayout()
        self.send_button = QPushButton("Send")
        self.close_button = QPushButton("Close")
        button_style = build_accessible_button_style(self._control_height)
        for button, name in (
            (self.browse_button, "Browse"),
            (self.refresh_button, "Refresh"),
            (self.send_button, "Send"),
            (self.close_button, "Close"),
        ):
            button.setAccessibleName(name)
            button.setStyleSheet(button_style)
            button.setAutoDefault(False)
            button.setDefault(False)
        apply_visual_tooltip_map({
            self.browse_button: ("Choose a folder", "Choose a folder, starting at the selected drive."),
            self.refresh_button: ("Refresh the drive list", "Check for connected removable drives."),
            self.send_button: ("Review the transfer", "Check the book and destination before copying."),
        })
        self.close_button.setAccessibleDescription("Close Send Book to Player.")
        buttons.addWidget(self.browse_button)
        buttons.addWidget(self.refresh_button)
        buttons.addStretch()
        buttons.addWidget(self.send_button)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)

        self.browse_button.clicked.connect(self._browse)
        self.refresh_button.clicked.connect(self._retry_saved if self._saved_only else self._refresh)
        self.destinations.currentIndexChanged.connect(self._selection_changed)
        self.send_button.clicked.connect(self._send)
        self.close_button.clicked.connect(self.reject)
        self._status_shortcut = QShortcut(QKeySequence("Alt+/"), self)
        self._status_shortcut.activated.connect(self._read_status)
        self._f1_shortcut = QShortcut(QKeySequence("F1"), self)
        self._f1_shortcut.activated.connect(self._show_shortcuts)
        self._help_shortcut = install_shift_f1_help(self)
        self.setTabOrder(self.destinations, self.browse_button)
        self.setTabOrder(self.browse_button, self.refresh_button)
        self.setTabOrder(self.refresh_button, self.send_button)
        self.setTabOrder(self.send_button, self.close_button)
        self._refresh(preselect_default=True)
        if self._saved_only:
            for control in (title_label, label, self.destinations, self.browse_button, self.send_button, self.close_button):
                control.hide()
            self.setAccessibleDescription("")
        if self._saved_only and self.destinations.currentData() is not None:
            self._direct = True
            # Open on the finished confirmation, like Delete. A visible
            # preflight and a second focus event announce the owner in between.
            self._announce_focus_on_show = False
            self.refresh_button.hide()
            try:
                self._copy(self._prepare_plan(self.destinations.currentData()))
            except (OSError, ValueError) as error:
                self.opening_error = error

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
        if self._pending_plan is not None:
            QTimer.singleShot(0, self._focus_opening_confirmation)
        elif not self._direct:
            target = self.refresh_button if self.refresh_button.text() == "Retry" else self.destinations
            QTimer.singleShot(0, target.setFocus)

    def _focus_opening_confirmation(self) -> None:
        if not self.isVisible() or self._pending_plan is None:
            return
        target = self.close_button if self._pending_plan.existing_book is not None else self.send_button
        if not target.hasFocus():
            self.activateWindow()
            target.setFocus(Qt.FocusReason.OtherFocusReason)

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
        if self._pending_plan is not None:
            descriptions["send_button"] = (
                "Choose Yes to replace the existing copy"
                if self._pending_plan.existing_book is not None else "Transfer the book"
            )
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
                ("Escape", "Ask to cancel an active transfer or close the dialog"),
                ("Alt+/", "Read current status and progress"),
                ("Shift+F1", "Show Send help"),
            ],
        )

    def _read_status(self) -> None:
        text = self.confirmation_text.text() if self._pending_plan else self.status.text()
        if self.progress.isVisible() and self.progress.value() < 100:
            text = f"{text} {self.progress.value()} percent copied."
        read_status_bar_message(self.status_bar, announce_text=text, update_visible=False)

    def _status(self, text: str, *, read: bool = False) -> None:
        self.status.setText(text)
        self.status.setFixedHeight(self.status.heightForWidth(self.status.width()))
        announce_status_message(
            self.status_bar, text, move_focus=read and self.isVisible(), update_visible=False,
        )

    def _refresh(self, *, preselect_default: bool = False) -> None:
        self.destinations.clear()
        self.destinations.addItem("Select a destination")
        if self._profile is PlayerProfile.ANDROID_USB:
            self._refresh_android()
            return
        try:
            volumes = discover_removable_volumes()
        except OSError:
            volumes = ()
        for volume in volumes:
            self.destinations.addItem(volume.display_name, (volume.root, volume.serial, volume.root))

        choose = "Choose a drive or use Browse." if self._allow_browse else "Choose the destination drive."
        resolved = resolve_saved_destination(self._player, volumes) if self._player else None
        needs_retry = self._player is not None and resolved is None
        refresh_label = "Retry" if needs_retry else "Refresh"
        self.refresh_button.setText(refresh_label)
        self.refresh_button.setAccessibleName(refresh_label)
        self.refresh_button.setAccessibleDescription("Check for connected removable drives.")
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
                self._status(choose)
        elif self._player is not None:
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
            message = f"The saved destination is unavailable. {instruction} Then choose Retry."
            if self._saved_only:
                message = f"{message} Press Escape to cancel."
            elif volumes or self._allow_browse:
                message = f"{message} {choose}"
            self._status(message)
        else:
            self._status(
                "Choose a drive or use Browse." if volumes
                else "No writable removable drives found. Use Browse or Refresh."
            )
        self._selection_changed()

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
        instruction = f"Connect {self._player.name}, unlock it, and enable USB File Transfer."
        self.refresh_button.setText("Retry")
        self.refresh_button.setAccessibleName("Retry")
        self.refresh_button.setAccessibleDescription(instruction)
        self._status(f"{instruction} Then choose Retry. Press Escape to cancel.")

    def _retry_saved(self) -> None:
        if self._direct or self._task is not None:
            return
        self._refresh(preselect_default=True)
        selection = self.destinations.currentData()
        if selection is None:
            self._status(self.status.text(), read=True)
            return
        try:
            plan = self._prepare_plan(selection)
            self._direct = True
            self._copy(plan)
        except (OSError, ValueError) as error:
            self._direct = False
            self.refresh_button.setText("Retry")
            self.refresh_button.setAccessibleName("Retry")
            self._status(f"Could not prepare the transfer. {error} Press Escape to cancel.", read=True)
        else:
            self.refresh_button.hide()

    def _browse(self) -> None:
        if not self._allow_browse:
            return
        selected = self.destinations.currentData()
        start = str(selected[2]) if selected is not None else ""
        folder = QFileDialog.getExistingDirectory(self, "Choose a destination folder", start)
        if not folder:
            return
        try:
            path = Path(folder).resolve(strict=True)
            volume = volume_for_folder(path)
            if volume.read_only:
                raise PermissionError("The selected volume is read-only.")
        except OSError as error:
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
        ready = self._pending_plan is not None if self._direct else self.destinations.currentData() is not None
        self.send_button.setEnabled(not self._sent and self._task is None and ready)

    def _send(self) -> None:
        if self._direct:
            if self._pending_plan is not None:
                self._start_copy(self._pending_plan)
        elif not self._saved_only:
            self._prepare()

    def _ask(self, title: str, text: str, *, overwrite: bool) -> bool:
        yes = QMessageBox.StandardButton.Yes
        no = QMessageBox.StandardButton.No if overwrite else QMessageBox.StandardButton.Cancel
        action = "Yes" if overwrite else "Transfer"
        description = "Replace the existing copy." if overwrite else "Start transferring the book."
        return exec_styled_message_box(
            self, self._control_height, icon=QMessageBox.Icon.Question, title=title, text=text,
            scaler=self.scaler, window_icon=self.windowIcon(),
            buttons=yes | no,
            default_button=no if overwrite else yes,
            escape_only_button=None if overwrite else no,
            button_texts={yes: action},
            button_accessibility={yes: (action, description)},

        ) == QMessageBox.StandardButton.Yes

    def _prepare(self) -> None:
        selection = self.destinations.currentData()
        if self._sent or self._task is not None or selection is None:
            return
        folder, serial, _root = selection
        source, title, profile = self.source, self.title, self._profile

        def prepare(_cancelled, _progress):
            return prepare_transfer(source, folder, title, expected_volume_serial=serial, profile=profile)

        self.progress.hide()
        self._start("Checking the book and destination. Press Escape to cancel.", prepare)

    def _prepare_plan(self, selection: tuple[Path, int, Path] | PortableDevice) -> TransferPlan | AndroidTransferPlan:
        if isinstance(selection, PortableDevice):
            return prepare_android_transfer(self.source, self.title, selection)
        folder, serial, _root = selection
        return prepare_transfer(
            self.source, folder, self.title, expected_volume_serial=serial, profile=self._profile,
        )

    def _start(self, message: str, operation) -> None:
        task = self._task = _TransferTask(operation, self)
        self.raise_()
        self.activateWindow()
        self._status(message)
        self.status.setFocusPolicy(Qt.StrongFocus)
        self.status.setFocus()
        self.close_button.hide()
        for control in (self.destinations, self.browse_button, self.refresh_button, self.send_button):
            control.setEnabled(False)
        task.progress.connect(self._set_progress, Qt.ConnectionType.QueuedConnection)
        task.finished.connect(self._finished, Qt.ConnectionType.QueuedConnection)
        task.start()

    @Slot(int)
    def _set_progress(self, percent: int) -> None:
        self.progress.setValue(percent)

    def _copy(self, plan: TransferPlan | AndroidTransferPlan) -> None:
        if isinstance(plan, AndroidTransferPlan):
            self._confirm_copy(plan, plan.device.name, plan.create_shelf)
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
                raise DestinationUnavailable(message) from error
            self._status(message, read=True)
            return

        device_name = (
            plan.profile.player_name if plan.profile.named_player
            else volume.label.strip() or str(volume.root)
        )
        self._confirm_copy(plan, device_name, plan.destination_identity is None)

    def _confirm_copy(self, plan: TransferPlan | AndroidTransferPlan, device_name: str, create_shelf: bool) -> None:
        overwrite = plan.existing_book is not None
        self._device_name = device_name
        count = len(plan.tracks)
        unit = "file" if count == 1 else "files"
        lines = [self.title]
        if self.author:
            lines.append(f"By {self.author}")
        lines.extend([
            f"Device: {self._device_name}",
            f"{count:,} {unit}, {plan.total_bytes / 1_000_000:,.2f} MB.",
        ])
        text = "\n".join(lines)
        if overwrite:
            text += "\nYes replaces the existing copy. No keeps it."
        if isinstance(plan, AndroidTransferPlan):
            text += "\nFolder: Internal storage / Audiobooks."
            if create_shelf:
                text += "\nAbCS will create the Audiobooks folder when you transfer."
        elif create_shelf:
            text += "\nAbCS will create the Other Books folder when you transfer."
        text += "\nPress Escape to cancel."

        dialog_title = "Overwrite existing book?" if overwrite else "Confirm book transfer"
        if self._direct:
            self._pending_plan = plan
            self.setWindowTitle(dialog_title)
            self.setAccessibleName(dialog_title)
            action = "Yes" if overwrite else "Transfer"
            self.send_button.setText(action)
            self.send_button.setAccessibleName(action)
            self.send_button.setAccessibleDescription("Replace the existing copy." if overwrite else text)
            self.send_button.show()
            self._selection_changed()
            self.confirmation_text.setText(text)
            self.confirmation_text.setAccessibleName(text)
            self.confirmation_text.show()
            if overwrite:
                self.close_button.setText("No")
                self.close_button.setAccessibleName("No")
                self.close_button.setAccessibleDescription(text)
                self.close_button.show()
                self.close_button.setDefault(True)
            else:
                self.close_button.hide()
                self.send_button.setDefault(True)
            self.status_bar.hide()
            target = self.close_button if overwrite else self.send_button
            target.setFocus(Qt.FocusReason.OtherFocusReason)
        elif self._ask(dialog_title, text, overwrite=overwrite):
            self._start_copy(plan)
        else:
            self._status("Transfer canceled before copying.")

    def _start_copy(self, plan: TransferPlan | AndroidTransferPlan) -> None:
        overwrite = plan.existing_book is not None
        self._pending_plan = None
        if self._direct:
            self.confirmation_text.hide()
            self.status_bar.show()
            self.setWindowTitle("Send Book to Player")
            self.setAccessibleName(self.windowTitle())
            self.send_button.hide()
            self.send_button.setDefault(False)
            self.close_button.setDefault(False)
            self.close_button.setText("Close")
            self.close_button.setAccessibleName("Close")
            self.close_button.setAccessibleDescription("Close Send Book to Player.")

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
        self._start("Sending book. Press Escape to cancel.", copy)

    @Slot()
    def _finished(self) -> None:
        task = self._task
        if task is None or not task.isFinished() or self._confirming_cancel:
            return
        self._task = None
        self._sent = isinstance(task.result, Path) or isinstance(task.error, PublishedWithBackup)
        for control in (self.destinations, self.browse_button, self.refresh_button):
            control.setEnabled(not self._sent)
        self._selection_changed()
        self.close_button.show()
        self.raise_()
        self.activateWindow()
        focus_target = self.close_button if self._sent or self._direct else self.send_button
        focus_target.setFocus()
        self.status.setFocusPolicy(Qt.NoFocus)
        task.deleteLater()
        if self._sent:
            self.progress.setValue(100)
            self.progress.hide()
            message = f"Book transferred to {self._device_name}."
            if self._profile is PlayerProfile.ANDROID_USB:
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
            if isinstance(task.error, PublishedWithBackup):
                message += " AbCS could not finish cleaning up after the replacement."
            self._status(message, read=True)
        elif isinstance(task.error, TransferCancelled) or (task.cancelled.is_set() and task.error is None):
            self.progress.hide()
            self._status("Transfer canceled.", read=True)
        elif isinstance(task.error, MissingOtherBooksShelf):
            self.progress.hide()
            self._status("The selected media is missing the $VROtherBooks folder.")
            exec_styled_message_box(
                self, self._control_height, icon=QMessageBox.Icon.Warning,
                title=self._profile.player_name, text=str(task.error),
                scaler=self.scaler, window_icon=self.windowIcon(),
            )
        elif task.error is not None:
            self.progress.hide()
            message = (
                str(task.error) if isinstance(task.error, DestinationUnavailable)
                else f"Could not send the book. {task.error}"
            )
            self._status(message, read=True)
        elif isinstance(task.result, TransferPlan):
            self._copy(task.result)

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
                scaler=self.scaler, window_icon=self.windowIcon(),
            )
            if answer == QMessageBox.StandardButton.Yes:
                task.cancelled.set()
        finally:
            self._confirming_cancel = False
            task.resume()

        if task.isFinished():
            self._finished()
        else:
            self.status.setFocus()
            if task.cancelled.is_set():
                self._status("Canceling. Waiting for the transfer to stop…", read=True)


def show_send_book_dialog(
    source: Path, title: str, parent=None, *,
    author: str = "", preferences=PlayerPreferences(),
) -> None:
    """Run the dialog and restore focus to the control that opened it."""
    previous = QApplication.focusWidget()
    dialog = SendBookDialog(
        source, title, parent, author=author, preferences=preferences, confirm_saved_destination=True,
    )
    try:
        if dialog.opening_error is not None:
            warning_title = (
                dialog._profile.player_name
                if isinstance(dialog.opening_error, MissingOtherBooksShelf)
                else "Send Book to Player"
            )
            exec_styled_message_box(
                parent, dialog._control_height, icon=QMessageBox.Icon.Warning,
                title=warning_title, text=str(dialog.opening_error),
                scaler=dialog.scaler, window_icon=dialog.windowIcon(),
            )
        else:
            dialog.exec()
    finally:
        dialog.deleteLater()
        if previous is not None:
            previous.setFocus()


def send_saved_book(parent, book, collection_root: str) -> None:
    """Open Send using the saved record and the same import setting as Listen."""
    settings = app_settings()
    preferences = load_player_preferences(settings)
    if preferences.default is None:
        _report_send_error(
            parent,
            "You must select a player in Preferences > Audio Players. "
            "Choose Set up player and save Preferences.",
        )
        return
    if preferences.default.profile is PlayerProfile.ANDROID_USB and PlayerProfile.ANDROID_USB not in PlayerProfile.selectable():
        _report_send_error(parent, "Android USB transfer is available on Windows. Select a removable drive in Preferences > Audio Players.")
        return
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
        source, book.title or "", parent, author=book.author_name or "", preferences=preferences,
    )


def _report_send_error(parent, message: str) -> None:
    exec_styled_message_box(
        parent, parent.scaler.get_scaled_size(20),
        icon=QMessageBox.Icon.Warning, title="Send Book to Player", text=message,
    )
    parent.set_status(message, announce=True)
