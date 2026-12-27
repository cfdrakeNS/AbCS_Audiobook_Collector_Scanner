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
    exec_styled_message_box,
)
from src.core.library_root import IMPORT_DEFAULT_DIRECTORY_KEY
from src.core.player_preferences import PlayerPreferences, load_player_preferences, resolve_saved_destination
from src.core.player_transfer import (
    DestinationUnavailable,
    MissingStreamBookshelf,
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
        self._pending_plan: TransferPlan | None = None
        self._prepare_on_open = False
        self._player = preferences.default
        self._profile = self._player.profile if self._player is not None else PlayerProfile.FOLDER

        self.setWindowTitle("Send Book to Player")
        self.setAccessibleName("Send Book to Player")
        self.setAccessibleDescription("Copy a saved MP3 audiobook to a selected drive or folder.")
        self.setWindowIcon(get_app_icon())
        self.setModal(True)
        if self.scaler is not None:
            self.setMinimumWidth(self.scaler.get_scaled_size(520))

        layout = QVBoxLayout(self)
        title_label = QLabel(self.title, textFormat=Qt.TextFormat.PlainText)
        title_label.setWordWrap(True)
        layout.addWidget(title_label)
        self.confirmation_text = QLabel(textFormat=Qt.TextFormat.PlainText)
        self.confirmation_text.setWordWrap(True)
        self.confirmation_text.setFocusPolicy(Qt.StrongFocus)
        self.confirmation_text.hide()
        layout.addWidget(self.confirmation_text)
        label = QLabel("Destination")
        layout.addWidget(label)
        self.destinations = QComboBox()
        self.destinations.setAccessibleName("Destination")
        self.destinations.setAccessibleDescription("Removable drive or browsed folder for this copy.")
        self.destinations.setStyleSheet(build_accessible_combo_box_style(self._control_height))
        self.destinations.installEventFilter(self)
        label.setBuddy(self.destinations)
        layout.addWidget(self.destinations)

        actions = QHBoxLayout()
        self.browse_button = QPushButton("Browse…")
        self.refresh_button = QPushButton("Refresh")
        actions.addWidget(self.browse_button)
        actions.addWidget(self.refresh_button)
        layout.addLayout(actions)

        self.progress = QProgressBar()
        self.progress.setAccessibleName("Book copy progress")
        self.progress.setAccessibleDescription("Percentage of audiobook data copied.")
        self.progress.hide()
        layout.addWidget(self.progress)
        self.status_bar = QStatusBar()
        self.status_bar.setSizeGripEnabled(False)
        configure_status_bar_accessibility(self.status_bar)
        self.status = QLabel(textFormat=Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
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
        buttons.addStretch()
        buttons.addWidget(self.send_button)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)

        self.browse_button.clicked.connect(self._browse)
        self.refresh_button.clicked.connect(self._refresh)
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
        if confirm_saved_destination and self.destinations.currentData() is not None:
            self._direct = True
            self._prepare_on_open = True
            self.setWindowTitle("Confirm book transfer")
            self.setAccessibleName(self.windowTitle())
            self.setAccessibleDescription("Review the transfer details. Press Escape to cancel.")
            for control in (title_label, label, self.destinations, self.browse_button, self.refresh_button):
                control.hide()
            self.send_button.hide()
            self._status("Checking the book and destination.")

        actions = {"send_button": self.send_button.click}
        if not self._direct:
            actions.update({
                "destinations": self.destinations.setFocus,
                "browse_button": self.browse_button.click,
                "refresh_button": self.refresh_button.click,
            })
        get_shortcut_manager().register_alt_shortcuts(self, ShortcutContext.SEND_BOOK_DIALOG, actions)

    def showEvent(self, event):
        super().showEvent(event)
        if self._prepare_on_open:
            self._prepare_on_open = False
            QTimer.singleShot(0, self._prepare)
        elif not self._direct:
            QTimer.singleShot(0, self.destinations.setFocus)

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
        if self._direct:
            rows = [("Alt+S", "Transfer the book")]
        else:
            shortcuts = shortcuts_for_context(ShortcutContext.SEND_BOOK_DIALOG)
            rows = [(f"Alt+{key}", description) for key, (description, _) in shortcuts.items()]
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
        announce_status_message(
            self.status_bar, text, move_focus=read and self.isVisible(), update_visible=False,
        )

    def _refresh(self, *, preselect_default: bool = False) -> None:
        self.destinations.clear()
        self.destinations.addItem("Select a destination")
        try:
            volumes = discover_removable_volumes()
        except OSError:
            volumes = ()
        for volume in volumes:
            self.destinations.addItem(volume.display_name, (volume.root, volume.serial, volume.root))

        resolved = resolve_saved_destination(self._player, volumes) if self._player else None
        if resolved is not None:
            folder, volume = resolved
            row = self.destinations.count()
            self.destinations.addItem(
                f"{self._player.name} ({folder})", (folder, volume.serial, volume.root)
            )
            if preselect_default:
                self.destinations.setCurrentIndex(row)
                self._status("Saved destination selected. Review the current folder before sending.")
            else:
                self._status("Choose a drive or use Browse.")
        elif self._player is not None:
            self._status("The saved destination is unavailable. Choose a drive or use Browse.")
        else:
            self._status(
                "Choose a drive or use Browse." if volumes
                else "No writable removable drives found. Use Browse or Refresh."
            )
        self._selection_changed()

    def _browse(self) -> None:
        selected = self.destinations.currentData()
        start = str(selected[2]) if selected is not None else ""
        title = (
            "Choose the Stream 3 SD card root"
            if self._profile is PlayerProfile.STREAM_3_SD
            else "Choose a destination folder"
        )
        folder = QFileDialog.getExistingDirectory(self, title, start)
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
        else:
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
            default_button=no,
            escape_only_button=None if overwrite else no,
            button_texts={yes: action},
            button_accessibility={yes: (action, description)},

        ) == QMessageBox.StandardButton.Yes

    def _prepare(self) -> None:
        selection = self.destinations.currentData()
        if self._sent or self._task is not None or selection is None:
            return
        folder, serial, _root = selection
        source, title = self.source, self.title
        profile = self._profile

        def prepare(_cancelled, _progress):
            return prepare_transfer(
                source, folder, title,
                expected_volume_serial=serial, profile=profile,
            )

        self.progress.hide()
        self._start("Checking the book and destination. Press Escape to cancel.", prepare)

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

    def _copy(self, plan: TransferPlan) -> None:
        try:
            volume = volume_for_folder(plan.destination)
            if volume.serial != plan.destination_identity[2]:
                raise OSError("The destination changed. Select it again before sending.")
        except OSError:
            self._status(
                "The selected destination is unavailable or has changed. Reconnect the drive if "
                "you removed it, then refresh and select the destination again.",
                read=True,
            )
            return

        overwrite = plan.existing_book is not None
        self._device_name = (
            plan.profile.value if plan.profile is not PlayerProfile.FOLDER
            else volume.label.strip() or str(volume.root)
        )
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
        text += "\nPress Escape to cancel."

        dialog_title = "Overwrite existing book?" if overwrite else "Confirm book transfer"
        if self._direct:
            self._pending_plan = plan
            self.setWindowTitle(dialog_title)
            self.setAccessibleName(dialog_title)
            action = "Yes" if overwrite else "Transfer"
            self.send_button.setText(action)
            self.send_button.setAccessibleName(action)
            self.send_button.setAccessibleDescription(
                "Replace the existing copy." if overwrite else "Start transferring the book."
            )
            self.send_button.show()
            self._selection_changed()
            self.confirmation_text.setText(text)
            self.confirmation_text.setAccessibleName(text)
            self.confirmation_text.show()
            if overwrite:
                self.close_button.setText("No")
                self.close_button.setAccessibleName("No")
                self.close_button.setAccessibleDescription("Keep the existing copy.")
                self.close_button.show()
                self.close_button.setDefault(True)
            else:
                self.close_button.hide()
            self.confirmation_text.setFocus()
            self.status_bar.hide()
        elif self._ask(dialog_title, text, overwrite=overwrite):
            self._start_copy(plan)
        else:
            self._status("Transfer canceled before copying.")

    def _start_copy(self, plan: TransferPlan) -> None:
        overwrite = plan.existing_book is not None
        self._pending_plan = None
        if self._direct:
            self.confirmation_text.hide()
            self.status_bar.show()
            self.setWindowTitle("Send Book to Player")
            self.setAccessibleName(self.windowTitle())
            self.send_button.hide()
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
            message = f"Book transferred to {self._device_name}."
            if self._profile is PlayerProfile.STREAM_3_SD:
                message += " Safely eject the SD card, insert it in your player, and open Other Books."
            else:
                message += " Safely eject removable media before removing it."
            if isinstance(task.error, PublishedWithBackup):
                message += f" If the previous copy is still at {task.error.backup}, you can remove it."
            self._status(message, read=True)
        elif isinstance(task.error, TransferCancelled) or (task.cancelled.is_set() and task.error is None):
            self.progress.hide()
            self._status("Transfer canceled.", read=True)
        elif isinstance(task.error, MissingStreamBookshelf):
            self.progress.hide()
            self._status("The selected card is missing the $VROtherBooks folder.")
            exec_styled_message_box(
                self, self._control_height, icon=QMessageBox.Icon.Warning,
                title="Victor Reader Stream 3", text=str(task.error),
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
            "Choose a player from the list and save Preferences.",
        )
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
