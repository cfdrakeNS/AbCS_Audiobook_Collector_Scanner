"""
Book Details Window
Form for viewing and editing individual book information.
"""

import re
from src.database import (
    DatabaseManager,
    Book,
    BookQueries,
    AuthorQueries,
    SeriesQueries,
    GenreQueries,
    CollectionQueries,
)
from src.accessibility.icon_helper import apply_decorative_action_icon
from src.accessibility.theme_manager import ThemeManager, get_theme_manager
from src.accessibility.scaling import UIScaler
from src.accessibility.style_helpers import (
    apply_status_bar_tooltip,
    apply_visual_tooltip_map,
    build_accessible_button_style,
    build_accessible_message_box_style,
    build_card_panel_style,
    build_modern_button_style,
    FullDayNumberCalendar,
    exec_styled_message_box,
    MESSAGE_BOX_DELETE_CONFIRM_ICONS,
    MESSAGE_BOX_UNSAVED_TWO_ICONS,
)
from src.accessibility.accessible_events import (
    announce_status_message,
    announce_dialog_closed,
    configure_status_bar_accessibility,
    read_status_bar_message,
)
from src.accessibility.key_filters import blocks_plain_combo_arrow, is_unmapped_alt_letter
from src.utils.settings_helpers import app_settings
from src.accessibility.masked_date_fields import (
    MaskedDateEdit,
    MaskedYearEdit,
    NULL_READ_QDATE,
    apply_preferred_year_spin_range,
    classic_date_is_blank,
    configure_clearable_classic_date_edit,
    configure_no_future_date_edit,
    make_year_field,
    set_classic_date_blank,
    use_masked_date_fields,
    validate_date_edit,
    validate_year_spin,
)
from src.accessibility.date_combo_fields import make_date_combo_fields
from src.accessibility.read_only_text import (
    PlotLineList,
    _PLOT_LINE_WIDTH,
    canonicalize_plot_comments,
    set_navigable_plain_text,
)
import getpass
import threading

from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLineEdit,
    QComboBox,
    QTextEdit,
    QStackedWidget,
    QPushButton,
    QLabel,
    QCheckBox,
    QDateEdit,
    QSpinBox,
    QMessageBox,
    QWidget,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
    QApplication,
    QStatusBar,
    QSizePolicy,
    QStackedWidget,
    QFileDialog,
    QScrollArea,
    QFrame,
)
from PySide6.QtCore import Qt, QDate, QEvent, QTimer, QObject, QRegularExpression, QSize, Signal, QRect
from PySide6.QtGui import (
    QAccessible,
    QAccessibleEvent,
    QTextCursor,
    QShortcut,
    QKeySequence,
    QFontMetrics,
    QPixmap,
    QRegularExpressionValidator,
)
from datetime import datetime
from typing import List, Dict, Any
from src.core.player_volumes import SEND_SUPPORTED
from src.ui.accessible_dialog import AccessibleDialog

class SingleLineDateEdit(QDateEdit):
    """Date field whose size stays one line. The popup calendar does not stretch the row."""

    altStepped = Signal()

    def minimumSizeHint(self):
        line = self.fontMetrics().height() + 10
        hint = super().minimumSizeHint()
        return QSize(max(hint.width(), 120), line)

    def sizeHint(self):
        return self.minimumSizeHint()

    def showEvent(self, event):
        super().showEvent(event)
        line = self.lineEdit()
        if line is not None:
            line.removeEventFilter(self)
            line.installEventFilter(self)

    def _alt_step_key(self, event):
        return (
            event.type() in (QEvent.KeyPress, QEvent.ShortcutOverride)
            and event.key() in (Qt.Key_Up, Qt.Key_Down)
            and bool(event.modifiers() & Qt.AltModifier)
        )

    def step_off_blank_to_today(self) -> bool:
        """From the blank (minimum) value, Up or Down goes to today, not 1752."""
        if self.isReadOnly() or self.date() != self.minimumDate():
            return False
        self.setDate(min(QDate.currentDate(), self.maximumDate()))
        line = self.lineEdit()
        if line is not None:
            line.deselect()
        return True

    def _step_from_alt(self, event):
        if self.step_off_blank_to_today():
            self.altStepped.emit()
            return
        step = 1 if event.key() == Qt.Key_Up else -1
        if self.currentSection() == QDateEdit.Section.NoSection:
            self.setCurrentSection(QDateEdit.Section.YearSection)
        self.blockSignals(True)
        self.stepBy(step)
        self.blockSignals(False)
        line = self.lineEdit()
        if line is not None:
            line.deselect()
        self.altStepped.emit()

    def focusNextPrevChild(self, next):
        """Tab leaves the field. It does not highlight the next date part."""
        return QWidget.focusNextPrevChild(self, next)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            QWidget.focusNextPrevChild(self, event.key() == Qt.Key_Tab)
            return True
        if self._alt_step_key(event):
            if event.type() == QEvent.KeyPress:
                self._step_from_alt(event)
            return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Up, Qt.Key_Down) and event.modifiers() & Qt.AltModifier:
            self._step_from_alt(event)
            event.accept()
            return
        super().keyPressEvent(event)


class BookDetailsWindow(AccessibleDialog):
    # List of allowed Alt+key shortcuts for Book Details
    ALLOWED_ALT_KEYS = {
        "N",
        "D",
        "S",
        "W",
        "T",
        "A",
        "P",
        "Y",
        "M",
        "R",
        "E",
        "G",
        "C",
        "K",
        "H",
        "B",
        "/",
        "F1",
    }

    def set_status(self, message: str, announce: bool = False):
        """Set status bar message with optional screen reader announcement. No Alt+key shortcut hints."""
        self._default_status_message = message
        announce_status_message(self.status_bar, message, move_focus=announce)

    def on_read_status_bar(self, *, announce_text: str | None = None):
        """Read current status bar message (Alt+/)."""
        fallback = announce_text or self._idle_status_message()
        read_status_bar_message(
            self.status_bar,
            fallback=fallback,
            announce_text=announce_text,
        )

    def on_cancel_edit(self):
        """
        Handle Cancel (Escape) action: show save dialog if dirty, then close.
        Restores combo focus if Escape pressed while a combo is focused.
        """
        focused_widget = self.focusWidget()
        combo_to_restore = None
        if isinstance(focused_widget, QComboBox):
            combo_to_restore = focused_widget
        elif hasattr(focused_widget, "parentWidget") and isinstance(
            focused_widget.parentWidget(), QComboBox
        ):
            combo_to_restore = focused_widget.parentWidget()

        if self._dirty:
            from src.accessibility.icon_helper import get_app_icon

            book_title = getattr(self, "title_edit", None)
            book_author = getattr(self, "author_combo", None)
            title_val = book_title.text().strip() if book_title else "(Untitled)"
            author_val = (
                book_author.currentText().strip() if book_author else "(Unknown author)"
            )
            msg_text = (
                f"You have unsaved changes for '{title_val}' by {author_val}.\n\n"
                "Yes = Save and close\n"
                "No = Continue editing\n\n"
                "Press Escape to cancel. That discards the changes and closes."
            )
            saved_id = getattr(self, "_read_date_saved_book_id", None)
            if saved_id is not None and saved_id == getattr(self.book, "book_id", None):
                msg_text += "\n\nThe read date you confirmed is already saved and stays."
            reply = exec_styled_message_box(
                self,
                self.scaler.get_scaled_size(20),
                icon=QMessageBox.Question,
                title="Unsaved Changes",
                text=msg_text,
                buttons=QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
                default_button=QMessageBox.No,
                button_texts={
                    QMessageBox.Yes: "&Yes",
                    QMessageBox.No: "&No",
                },
                # Cancel is hidden. Escape answers it and discards. Without it,
                # Escape would answer No and keep editing.
                escape_only_button=QMessageBox.Cancel,
                window_icon=get_app_icon(),
                button_icon_roles=MESSAGE_BOX_UNSAVED_TWO_ICONS,
            )

            if reply == QMessageBox.Yes:
                # Save and close
                self.on_save()
                if self._dirty:
                    return
                announce_dialog_closed(self)
                self.reject()
            elif reply == QMessageBox.No:
                # Continue editing
                target = combo_to_restore or self._last_dirty_focus_target()
                QTimer.singleShot(0, lambda w=target: self._focus_after_prompt(w))
                return
            else:  # Cancel - discard unsaved changes and close
                self._revert_changes()
                self.set_status("Changes discarded.", announce=True)
                announce_dialog_closed(self)
                self.reject()
        else:
            # Read date stays editable in view mode and saves on its own.
            # Escape does not mark the form dirty, so confirm it before closing.
            self._hide_read_date_calendar()
            if not self._commit_read_date_before_navigation():
                return
            announce_dialog_closed(self)
            self.reject()
        if combo_to_restore:
            QTimer.singleShot(0, combo_to_restore.setFocus)

    @staticmethod
    def _normalize_time_text(raw_text: str) -> str:
        """Normalize time text to HH:MM from HHMM or HH:MM input."""
        digits = "".join(ch for ch in (raw_text or "") if ch.isdigit())
        if len(digits) != 4:
            return ""
        hours = int(digits[:2])
        minutes = int(digits[2:])
        if minutes > 59:
            return ""
        return f"{hours:02d}:{minutes:02d}"

    def _normalize_time_on_focus_out(self):
        """Normalize time field quietly when focus leaves the control."""
        normalized = self._normalize_time_text(self.time_edit.text())
        if normalized and normalized != self.time_edit.text():
            self.time_edit.setText(normalized)

    @staticmethod
    def _to_proper_case(text: str) -> str:
        value = text.strip().lower()
        if not value:
            return ""
        # Capitalize after space, hyphen, or apostrophe

        def capitalize_match(match):
            return match.group(1) + match.group(2).upper()

        # First, capitalize after space, hyphen, or apostrophe
        value = re.sub(r"(^|[\s\-'])([a-z])", capitalize_match, value)
        # Then, capitalize after apostrophe (for O'Connor)
        value = re.sub(
            r"(\bO')([a-z])", lambda m: m.group(1) + m.group(2).upper(), value
        )
        return value

    @staticmethod
    def _is_proper_case_enabled() -> bool:
        from src.utils.settings_helpers import is_proper_case_enabled

        return is_proper_case_enabled()

    @classmethod
    def _normalize_name_field(cls, text: str) -> str:
        value = text.strip()
        if not value:
            return ""
        if cls._is_proper_case_enabled():
            return cls._to_proper_case(value)
        return value

    def __init__(
        self,
        db: DatabaseManager,
        scaler: UIScaler,
        book: Book = None,
        sort_order: str = "Title",
        filter_summary: str = "",
        books_list: list = None,
        current_index: int = 0,
        theme_manager: ThemeManager = None,
        parent=None,
        current_collection_id=None,
        keep_edit_mode: bool = False,
    ):
        """
        Initialize book details window.

        Args:
            db: Database manager
            scaler: UI scaler
            book: Book to edit (None for new book)
            sort_order: Current sort order from main window (legacy fallback)
            filter_summary: Active filters and sort (same text as main window summary)
            books_list: List of Book objects for Prev/Next navigation
            current_index: Index of current book in books_list
            theme_manager: Theme manager for styling
            parent: Parent widget
            current_collection_id: Current collection ID (if provided and new book)
            keep_edit_mode: Stay in edit mode (Save shown) after paging and saving
        """
        # Initialize book details window
        super().__init__(parent)
        from src.accessibility.icon_helper import get_app_icon

        self.setWindowIcon(get_app_icon())
        self.setWindowModality(Qt.ApplicationModal)
        self._geometry_positioned = False

        self.db = db
        self.scaler = scaler
        self.theme_manager = theme_manager or get_theme_manager(
            QApplication.instance()
        )
        self.book = book or Book()
        self.is_new = book is None
        self.sort_order = sort_order
        self.filter_summary = (filter_summary or "").strip()
        self._dirty = False  # bd#6: Track if form has unsaved changes
        self._data_was_changed = False  # True after save/delete/web apply; gates list refresh
        self._books_touched_in_session: set[int] = set()
        self._combos_loaded = False
        self._in_edit_mode = False  # Track whether Book Details is currently in edit mode
        self._keep_edit_mode = bool(keep_edit_mode)
        # Read date and Want to read are not on the Check Book Locations screen.
        if self._keep_edit_mode:
            self.ALLOWED_ALT_KEYS = self.ALLOWED_ALT_KEYS - {"R", "K"}
        self._first_dirty_widget = None  # Track first field that changed
        self._last_dirty_widget = None
        self._pending_dirty_widgets = set()
        self._default_status_message = "Ready"
        self._preview_source_cache_key = None
        self._preview_source_cache = None
        self._cover_cache_key = None
        self._cover_cache_data = None
        self._cover_read = None
        self._cover_poll_timer = QTimer(self)
        self._cover_poll_timer.setInterval(50)
        self._cover_poll_timer.timeout.connect(self._poll_cover_read)

        # Track original combo values for focusOut change detection
        self._original_author = ""
        self._original_series = ""
        self._original_genre = ""

        # bd#4: Store book list for Prev/Next navigation
        self.books_list = books_list or []
        self.current_index = current_index

        # Store current collection id for new book defaulting
        self.current_collection_id = current_collection_id

        # Query objects
        self.book_queries = BookQueries(db)
        self.author_queries = AuthorQueries(db)
        self.series_queries = SeriesQueries(db)
        self.genre_queries = GenreQueries(db)
        self.collection_queries = CollectionQueries(db)

        # Setup UI
        self.setup_ui()
        self.apply_visual_tooltips()
        self.apply_control_styles()  # bd#1: Uniform control heights
        self.disable_hover_highlight()
        self.install_focus_filters()  # bd#2: Prevent text auto-select on focus

        # PHASE 2 OPTIMIZATION: View/Edit mode - skip combo loading for existing books
        # New books: load combos immediately (user will edit)
        # Existing books: show labels, load combos on demand via Edit button
        if self.is_new:
            # New book: load combos and show them immediately
            self.load_combos()
            self._hide_view_labels()
        else:
            # Existing book: view mode - hide combos, show labels (fast!)
            self._show_view_labels()
            if self._keep_edit_mode:
                # Check Book Locations reuses this window in edit mode. Loading
                # as view first rebuilt the plot list and scanned the folder.
                self._in_edit_mode = True

        # Load book data (view mode uses labels, edit mode uses combos)
        if not self.is_new:
            self.load_book_data()
        else:
            self._reset_new_fields()

        # bd#6: Setup dirty tracking and initial save button visibility
        self._setup_dirty_tracking()
        self._update_save_button_visibility()

        # Window settings (title bar only; no accessible name/description noise for SR)
        title = "New Book" if self.is_new else "Book Details"
        self.setWindowTitle(title)
        self.setAccessibleName("")
        self.setAccessibleDescription("")
        self._apply_initial_window_size()
        self._show_idle_status(announce=False)
        QTimer.singleShot(0, self.title_edit.setFocus)

    def showEvent(self, event):
        """Ensure this dialog remains the active foreground window."""
        super().showEvent(event)
        self._sync_form_scroll_to_content()
        self._clamp_window_to_screen()
        self._fit_plot_line_width()
        if not self._geometry_positioned:
            frame = self.frameGeometry()
            frame.moveCenter(self._available_screen_rect().center())
            self.move(frame.topLeft())
            self._geometry_positioned = True
        QTimer.singleShot(0, self._ensure_foreground_window)

    def _ensure_foreground_window(self):
        """Raise and activate the dialog for reliable screen-reader title reading."""
        self.raise_()
        self.activateWindow()
        current_focus = self.focusWidget()
        if current_focus is None:
            self.title_edit.setFocus(Qt.TabFocusReason)

    def install_focus_filters(self):
        """
        bd#2: Install event filters on editable fields to prevent auto-select on focus.

        When a QLineEdit or editable QComboBox gains focus via Tab or Alt+key,
        Qt automatically selects all text. This is dangerous for blind/low-vision
        users because any keystroke would replace the content.

        We intercept FocusIn events and deselect text after Qt finishes its
        default focus handling.
        """
        # Find ALL QLineEdit widgets in the dialog (including those inside combos/spinboxes)
        for widget in self.findChildren(QLineEdit):
            widget.installEventFilter(self)

        # Also filter plot editor
        for widget in self.findChildren(QTextEdit):
            widget.installEventFilter(self)

        # Filter QComboBox and QSpinBox - they select text AFTER their internal lineEdit gets focus
        for widget in self.findChildren(QComboBox):
            widget.installEventFilter(self)

        for widget in self.findChildren(QSpinBox):
            widget.installEventFilter(self)

        for widget in self.findChildren(QDateEdit):
            widget.installEventFilter(self)

        # Filter QPushButton for Enter key handling when focused
        for widget in self.findChildren(QPushButton):
            widget.installEventFilter(self)

    def eventFilter(self, source, event):
        """
        Event filter to handle focus events on form fields.

        bd#2: When a field gains focus, we deselect text so the user doesn't
        accidentally overwrite existing content by pressing a key.
        """
        if (
            hasattr(self, "read_date")
            and not getattr(self, "_read_date_is_masked", False)
            and source is self.read_date.calendarWidget()
            and event.type() == QEvent.Hide
        ):
            return False
        if event.type() == QEvent.KeyPress and event.key() in (
            Qt.Key_Tab,
            Qt.Key_Backtab,
        ):
            forward = event.key() == Qt.Key_Tab and not (
                event.modifiers() & Qt.ShiftModifier
            )
            if self._route_tab_focus(forward, source):
                return True
        if source is getattr(self, "format_combo", None) and not getattr(
            self, "_in_edit_mode", False
        ):
            if event.type() in (
                QEvent.Wheel,
                QEvent.MouseButtonPress,
                QEvent.MouseButtonDblClick,
            ):
                return True
            if event.type() == QEvent.KeyPress and event.key() in (
                Qt.Key_Up,
                Qt.Key_Down,
                Qt.Key_Space,
                Qt.Key_F4,
            ):
                return True

        if event.type() == QEvent.KeyPress and event.key() in (
            Qt.Key_PageUp,
            Qt.Key_PageDown,
        ):
            # Format, Year, and Read date treat Page Up/Down as value changes.
            # On this window those keys mean previous or next book.
            year_line = self.year_spin.lineEdit() if hasattr(self, "year_spin") else None
            if source in (
                getattr(self, "format_combo", None),
                getattr(self, "year_spin", None),
                year_line,
            ) or source in self._read_date_widgets():
                if event.key() == Qt.Key_PageUp:
                    self.on_prev()
                else:
                    self.on_next()
                return True

        if event.type() == QEvent.KeyPress:
            key = event.key()
            modifiers = event.modifiers()

            # Handle Enter key on focused buttons
            if key == Qt.Key_Return or key == Qt.Key_Enter:
                if isinstance(source, QPushButton) and source.hasFocus():
                    source.click()
                    return True

            # Block unused Alt+letter keys everywhere
            if is_unmapped_alt_letter(event, self.ALLOWED_ALT_KEYS):
                QApplication.beep()
                return True

        if event.type() == QEvent.FocusIn:
            # Schedule deselection AFTER Qt finishes its default focus handling
            # QTimer.singleShot(0, ...) runs on the next event loop iteration
            # Use default argument (w=source) to capture the widget value NOW,
            # not when the lambda executes later
            if isinstance(source, QLineEdit):
                QTimer.singleShot(0, lambda w=source: w.deselect())
                if (
                    hasattr(self, "read_date")
                    and not getattr(self, "_read_date_is_masked", False)
                    and source is self.read_date.lineEdit()
                ):
                    QTimer.singleShot(
                        0, lambda: self._clear_date_section_highlight(self.read_date)
                    )
            elif isinstance(source, QTextEdit):
                if source is not self.comments_edit:
                    QTimer.singleShot(0, lambda w=source: w.moveCursor(QTextCursor.Start))
            elif isinstance(source, QComboBox):
                # QComboBox selects text in its internal lineEdit - deselect it
                if source.lineEdit():
                    QTimer.singleShot(
                        0,
                        lambda w=source: (
                            w.lineEdit().deselect() if w.lineEdit() else None
                        ),
                    )
            elif isinstance(source, QSpinBox):
                # QSpinBox also has an internal lineEdit
                QTimer.singleShot(0, lambda w=source: w.lineEdit().deselect())
            elif isinstance(source, QDateEdit):
                QTimer.singleShot(0, lambda w=source: self._clear_date_section_highlight(w))

        if event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Up, Qt.Key_Down):
            if not getattr(self, "_year_is_masked", False):
                year_line = self.year_spin.lineEdit() if hasattr(self, "year_spin") else None
                if source is getattr(self, "year_spin", None) or source is year_line:
                    handled = self._step_year_past_range_edge(event.key() == Qt.Key_Up)
                    QTimer.singleShot(0, self._finish_year_step)
                    if handled:
                        return True
            if not getattr(self, "_read_date_is_masked", False):
                date_line = self.read_date.lineEdit() if hasattr(self, "read_date") else None
                if source is getattr(self, "read_date", None) or source is date_line:
                    if event.modifiers() & Qt.AltModifier:
                        self.read_date._step_from_alt(event)
                        return True
                    if self.read_date.step_off_blank_to_today():
                        QTimer.singleShot(0, self._finish_read_date_step)
                        return True
                    QTimer.singleShot(0, self._finish_read_date_step)

        # Check for FocusOut on relevant fields to sanitize input silently
        # Only sanitize if field has been modified (is dirty) - prevents unwanted prompts for save
        if event.type() == QEvent.FocusOut:
            if source in self._read_date_widgets():
                QTimer.singleShot(0, self._commit_read_date_if_focus_left)
            year_line = None
            if hasattr(self, "year_spin") and hasattr(self.year_spin, "lineEdit"):
                year_line = self.year_spin.lineEdit()
            if source is getattr(self, "year_spin", None) or source is year_line:
                QTimer.singleShot(0, self._validate_year_on_focus_out)
            from src.core.validator import ImportValidator

            validator = ImportValidator()
            dirty_widget = self._resolve_dirty_source(source)
            is_dirty = dirty_widget is not None

            # Title - only sanitize if dirty
            if source == self.title_edit and is_dirty:
                val = self.title_edit.text()
                temp = {"title": val}
                validator.sanitize_metadata(temp)
                if temp["title"] != val:
                    self.title_edit.setText(temp["title"])
            # Author - only sanitize if dirty
            elif source == self.author_combo and is_dirty:
                val = self.author_combo.currentText()
                temp = {"author": val}
                validator.sanitize_metadata(temp)
                if temp["author"] != val:
                    self.author_combo.setEditText(temp["author"])
                self._check_combo_change(
                    "Author",
                    self.author_combo,
                    self._original_author,
                    self.author_queries,
                )
            # Series - only sanitize if dirty
            elif source == self.series_combo and is_dirty:
                val = self.series_combo.currentText()
                temp = {"series": val}
                validator.sanitize_metadata(temp)
                if temp["series"] != val:
                    self.series_combo.setEditText(temp["series"])
                self._check_combo_change(
                    "Series",
                    self.series_combo,
                    self._original_series,
                    self.series_queries,
                )
            # Genre - only sanitize if dirty
            elif source == self.genre_combo and is_dirty:
                val = self.genre_combo.currentText()
                temp = {"genre": val}
                validator.sanitize_metadata(temp)
                if temp["genre"] != val:
                    self.genre_combo.setEditText(temp["genre"])
                self._check_combo_change(
                    "Genre", self.genre_combo, self._original_genre, self.genre_queries
                )
            # Reader - only sanitize if dirty
            elif source == self.reader_edit and is_dirty:
                val = self.reader_edit.text()
                temp = {"reader": val}
                validator.sanitize_metadata(temp)
                if temp["reader"] != val:
                    self.reader_edit.setText(temp["reader"])

            # The combo _check_combo_change calls still need to happen for non-dirty fields
            # to handle auto-creation of new entries, but sanitization is skipped
            elif source == self.author_combo:
                self._check_combo_change(
                    "Author",
                    self.author_combo,
                    self._original_author,
                    self.author_queries,
                )
            elif source == self.series_combo:
                self._check_combo_change(
                    "Series",
                    self.series_combo,
                    self._original_series,
                    self.series_queries,
                )
            elif source == self.genre_combo:
                self._check_combo_change(
                    "Genre", self.genre_combo, self._original_genre, self.genre_queries
                )

            dirty_widget = self._resolve_dirty_source(source)
            if dirty_widget is not None:
                field_name = self._get_dirty_field_name(dirty_widget)
                # Only announce if value actually changed (existing logic)
                last_status = getattr(self, "_last_status_message", None)
                new_status = f"{field_name} changed."
                if last_status != new_status:
                    self.set_status(new_status, announce=True)
                    self._last_status_message = new_status
                self._pending_dirty_widgets.discard(dirty_widget)

        # The read date boxes step with plain Up and Down.
        if (
            isinstance(source, QComboBox)
            and source not in self._read_date_widgets()
            and blocks_plain_combo_arrow(event)
        ):
            QApplication.beep()
            return True

        # Return False to let the event continue to the widget
        return super().eventFilter(source, event)

    def disable_hover_highlight(self):
        """Disable hover highlighting for low-vision comfort."""
        self.setMouseTracking(False)
        self.setAttribute(Qt.WA_Hover, False)
        for child in self.findChildren(QWidget):
            child.setMouseTracking(False)
            child.setAttribute(Qt.WA_Hover, False)

    def apply_control_styles(self):
        """
        bd#1: Apply uniform control heights to all form widgets.

        Uses stylesheets to set consistent min/max heights based on the
        current zoom scale. This matches the approach used in MainWindow.
        """
        # Get base height and scale it
        base_height = 20
        scale_pct = self.scaler.current_scale
        scaled_height = int(base_height * (scale_pct / 100.0))

        # Stylesheet for QPushButton - compact height, visible border, inverted focus
        button_style = build_modern_button_style(scaled_height)

        # Stylesheet for QLabel - bold text for form labels
        label_style = """
            QLabel {
                font-weight: bold;
            }
        """

        self.save_button.setObjectName("primaryActionButton")
        self.delete_button.setObjectName("destructiveActionButton")
        self.edit_button.setObjectName("")
        self.new_button.setObjectName("")

        # Apply styles to widgets that need local styling
        # Text boxes, combo boxes, spin boxes, and date edits use theme manager styling - don't override
        for widget in self.findChildren(QComboBox):
            widget.setStyleSheet("")
        for widget in self.findChildren(QPushButton):
            widget.setStyleSheet(button_style)
        self.send_book_button.setStyleSheet(build_accessible_button_style(scaled_height))
        header_labels = (
            getattr(self, "header_title_label", None),
            getattr(self, "header_meta_label", None),
        )
        for widget in self.findChildren(QLabel):
            if widget in header_labels:
                continue
            widget.setStyleSheet(label_style)
        self._apply_header_card_styles()
        self._apply_action_button_icons()

    def _apply_action_button_icons(self):
        """Decorative icons beside action button text."""
        apply_decorative_action_icon(self.new_button, "new", self.scaler)
        apply_decorative_action_icon(self.edit_button, "update", self.scaler)
        apply_decorative_action_icon(self.save_button, "save", self.scaler)
        apply_decorative_action_icon(self.delete_button, "delete", self.scaler)
        apply_decorative_action_icon(
            self.get_web_details_button, "search_web", self.scaler
        )
        apply_decorative_action_icon(self.preview_button, "preview", self.scaler)

    def _configure_field_combo(self, combo: QComboBox) -> None:
        """Keep combo fields within the form column, not the longest list item."""
        combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        combo.setMinimumContentsLength(12)

    def _update_header_card(self):
        """Refresh the decorative header card from the displayed field values."""
        if not hasattr(self, "header_card"):
            return
        title = self.title_edit.text().strip()
        if not title and self.is_new:
            title = "New Book"
        self.header_title_label.setText(title)
        parts = [
            text
            for text in (
                self.author_label_display.text().strip(),
                self.series_label_display.text().strip(),
            )
            if text
        ]
        self.header_meta_label.setText("  \u2022  ".join(parts))
        self.header_meta_label.setVisible(bool(parts))

    def _apply_header_card_styles(self):
        """Card panel plus emphasized title font; palette-based for themes."""
        if not hasattr(self, "header_card"):
            return
        self.header_card.setStyleSheet(build_card_panel_style("bookHeaderCard"))
        title_pt = max(self.scaler.get_scaled_size(13), 10)
        self.header_title_label.setStyleSheet(f"""
            QLabel#bookHeaderTitle {{
                font-weight: bold;
                font-size: {title_pt}pt;
                border: none;
                background: transparent;
            }}
        """)
        self.header_meta_label.setStyleSheet("""
            QLabel#bookHeaderMeta {
                font-weight: normal;
                border: none;
                background: transparent;
            }
        """)

    def _make_view_edit_stack(
        self, view_widget: QWidget, edit_widget: QWidget
    ) -> QStackedWidget:
        """Stack view and edit widgets so only one sizes the grid cell."""
        stack = QStackedWidget()
        stack.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        stack.addWidget(view_widget)
        stack.addWidget(edit_widget)
        stack.setCurrentWidget(view_widget)
        return stack

    def setup_ui(self):
        """Setup user interface."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        self._nav_focus_hold = QWidget(self)
        self._nav_focus_hold.setFocusPolicy(Qt.NoFocus)
        self._nav_focus_hold.setAccessibleName("")
        self._nav_focus_hold.setAccessibleDescription("")
        self._nav_focus_hold.setFixedSize(1, 1)
        self._nav_focus_hold.show()

        # Decorative header card for sighted users: shows which book is open
        # (title, author, series). Hidden when a screen reader is running.
        # Use process detection, not QAccessible.isActive(): on Windows the
        # latter turns on for any UIA client (touch keyboard, magnifier...)
        # and would hide the card even with JAWS/NVDA closed.
        from src.accessibility.screen_reader import is_screen_reader_active
        self.header_card = QWidget()
        self.header_card.setObjectName("bookHeaderCard")
        self.header_card.setFocusPolicy(Qt.NoFocus)
        header_card_layout = QVBoxLayout(self.header_card)
        header_card_layout.setContentsMargins(12, 8, 12, 8)
        header_card_layout.setSpacing(2)
        self.header_title_label = QLabel("")
        self.header_title_label.setObjectName("bookHeaderTitle")
        self.header_title_label.setFocusPolicy(Qt.NoFocus)
        self.header_title_label.setAccessibleName("")
        self.header_title_label.setAccessibleDescription("")
        self.header_title_label.setWordWrap(True)
        self.header_meta_label = QLabel("")
        self.header_meta_label.setObjectName("bookHeaderMeta")
        self.header_meta_label.setFocusPolicy(Qt.NoFocus)
        self.header_meta_label.setAccessibleName("")
        self.header_meta_label.setAccessibleDescription("")
        self.header_meta_label.setWordWrap(True)
        header_card_layout.addWidget(self.header_title_label)
        header_card_layout.addWidget(self.header_meta_label)
        if is_screen_reader_active():
            self.header_card.hide()
        layout.addWidget(self.header_card)

        self.cover_label = QLabel()
        self.cover_label.setFocusPolicy(Qt.StrongFocus)
        self.cover_label.setAccessibleName("No cover")
        self.cover_label.setAccessibleDescription("")
        self.cover_label.setAlignment(Qt.AlignCenter)
        side = self.scaler.get_scaled_size(120)
        self.cover_label.setFixedSize(side, side)

        label_align = Qt.AlignRight | Qt.AlignVCenter
        label_width = self.scaler.get_scaled_size(110)

        def _field_grid():
            field_grid = QGridLayout()
            field_grid.setColumnStretch(1, 1)
            field_grid.setColumnMinimumWidth(0, label_width)
            field_grid.setVerticalSpacing(10)
            field_grid.setHorizontalSpacing(8)
            return field_grid

        left_grid = _field_grid()
        right_grid = _field_grid()
        right_grid.setColumnStretch(1, 0)
        bottom_grid = _field_grid()

        # Caption QLabels stay visible for sighted users. Empty accessible
        # names stop JAWS from reading every "Title: Author: Plot: …" label
        # when the dialog opens; each field keeps its own accessible name.
        def _field_caption(text: str) -> QLabel:
            lab = QLabel(text)
            lab.setAccessibleName("")
            lab.setAccessibleDescription("")
            return lab

        # Title
        title_label = _field_caption("Title:")
        self.title_edit = QLineEdit()
        self.title_edit.setAccessibleName("Title")
        self.title_edit.setAccessibleDescription("")
        title_label.setBuddy(self.title_edit)
        left_grid.addWidget(title_label, 0, 0, label_align)
        left_grid.addWidget(self.title_edit, 0, 1)

        # Author — view label and combo share the same grid cell
        author_label = _field_caption("Author:")
        self.author_label_display = QLineEdit()
        self.author_label_display.setReadOnly(True)
        self.author_label_display.setAccessibleName("Author")
        self.author_label_display.setAccessibleDescription("Author name")
        self.author_label_display.setFocusPolicy(Qt.StrongFocus)
        self.author_combo = QComboBox()
        self.author_combo.setEditable(True)
        self.author_combo.setAccessibleName("Author")
        self._configure_field_combo(self.author_combo)
        self.author_field_stack = self._make_view_edit_stack(
            self.author_label_display, self.author_combo
        )
        author_label.setBuddy(self.author_label_display)
        left_grid.addWidget(author_label, 1, 0, label_align)
        left_grid.addWidget(self.author_field_stack, 1, 1)

        # Plot — line list for review, text edit for editing
        self.comments_label = _field_caption("Plot:")
        self.plot_review = PlotLineList()
        self.plot_review.setAccessibleName("Plot")
        self.comments_edit = QTextEdit()
        self.comments_edit.setAccessibleName("Plot editor")
        self.comments_edit.setAccessibleDescription("Plot summary for editing.")
        self.comments_edit.setTabChangesFocus(True)
        self.comments_edit.setFocusPolicy(Qt.StrongFocus)
        self.plot_stack = QStackedWidget()
        self.plot_stack.addWidget(self.plot_review)
        self.plot_stack.addWidget(self.comments_edit)
        self.plot_stack.setFocusPolicy(Qt.StrongFocus)
        self.plot_stack.setCurrentWidget(self.plot_review)
        self.plot_stack.setFocusProxy(self.plot_review)
        self.comments_edit.setMinimumHeight(120)
        self.comments_edit.setMaximumHeight(200)
        self.plot_review.setMinimumHeight(120)
        self.plot_review.setMaximumHeight(200)
        self.comments_edit.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.plot_review.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.comments_label.setBuddy(self.plot_stack)
        self.comments_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        left_grid.addWidget(self.comments_label, 4, 0, 1, 2, Qt.AlignLeft)
        left_grid.addWidget(self.plot_stack, 5, 0, 1, 2)

        # Year + Time
        year_masked = make_year_field(self)
        if year_masked is not None:
            self.year_spin = year_masked
            self._year_is_masked = True
        else:
            self.year_spin = QSpinBox()
            apply_preferred_year_spin_range(self.year_spin)
            self.year_spin.setValue(self.year_spin.minimum())
            self._year_is_masked = False
        self.year_spin.setAccessibleName("Publication year")
        self.year_spin.setMaximumWidth(110)

        time_label = _field_caption("Time:")
        time_label.setAlignment(label_align)
        self.time_edit = QLineEdit()
        self.time_edit.setInputMask("99:99;_")
        self.time_edit.setPlaceholderText("HH:MM")
        self.time_edit.setAccessibleName("Time")
        self.time_edit.setMaximumWidth(100)
        time_label.setBuddy(self.time_edit)

        year_label = _field_caption("Year:")
        year_label.setBuddy(self.year_spin)
        right_grid.addWidget(year_label, 1, 0, label_align)
        right_grid.addWidget(self.year_spin, 1, 1)
        right_grid.addWidget(time_label, 2, 0, label_align)
        right_grid.addWidget(self.time_edit, 2, 1)

        # Reader + Read date
        reader_label = _field_caption("Narrator:")
        reader_label.setAlignment(label_align)
        self.reader_edit = QLineEdit()
        self.reader_edit.setAccessibleName("Narrator")
        reader_label.setBuddy(self.reader_edit)

        read_label = _field_caption("Read date:")
        read_label.setAlignment(label_align)
        self._null_read_date = NULL_READ_QDATE
        # The date boxes offer the typed field's methods, so the masked code
        # paths serve them too; _read_date_is_combo marks where they differ.
        date_combos = make_date_combo_fields(
            self,
            allow_blank=True,
            names=("Read year", "Read month", "Read day"),
        )
        self.clear_read_date_button = None
        self._read_date_is_combo = date_combos is not None
        if date_combos is not None:
            self.read_date = date_combos
            self.read_date.setNullDate(self._null_read_date)
            self.read_date.setAccessibleName("Date read")
            self._read_date_is_masked = True
        else:
            self.read_date = SingleLineDateEdit()
            self.read_date.setCalendarPopup(True)
            self.read_date.setDisplayFormat("yyyy-MM-dd")
            self.read_date.setAccessibleName("Date read")
            self.read_date.setMaximumWidth(150)
            # Blank uses specialValueText (must be non-empty for Qt) at minimumDate.
            self._null_read_date = configure_clearable_classic_date_edit(self.read_date)
            set_classic_date_blank(self.read_date)
            self._read_date_is_masked = False

            class CustomCalendar(FullDayNumberCalendar):
                def __init__(self, parent, date_edit, null_date):
                    super().__init__(parent)
                    self.date_edit = date_edit
                    self._null_date = null_date

                    if hasattr(parent, "scaler"):
                        scaler = parent.scaler
                        # Scale calendar type with UIScaler (same base as app font).
                        # Leave font-size out of the view rules so setFont wins;
                        # only keep selection colors and scaled button chrome.
                        cal_pt = max(9, scaler.get_scaled_size(9))
                        calendar_style = f"""
                        QCalendarWidget {{
                            font-size: {cal_pt}pt;
                        }}
                        QCalendarWidget QToolButton {{
                            font-size: {cal_pt}pt;
                            min-height: {scaler.get_scaled_size(24)}px;
                            min-width: {scaler.get_scaled_size(24)}px;
                        }}
                        QCalendarWidget QAbstractItemView:enabled {{
                            font-size: {cal_pt}pt;
                            selection-background-color: palette(highlight);
                            selection-color: palette(highlighted-text);
                        }}
                        QCalendarWidget QAbstractItemView:disabled {{
                            font-size: {cal_pt}pt;
                            color: palette(text);
                            background-color: palette(base);
                        }}
                        """
                        self.setStyleSheet(calendar_style)

                def showEvent(self, event):
                    if self.date_edit.date() == self._null_date:
                        self.setSelectedDate(QDate.currentDate())
                    super().showEvent(event)

            calendar = CustomCalendar(self, self.read_date, self._null_read_date)
            self.read_date.setCalendarWidget(calendar)

        self.clear_read_date_button = QPushButton("Clear")
        self.clear_read_date_button.setAccessibleName("Clear read date")
        self.clear_read_date_button.setAccessibleDescription(
            "Clear the read date for this book"
        )
        self.clear_read_date_button.setAutoDefault(False)
        self.clear_read_date_button.setDefault(False)
        self.clear_read_date_button.clicked.connect(self._on_clear_read_date_clicked)

        configure_no_future_date_edit(
            self.read_date, null_date=self._null_read_date
        )
        # Re-apply blank special value after max-date clamp (classic only).
        if not self._read_date_is_masked:
            self.read_date.setSpecialValueText(
                self.read_date.specialValueText() or " "
            )
        read_label.setBuddy(self.read_date)

        bottom_grid.addWidget(reader_label, 0, 0, label_align)
        bottom_grid.addWidget(self.reader_edit, 0, 1)

        # Series — view label and combo share the same grid cell
        series_label = _field_caption("Series:")
        self.series_label_display = QLineEdit()
        self.series_label_display.setReadOnly(True)
        self.series_label_display.setAccessibleName("Book series")
        self.series_label_display.setAccessibleDescription("Series name")
        self.series_label_display.setFocusPolicy(Qt.StrongFocus)
        self.series_combo = QComboBox()
        self.series_combo.setEditable(True)
        self.series_combo.setAccessibleName("Book series")
        self._configure_field_combo(self.series_combo)
        self.series_field_stack = self._make_view_edit_stack(
            self.series_label_display, self.series_combo
        )
        series_label.setBuddy(self.series_label_display)
        series_number_label = _field_caption("#")
        self.series_number_edit = QLineEdit()
        self.series_number_edit.setMaxLength(9)
        self.series_number_edit.setValidator(
            QRegularExpressionValidator(QRegularExpression(r"[0-9]{0,4}(\.[0-9]{0,4})?"))
        )
        self.series_number_edit.setAccessibleName("Series number")
        self.series_number_edit.setAccessibleDescription("")
        self.series_number_edit.setMaximumWidth(110)
        series_number_label.setBuddy(self.series_number_edit)
        series_row = QHBoxLayout()
        series_row.setContentsMargins(0, 0, 0, 0)
        series_row.addWidget(self.series_field_stack, 1)
        series_row.addWidget(series_number_label)
        series_row.addWidget(self.series_number_edit)
        series_row_widget = QWidget()
        series_row_widget.setLayout(series_row)
        left_grid.addWidget(series_label, 2, 0, label_align)
        left_grid.addWidget(series_row_widget, 2, 1)

        # Genre — view label and combo share the same grid cell
        genre_label = _field_caption("Genre:")
        self.genre_label_display = QLineEdit()
        self.genre_label_display.setReadOnly(True)
        self.genre_label_display.setAccessibleName("Genre")
        self.genre_label_display.setAccessibleDescription("Genre")
        self.genre_label_display.setFocusPolicy(Qt.StrongFocus)
        self.genre_combo = QComboBox()
        self.genre_combo.setEditable(True)
        self.genre_combo.setAccessibleName("Genre")
        self._configure_field_combo(self.genre_combo)
        self.genre_field_stack = self._make_view_edit_stack(
            self.genre_label_display, self.genre_combo
        )
        genre_label.setBuddy(self.genre_label_display)
        left_grid.addWidget(genre_label, 3, 0, label_align)
        left_grid.addWidget(self.genre_field_stack, 3, 1)

        # Collection — view label and combo share the same grid cell
        collection_label = _field_caption("Collection:")
        self.collection_label_display = QLineEdit()
        self.collection_label_display.setReadOnly(True)
        self.collection_label_display.setAccessibleName("Collection")
        self.collection_label_display.setAccessibleDescription("Collection")
        self.collection_label_display.setFocusPolicy(Qt.StrongFocus)
        self.collection_combo = QComboBox()
        self.collection_combo.setAccessibleName("Collection")
        self._configure_field_combo(self.collection_combo)
        self.collection_field_stack = self._make_view_edit_stack(
            self.collection_label_display, self.collection_combo
        )
        collection_label.setBuddy(self.collection_label_display)
        bottom_grid.addWidget(collection_label, 1, 0, label_align)
        bottom_grid.addWidget(self.collection_field_stack, 1, 1)

        # Files + Bitrate + Size
        files_label = _field_caption("Files:")
        self.files_edit = QLineEdit()
        self.files_edit.setReadOnly(False)
        self.files_edit.setAccessibleName("Number of files")
        files_label.setBuddy(self.files_edit)

        bitrate_label = _field_caption("Bitrate:")
        bitrate_label.setAlignment(label_align)
        self.bitrate_edit = QLineEdit()
        self.bitrate_edit.setReadOnly(False)
        self.bitrate_edit.setAccessibleName("Bitrate in kbps")
        bitrate_label.setBuddy(self.bitrate_edit)

        size_label = _field_caption("Size:")
        size_label.setAlignment(label_align)
        self.size_edit = QLineEdit()
        self.size_edit.setReadOnly(False)
        self.size_edit.setAccessibleName("File size in megabytes")
        size_label.setBuddy(self.size_edit)

        right_grid.addWidget(files_label, 4, 0, label_align)
        right_grid.addWidget(self.files_edit, 4, 1)
        right_grid.addWidget(bitrate_label, 6, 0, label_align)
        right_grid.addWidget(self.bitrate_edit, 6, 1)

        # Format + Source
        format_label = _field_caption("Format:")
        self.format_combo = QComboBox()
        self.format_combo.setAccessibleName("File format")
        self._configure_field_combo(self.format_combo)
        self.format_combo.setMaximumWidth(120)
        format_label.setBuddy(self.format_combo)
        format_items = [
            ("MP3", "mp3"),
            ("M4A", "m4a"),
            ("M4B", "m4b"),
            ("FLAC", "flac"),
            ("OGG", "ogg"),
            ("WAV", "wav"),
            ("WMA", "wma"),
        ]
        for label, value in format_items:
            self.format_combo.addItem(label, value)

        source_label = _field_caption("Source:")
        source_label.setAlignment(label_align)
        self.source_edit = QLineEdit()
        self.source_edit.setReadOnly(False)
        self.source_edit.setAccessibleName("Import source")
        size_fields = QHBoxLayout()
        size_fields.setContentsMargins(0, 0, 0, 0)
        size_fields.setSpacing(8)
        size_fields.addWidget(self.size_edit, 1)
        size_fields.addWidget(source_label)
        source_slot = QWidget()
        source_slot.setFixedWidth(self.scaler.get_scaled_size(120))
        source_layout = QHBoxLayout(source_slot)
        source_layout.setContentsMargins(0, 0, 0, 0)
        source_layout.addWidget(self.source_edit)
        size_fields.addWidget(source_slot)
        size_fields_host = QWidget()
        size_fields_host.setLayout(size_fields)
        bottom_grid.addWidget(size_label, 3, 0, label_align)
        bottom_grid.addWidget(size_fields_host, 3, 1)

        right_grid.addWidget(format_label, 5, 0, label_align)
        right_grid.addWidget(self.format_combo, 5, 1)

        # Path + Added date
        self.path_edit = QLineEdit()
        self.path_edit.setReadOnly(False)
        self.path_edit.setAccessibleName("File path")

        added_label = _field_caption("Added:")
        added_label.setAlignment(label_align)
        self.added_edit = QLineEdit()
        self.added_edit.setReadOnly(True)
        self.added_edit.setAccessibleName("Date added to collection")
        self.added_edit.setMaximumWidth(150)

        path_label = _field_caption("Path:")
        path_label.setBuddy(self.path_edit)
        self.browse_path_button = QPushButton("Browse")
        self.browse_path_button.setAccessibleName("Browse book path")
        self.browse_path_button.setAccessibleDescription(
            "Choose the folder or audio file for this book. "
            "Does not change the collection folder."
        )
        self.browse_path_button.setAutoDefault(False)
        self.browse_path_button.setDefault(False)
        self.browse_path_button.clicked.connect(self.on_browse_path)
        path_fields = QHBoxLayout()
        path_fields.setContentsMargins(0, 0, 0, 0)
        path_fields.setSpacing(8)
        path_fields.addWidget(self.path_edit, 1)
        path_fields.addWidget(self.browse_path_button)
        bottom_grid.addWidget(added_label, 4, 0, label_align)
        bottom_grid.addWidget(self.added_edit, 4, 1)
        bottom_grid.addWidget(path_label, 5, 0, label_align)
        bottom_grid.addLayout(path_fields, 5, 1)

        self.errors_label = None
        self.errors_edit = None
        if self._keep_edit_mode:
            self.errors_label = _field_caption("Errors:")
            self.errors_edit = QTextEdit()
            self.errors_edit.setReadOnly(True)
            self.errors_edit.setAccessibleName("Errors")
            self.errors_edit.setAccessibleDescription(
                "Why this book's location needs attention"
            )
            self.errors_edit.setMinimumHeight(60)
            self.errors_edit.setStyleSheet(
                "QTextEdit { background-color: palette(base); color: red; }"
            )
            self.errors_label.setBuddy(self.errors_edit)
            bottom_grid.addWidget(
                self.errors_label, 6, 0, Qt.AlignRight | Qt.AlignTop
            )
            bottom_grid.addWidget(self.errors_edit, 6, 1)

        self.listen_progress_edit = QLineEdit()
        self.listen_progress_edit.setReadOnly(True)
        self.listen_progress_edit.setFocusPolicy(Qt.StrongFocus)
        self.listen_progress_edit.setAccessibleName("Listen progress")
        self.listen_progress_edit.setAccessibleDescription(
            "Percent of the audiobook completed, when available."
        )
        listen_label = _field_caption("Listen progress:")
        listen_label.setBuddy(self.listen_progress_edit)
        self.clear_listen_progress_button = QPushButton("Clear")
        self.clear_listen_progress_button.setAccessibleName("Clear listen progress")
        self.clear_listen_progress_button.setAccessibleDescription(
            "Clear the saved listening position for this book"
        )
        self.clear_listen_progress_button.setAutoDefault(False)
        self.clear_listen_progress_button.setDefault(False)
        self.clear_listen_progress_button.clicked.connect(
            self._on_clear_listen_progress_clicked
        )
        listen_fields = QHBoxLayout()
        listen_fields.setContentsMargins(0, 0, 0, 0)
        listen_fields.setSpacing(8)
        listen_fields.addWidget(self.listen_progress_edit, 1)
        listen_fields.addWidget(self.clear_listen_progress_button)
        right_grid.addWidget(listen_label, 3, 0, label_align)
        right_grid.addLayout(listen_fields, 3, 1)

        self.want_to_read_checkbox = QCheckBox()
        self.want_to_read_checkbox.setAccessibleName("Want to read")
        self.want_to_read_checkbox.setAccessibleDescription(
            "Mark this book as one you want to read. Cleared when a read date is set."
        )
        want_label = _field_caption("Want to read:")
        want_label.setBuddy(self.want_to_read_checkbox)
        right_grid.setColumnMinimumWidth(
            0, QFontMetrics(self.font()).horizontalAdvance("Listen progress:")
        )
        read_fields = QHBoxLayout()
        read_fields.setContentsMargins(0, 0, 0, 0)
        read_fields.setSpacing(8)
        read_fields.addWidget(self.read_date)
        if self.clear_read_date_button is not None:
            read_fields.addWidget(self.clear_read_date_button)
        read_fields.addStretch(1)
        read_fields.addWidget(want_label)
        want_label.setWordWrap(False)
        line_h = self.fontMetrics().height() + 8
        self.want_to_read_checkbox.setStyleSheet(
            f"QCheckBox {{ min-height: {line_h}px; max-height: {line_h}px; padding: 0px; }}"
        )
        self.want_to_read_checkbox.setFixedHeight(line_h)
        bitrate_slot = QWidget()
        bitrate_slot.setFixedWidth(self.scaler.get_scaled_size(120))
        bitrate_layout = QHBoxLayout(bitrate_slot)
        bitrate_layout.setContentsMargins(0, 0, 0, 0)
        bitrate_layout.addWidget(self.want_to_read_checkbox, 0, Qt.AlignLeft | Qt.AlignVCenter)
        bitrate_layout.addStretch(1)
        read_fields.addWidget(bitrate_slot, 0, Qt.AlignVCenter)
        read_fields_host = QWidget()
        read_fields_host.setLayout(read_fields)
        bottom_grid.addWidget(read_label, 2, 0, Qt.AlignRight | Qt.AlignVCenter)
        bottom_grid.addWidget(read_fields_host, 2, 1)
        self.read_date_label = read_label
        self.want_to_read_label = want_label
        self.listen_progress_label = listen_label
        if self._keep_edit_mode:
            for widget in (
                read_label,
                read_fields_host,
                listen_label,
                self.listen_progress_edit,
                self.clear_listen_progress_button,
            ):
                widget.setVisible(False)
                widget.setFocusPolicy(Qt.NoFocus)

        cover_hold = QWidget()
        cover_row = QHBoxLayout(cover_hold)
        cover_indent = QFontMetrics(self.font()).horizontalAdvance("n" * 10)
        cover_row.setContentsMargins(cover_indent, 0, 0, 0)
        cover_row.addWidget(self.cover_label, 0, Qt.AlignLeft | Qt.AlignTop)
        cover_row.addStretch()
        right_grid.addWidget(cover_hold, 0, 0, 1, 2, Qt.AlignLeft | Qt.AlignTop)

        columns = QHBoxLayout()
        columns.setSpacing(16)
        columns.addLayout(left_grid, 1)
        columns.addLayout(right_grid, 0)

        # JAWS reads every label inside a scroll area as focus enters it, even
        # with no accessible name, so with a screen reader the form sits
        # directly in the window (same layout as Import Detail). The scroll
        # area keeps the window on small screens at high zoom.
        if is_screen_reader_active():
            layout.addLayout(columns)
            layout.addLayout(bottom_grid)
        else:
            form_widget = QWidget()
            form_layout = QVBoxLayout(form_widget)
            form_layout.setContentsMargins(0, 0, 0, 0)
            form_layout.setSpacing(15)
            form_layout.addLayout(columns)
            form_layout.addLayout(bottom_grid)
            self.form_scroll = QScrollArea()
            self.form_scroll.setWidget(form_widget)
            self.form_scroll.setWidgetResizable(True)
            self.form_scroll.setFrameShape(QFrame.NoFrame)
            self.form_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.form_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            self.form_scroll.setFocusPolicy(Qt.NoFocus)
            self.form_scroll.setAccessibleName("Book details fields")
            self.form_scroll.setAccessibleDescription(
                "Book fields."
            )
            self.form_scroll.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
            layout.addWidget(self.form_scroll)

        # bd#4: Action buttons - New, Save, Delete (Prev/Next via Page Up/Down)
        button_layout = QHBoxLayout()

        # Stretch first to push buttons to the right
        button_layout.addStretch()

        self.new_button = QPushButton("New")
        self.new_button.setAccessibleName("New book")
        self.new_button.setAccessibleDescription("Clear form for new book entry")
        self.new_button.setFocusPolicy(Qt.StrongFocus)
        self.new_button.clicked.connect(self.on_new)
        self.new_button.setDefault(False)
        self.new_button.setAutoDefault(
            False
        )  # Restored to prevent global Enter trigger
        button_layout.addWidget(self.new_button)

        self.edit_button = QPushButton("Edit")
        self.edit_button.setAccessibleName("Edit book")
        self.edit_button.setAccessibleDescription("Enable editing of book details")
        self.edit_button.setFocusPolicy(Qt.StrongFocus)
        self.edit_button.clicked.connect(self.on_edit_mode)
        self.edit_button.setDefault(False)
        self.edit_button.setAutoDefault(False)
        button_layout.addWidget(self.edit_button)

        self.save_button = QPushButton("Save")
        self.save_button.setAccessibleName("Save book")
        self.save_button.setAccessibleDescription("Save changes")
        self.save_button.setFocusPolicy(Qt.StrongFocus)
        self.save_button.clicked.connect(self.on_save)
        self.save_button.setDefault(False)
        self.save_button.setAutoDefault(
            False
        )  # Restored to prevent global Enter trigger
        button_layout.addWidget(self.save_button)

        # Delete button (Alt+D)
        self.delete_button = QPushButton("Delete")
        self.delete_button.setAccessibleName("Delete book")
        self.delete_button.setAccessibleDescription("Delete this book")
        self.delete_button.setFocusPolicy(Qt.StrongFocus)
        self.delete_button.clicked.connect(self.on_delete)
        # Always start hidden. Showing Delete during setup_ui for an existing
        # book briefly steals activation (focusWindowChanged None → dialog),
        # so JAWS/NVDA can speak the main window title. Visibility is set
        # later by _update_save_button_visibility().
        self.delete_button.setVisible(False)
        self.delete_button.setDefault(False)
        self.delete_button.setAutoDefault(
            False
        )  # Restored to prevent global Enter trigger
        button_layout.addWidget(self.delete_button)

        # Get web info button (Alt+W)
        self.get_web_details_button = QPushButton("Fetch Web Info")
        self.get_web_details_button.setAccessibleName("Get web info")
        self.get_web_details_button.setAccessibleDescription("Fetch book info from web")
        self.get_web_details_button.setFocusPolicy(Qt.StrongFocus)
        self.get_web_details_button.clicked.connect(self.on_get_web_details)
        self.get_web_details_button.setDefault(False)
        self.get_web_details_button.setAutoDefault(
            False
        )  # Restored to prevent global Enter trigger
        button_layout.addWidget(self.get_web_details_button)

        self.preview_button = QPushButton("Listen")
        self.preview_button.setAccessibleName("Listen to audiobook")
        self.preview_button.setAccessibleDescription(
            "Listen to this book inside AbCS"
        )
        self.preview_button.setFocusPolicy(Qt.StrongFocus)
        self.preview_button.clicked.connect(self.on_preview)
        self.preview_button.setDefault(False)
        self.preview_button.setAutoDefault(False)
        button_layout.addWidget(self.preview_button)

        self.send_book_button = QPushButton("Send Book to Player…")
        self.send_book_button.setAccessibleName("Send Book to Player")
        self.send_book_button.setAccessibleDescription(
            "Send this saved audiobook to a selected destination - Ctrl+T"
        )
        self.send_book_button.setFocusPolicy(Qt.StrongFocus)
        self.send_book_button.setDefault(False)
        self.send_book_button.setAutoDefault(False)
        self.send_book_button.clicked.connect(self.on_send_book)
        self.send_book_button.setVisible(SEND_SUPPORTED)
        button_layout.addWidget(self.send_book_button)

        layout.addLayout(button_layout)

        self.status_bar = QStatusBar()
        self.status_bar.setSizeGripEnabled(False)
        configure_status_bar_accessibility(self.status_bar)
        layout.addWidget(self.status_bar)

        # Set explicit tab order for predictable screen reader navigation
        # bd#7: Include view labels in tab order for accessibility
        self.setTabOrder(self.title_edit, self.author_label_display)
        self.setTabOrder(self.author_label_display, self.author_combo)
        self.setTabOrder(self.author_combo, self.series_label_display)
        self.setTabOrder(self.series_label_display, self.series_combo)
        self.setTabOrder(self.series_combo, self.series_number_edit)
        self.setTabOrder(self.series_number_edit, self.genre_label_display)
        self.setTabOrder(self.genre_label_display, self.genre_combo)
        self.setTabOrder(self.genre_combo, self.plot_stack)
        self.setTabOrder(self.plot_stack, self.cover_label)
        self.setTabOrder(self.cover_label, self.year_spin)
        self.setTabOrder(self.year_spin, self.time_edit)
        self.setTabOrder(self.time_edit, self.listen_progress_edit)
        self.setTabOrder(self.listen_progress_edit, self.clear_listen_progress_button)
        self.setTabOrder(self.clear_listen_progress_button, self.files_edit)
        self.setTabOrder(self.files_edit, self.format_combo)
        self.setTabOrder(self.format_combo, self.bitrate_edit)
        self.setTabOrder(self.bitrate_edit, self.reader_edit)
        self.setTabOrder(self.reader_edit, self.collection_label_display)
        self.setTabOrder(self.collection_label_display, self.collection_combo)
        self._set_read_date_tab_order(self.collection_combo)
        self.setTabOrder(self.want_to_read_checkbox, self.size_edit)
        self.setTabOrder(self.size_edit, self.source_edit)
        self.setTabOrder(self.source_edit, self.added_edit)
        self.setTabOrder(self.added_edit, self.path_edit)
        self.setTabOrder(self.path_edit, self.browse_path_button)
        if self.errors_edit is not None:
            self.setTabOrder(self.browse_path_button, self.errors_edit)
            self.setTabOrder(self.errors_edit, self.new_button)
        else:
            self.setTabOrder(self.browse_path_button, self.new_button)
        self.setTabOrder(self.new_button, self.edit_button)
        self.setTabOrder(self.edit_button, self.save_button)
        self.setTabOrder(self.save_button, self.delete_button)
        self.setTabOrder(self.delete_button, self.get_web_details_button)
        self.setTabOrder(self.get_web_details_button, self.preview_button)
        self.setTabOrder(self.preview_button, self.send_book_button)

        # bd#4: Setup keyboard shortcuts
        self.setup_shortcuts()

    def apply_visual_tooltips(self):
        """Short sighted-user tooltips paired with screen reader descriptions."""
        apply_visual_tooltip_map(
            {
                self.title_edit: (
                    "Book title",
                    "",
                ),
                self.author_combo: (
                    "Author name",
                    "Author of the audiobook",
                ),
                self.author_label_display: (
                    "Author name",
                    "Author name",
                ),
                self.comments_edit: (
                    "Plot or comments",
                    "Plot summary or comments for this book",
                ),
                self.year_spin: (
                    "Publication year",
                    (
                        "Four digit year, or blank."
                        if getattr(self, "_year_is_masked", False)
                        else "Publication year of the audiobook"
                    ),
                ),
                self.time_edit: (
                    "Audiobook length",
                    "Length in hours and minutes",
                ),
                self.reader_edit: (
                    "Narrator or reader",
                    "Narrator or reader name",
                ),
                self.read_date: (
                    "Date read",
                    (
                        "Date as year dash month dash day, or blank."
                        if getattr(self, "_read_date_is_masked", False)
                        and not getattr(self, "_read_date_is_combo", False)
                        else "Date this book was marked as read"
                    ),
                ),
                self.series_combo: (
                    "Series name",
                    "Series this book belongs to",
                ),
                self.series_label_display: (
                    "Series name",
                    "Series name",
                ),
                self.series_number_edit: (
                    "Series number",
                    "",
                ),
                self.genre_combo: (
                    "Genre",
                    "Genre classification for this book",
                ),
                self.genre_label_display: (
                    "Genre",
                    "Genre",
                ),
                self.collection_combo: (
                    "Collection",
                    "Collection that owns this book",
                ),
                self.collection_label_display: (
                    "Collection",
                    "Collection",
                ),
                self.files_edit: (
                    "Number of audio files",
                    "Number of files in this audiobook",
                ),
                self.bitrate_edit: (
                    "Audio bitrate",
                    "Bitrate in kilobits per second",
                ),
                self.size_edit: (
                    "Total file size",
                    "Combined file size in megabytes",
                ),
                self.format_combo: (
                    "Audio file format",
                    "Primary audio file format",
                ),
                self.source_edit: (
                    "Import source",
                    "How this book was added to the collection",
                ),
                self.path_edit: (
                    "Folder or file path",
                    "Location of audiobook files on disk",
                ),
                self.browse_path_button: (
                    "Browse book path",
                    "Choose the folder or audio file for this book. "
                    "Does not change the collection folder.",
                ),
                self.added_edit: (
                    "Date added",
                    "Date this book was added to the collection",
                ),
                self.listen_progress_edit: (
                    "Listen progress",
                    "Percent of the audiobook completed, when available.",
                ),
                self.clear_listen_progress_button: (
                    "Clear listen progress",
                    "Clear the saved listening position for this book",
                ),
                self.want_to_read_checkbox: (
                    "Want to read",
                    "Mark this book as one you want to read. Cleared when a read date is set.",
                ),
                self.new_button: (
                    "Start a new book entry",
                    "Clear form for new book entry",
                ),
                self.edit_button: (
                    "Edit book details",
                    "Enable editing of book details",
                ),
                self.save_button: (
                    "Save changes",
                    "Save changes to this book",
                ),
                self.delete_button: (
                    "Delete this book",
                    "Delete this book from the collection",
                ),
                self.get_web_details_button: (
                    "Fetch metadata from the web",
                    "Fetch book info from web",
                ),
                self.preview_button: (
                    "Listen to this book inside AbCS",
                    "Listen to this book inside AbCS",
                ),
                self.send_book_button: (
                    "Send this saved audiobook to a selected destination",
                    "Send this saved audiobook to a selected destination - Ctrl+T",
                ),
            }
        )
        apply_status_bar_tooltip(self.status_bar, "")

    def _context_summary_text(self) -> str:
        """Filters and sort matching the main window summary."""
        if self.filter_summary:
            return self.filter_summary
        if self.sort_order:
            return f"Sort: {self.sort_order}"
        return "Sort: Title"

    def _available_screen_rect(self) -> QRect:
        window_handle = self.windowHandle()
        if window_handle is not None:
            screen = window_handle.screen()
            if screen is not None:
                return screen.availableGeometry()
        from PySide6.QtGui import QGuiApplication

        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            return screen.availableGeometry()
        return QRect(0, 0, 1600, 900)

    def _clamp_dialog_size(self, width: int, height: int) -> tuple[int, int]:
        """Keep Book Details on-screen (Linux VMs often use smaller displays)."""
        avail = self._available_screen_rect()
        pad = 24
        max_w = max(480, avail.width() - pad)
        max_h = max(360, avail.height() - pad)
        return min(max(1, width), max_w), min(max(1, height), max_h)

    def _apply_screen_geometry_caps(self) -> None:
        """Prevent layout polish from growing the dialog past the visible desktop."""
        avail = self._available_screen_rect()
        pad = 24
        self.setMaximumSize(
            max(480, avail.width() - pad),
            max(360, avail.height() - pad),
        )

    def _form_content_height(self, form: QWidget) -> int:
        """Reasonable form height before the window is shown (guards bad sizeHint)."""
        form.ensurePolished()
        content_h = max(form.sizeHint().height(), form.minimumSizeHint().height())
        if content_h <= 0 or content_h >= 10000:
            content_h = 650
        return content_h

    def _max_form_scroll_height(self) -> int:
        """Vertical space for the field scroll area inside the dialog chrome."""
        avail = self._available_screen_rect()
        chrome = self.scaler.get_scaled_size(220)
        return max(400, avail.height() - chrome)

    def _sync_form_scroll_to_content(self) -> None:
        """Size the scroll area to the form; scroll when content exceeds the screen."""
        if not hasattr(self, "form_scroll"):
            return
        form = self.form_scroll.widget()
        if form is None:
            return
        content_h = self._form_content_height(form)
        max_scroll = self._max_form_scroll_height()
        self.form_scroll.setMinimumHeight(min(content_h, max_scroll))
        self.form_scroll.setMaximumHeight(max_scroll)

    def _fit_plot_line_width(self) -> None:
        """Size the plot column to a wrapped line, without a wide empty margin."""
        if not hasattr(self, "plot_review"):
            return
        if self.layout() is not None:
            self.layout().activate()
        viewport = self.plot_review.viewport()
        usable = viewport.width() - 8
        if usable <= 0:
            return
        # Average character width matches plot prose. A run of "n" is wider
        # than the text and left a large gap on the right.
        text_px = self.plot_review.fontMetrics().averageCharWidth() * _PLOT_LINE_WIDTH
        delta = text_px - usable
        if abs(delta) < 8:
            return
        width, height = self._clamp_dialog_size(self.width() + delta, self.height())
        if width != self.width():
            self.resize(width, height)

    def _apply_initial_window_size(self) -> None:
        """Open at full form height when it fits; otherwise clamp and use scroll."""
        self._apply_screen_geometry_caps()
        self._sync_form_scroll_to_content()
        hint = self.sizeHint()
        width, height = self._clamp_dialog_size(
            max(self.scaler.get_scaled_size(850), hint.width()),
            max(650, hint.height()),
        )
        self.resize(width, height)

    def _clamp_window_to_screen(self) -> None:
        """Re-clamp after layout polish so high zoom cannot push the window off-screen."""
        self._apply_screen_geometry_caps()
        width, height = self._clamp_dialog_size(self.width(), self.height())
        self.resize(width, height)

    def _idle_status_message(self) -> str:
        """Default status when idle: filters/sort in view mode, not title/author."""
        if self.is_new:
            return "New book entry."
        return self._context_summary_text()

    def _sync_series_number_tab(self):
        """In Update, skip Series number when Series is blank."""
        if not getattr(self, "_in_edit_mode", False):
            self.series_number_edit.setFocusPolicy(Qt.StrongFocus)
            return
        has_series = bool(self.series_combo.currentText().strip())
        self.series_number_edit.setFocusPolicy(
            Qt.StrongFocus if has_series else Qt.NoFocus
        )

    def _announce_stepped_value(self, widget):
        """Clear the selection and speak the year or read date after Up or Down."""
        if not widget.hasFocus() and not (
            isinstance(widget.lineEdit(), QLineEdit) and widget.lineEdit().hasFocus()
        ):
            return
        line = widget.lineEdit()
        if widget is self.read_date:
            self._clear_date_section_highlight(widget)
        elif line is not None:
            line.deselect()
            line.setCursorPosition(0)
        if widget is self.year_spin:
            spoken = line.text().strip() if line is not None else ""
            spoken = spoken or "blank"
            self.set_status(f"Year {spoken}", announce=True)
            return
        spoken = line.text().strip() if line is not None else ""
        spoken = spoken or "blank"
        self.set_status(f"Read date {spoken}", announce=True)

    def _finish_read_date_step(self):
        """Speak the stepped date without treating the announcement as leaving the field."""
        self._suppress_read_date_commit = True
        self._read_date_step_token = getattr(self, "_read_date_step_token", 0) + 1
        token = self._read_date_step_token
        self._announce_stepped_value(self.read_date)
        QTimer.singleShot(2000, lambda: self._end_read_date_announce_guard(token))

    def _end_read_date_announce_guard(self, token=None):
        if token is not None and token != getattr(self, "_read_date_step_token", 0):
            return
        self._suppress_read_date_commit = False
        # A Tab away during the guard skipped the focus-out commit; run it now.
        if self.isVisible():
            self._commit_read_date_if_focus_left()

    def _step_year_past_range_edge(self, step_up: bool) -> bool:
        """Classic year: Up/Down from blank lands on this year; Down from the minimum goes blank.

        Returns True when the step was applied here instead of by the spin box.
        """
        spin = self.year_spin
        if spin.isReadOnly():
            return False
        from src.accessibility.masked_date_fields import (
            preferred_year_range,
            year_spin_is_blank,
        )

        min_year, max_year = preferred_year_range()
        if year_spin_is_blank(spin):
            spin.setValue(max(min_year, min(datetime.now().year, max_year)))
            return True
        if not step_up and spin.value() <= min_year:
            spin.setValue(spin.minimum())
            return True
        return False

    def _finish_year_step(self):
        """Speak the stepped year without the announcement counting as leaving the field."""
        self._suppress_year_validation = True
        self._year_step_token = getattr(self, "_year_step_token", 0) + 1
        token = self._year_step_token
        self._announce_stepped_value(self.year_spin)
        QTimer.singleShot(2000, lambda: self._end_year_announce_guard(token))

    def _end_year_announce_guard(self, token=None):
        if token is not None and token != getattr(self, "_year_step_token", 0):
            return
        self._suppress_year_validation = False
        if self.isVisible():
            self._validate_year_on_focus_out()

    def _clear_date_section_highlight(self, widget):
        """Drop the year, month, or day selection so it is not spoken as a highlight."""
        line = widget.lineEdit()
        if line is None:
            return
        line.deselect()

    def _blur_title_before_navigation_load(self):
        """Kept so older calls stay harmless. Paging focuses the title directly."""
        return

    def _focus_title_after_navigation(self):
        """Same as Import Detail: focus the title with Tab focus after the book loads."""
        from shiboken6 import isValid

        from src.accessibility.screen_reader import get_screen_reader_focus_delay_ms

        was_read_only = self.title_edit.isReadOnly()
        in_edit_mode = self._in_edit_mode

        def _title_field_alive() -> bool:
            title = getattr(self, "title_edit", None)
            return title is not None and isValid(self) and isValid(title)

        def focus_title():
            if not _title_field_alive():
                return
            if was_read_only and not in_edit_mode:
                self.title_edit.setReadOnly(False)
            self.title_edit.setAccessibleName("")
            self.title_edit.setAccessibleDescription("")
            self.title_edit.clearFocus()
            self.title_edit.setFocus(Qt.TabFocusReason)
            self.title_edit.setCursorPosition(0)

            def restore_read_only():
                if not _title_field_alive():
                    return
                if was_read_only and not in_edit_mode:
                    self.title_edit.setReadOnly(True)
                if self.focusWidget() is self.title_edit:
                    self.title_edit.setCursorPosition(0)

            delay = max(get_screen_reader_focus_delay_ms(), 400)
            QTimer.singleShot(delay, restore_read_only)

        QTimer.singleShot(0, focus_title)

    def setup_shortcuts(self):
        """bd#4: Setup keyboard shortcuts for buttons."""
        # Use centralized shortcuts for fields, local shortcuts for buttons (like import_detail)
        from src.accessibility.shortcuts import get_shortcut_manager, ShortcutContext

        mgr = get_shortcut_manager()

        # Field shortcuts (centralized)
        # Build callback map from centralized shortcut mapping to avoid duplicates
        from src.accessibility.shortcuts import BOOK_DETAILS_SHORTCUTS

        callback_map = {}
        hidden_on_location_fix = set()
        if self._keep_edit_mode:
            hidden_on_location_fix = {"read_date", "want_to_read_checkbox"}
        for key, (desc, attr) in BOOK_DETAILS_SHORTCUTS.items():
            if attr in hidden_on_location_fix:
                continue
            if attr == "show_help":
                callback_map[attr] = self.on_show_shortcuts
            elif hasattr(self, attr):
                widget = getattr(self, attr)
                # Only connect focus for widgets that support setFocus
                if hasattr(widget, "setFocus"):
                    callback_map[attr] = lambda w=widget: w.setFocus()
        # Add button callbacks that trigger actions (not just focus)
        callback_map["get_web_details_button"] = (
            lambda: self.on_get_web_details()
            if self.get_web_details_button.isVisible()
            else None
        )
        callback_map["browse_path_button"] = self._on_browse_path_shortcut
        callback_map["edit_button"] = self.on_edit_mode
        # Add focus routing for view labels (route to combos when labels are hidden in edit mode)
        callback_map["author_label_display"] = self._focus_author
        callback_map["series_label_display"] = self._focus_series
        callback_map["genre_label_display"] = self._focus_genre
        callback_map["collection_label_display"] = self._focus_collection
        callback_map["comments_edit"] = self._focus_plot
        mgr.register_alt_shortcuts(self, ShortcutContext.BOOK_DETAILS, callback_map)

        # Button shortcuts (local like import_detail)
        self.new_shortcut = QShortcut(QKeySequence("Ctrl+N"), self)
        self.new_shortcut.activated.connect(
            lambda: self.on_new() if self.new_button.isVisible() else None
        )
        self.delete_shortcut = QShortcut(QKeySequence("Alt+D"), self)
        self.delete_shortcut.activated.connect(
            lambda: self.on_delete() if self.delete_button.isVisible() else None
        )
        self.save_shortcut = QShortcut(QKeySequence("Ctrl+S"), self)
        self.save_shortcut.activated.connect(
            lambda: self.on_save() if self.save_button.isVisible() else None
        )

        self.edit_shortcut = QShortcut(QKeySequence("Alt+E"), self)
        self.edit_shortcut.activated.connect(
            lambda: self.on_edit_mode() if self.edit_button.isVisible() else None
        )

        self.preview_shortcut = QShortcut(QKeySequence("Ctrl+L"), self)
        self.preview_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self.preview_shortcut.activated.connect(self.on_preview)

        if SEND_SUPPORTED:
            self.send_book_shortcut = QShortcut(QKeySequence("Ctrl+T"), self)
            self.send_book_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            self.send_book_shortcut.setEnabled(False)
            self.send_book_shortcut.activated.connect(self.on_send_book)

        # Escape key for cancel functionality
        self.escape_shortcut = QShortcut(QKeySequence(Qt.Key_Escape), self)
        self.escape_shortcut.activated.connect(self.on_cancel_edit)

        # Alt+/ remains local for status bar read
        self.status_shortcut = QShortcut(QKeySequence("Alt+/"), self)
        self.status_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self.status_shortcut.activated.connect(self.on_read_status_bar)

        from src.ui.help_router import install_shift_f1_help

        self.context_help_shortcut = install_shift_f1_help(
            self, shortcut_context=Qt.WidgetWithChildrenShortcut
        )

        # PageUp/PageDown for navigation (like import_detail_window)
        self.prev_shortcut = QShortcut(QKeySequence(Qt.Key_PageUp), self)
        self.prev_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self.prev_shortcut.activated.connect(self.on_prev)

        self.next_shortcut = QShortcut(QKeySequence(Qt.Key_PageDown), self)
        self.next_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self.next_shortcut.activated.connect(self.on_next)

    def _on_browse_path_shortcut(self):
        """Alt+B: browse in Edit or New mode; in view mode say how to get there."""
        if not (getattr(self, "_in_edit_mode", False) or self.is_new):
            self.set_status(
                "Browse is available in Edit mode.",
                announce=True,
            )
            return
        button = getattr(self, "browse_path_button", None)
        if button is not None and button.isEnabled() and button.isVisible():
            self.on_browse_path()

    def reject(self):
        """
        Override reject to close dialog directly.
        Escape key handles save changes dialog.
        """
        # Reused windows (for example from Check Book Locations) keep filters installed.
        if not self._keep_edit_mode:
            self._cleanup_event_filters()

        self._cancel_cover_read()
        announce_dialog_closed(self)

        super().reject()

    def _cleanup_event_filters(self):
        """Remove event filters from all child widgets to prevent accumulation."""
        for widget in self.findChildren(QObject):
            try:
                widget.removeEventFilter(self)
            except:
                pass  # Some widgets may not have our filter

    def _revert_changes(self):
        """
        Revert all fields to their original values by reloading the book data.
        For new books, clear the form.
        """
        if self.is_new:
            # For new book, just clear the form
            self.on_new()
        else:
            # Reload original data
            self.load_book_data()

    def _get_dirty_field_name(self, widget) -> str:
        """Return a user-friendly field name for a dirty widget."""
        mapping = {
            self.title_edit: "Title",
            self.author_combo: "Author",
            self.year_spin: "Year",
            self.series_combo: "Series",
            self.series_number_edit: "Series number",
            self.genre_combo: "Genre",
            self.collection_combo: "Collection",
            self.reader_edit: "Narrator",
            self.time_edit: "Time",
            self.files_edit: "Files",
            self.bitrate_edit: "Bitrate",
            self.size_edit: "Size",
            self.format_combo: "Format",
            self.source_edit: "Source",
            self.path_edit: "Path",
            self.comments_edit: "Plot",
            self.read_date: "Read date",
        }
        return mapping.get(widget, "Book details")

    def _setup_dirty_tracking(self):
        """
        bd#6: Connect all editable field signals to track changes.
        Save button is hidden until user makes changes (for existing books).
        """
        # Text fields - use lambda to track which field changed
        self.title_edit.textChanged.connect(lambda: self._mark_dirty(self.title_edit))
        self.reader_edit.textChanged.connect(lambda: self._mark_dirty(self.reader_edit))
        self.time_edit.textChanged.connect(lambda: self._mark_dirty(self.time_edit))
        self.comments_edit.textChanged.connect(
            lambda: self._mark_dirty(self.comments_edit)
        )
        self.files_edit.textChanged.connect(lambda: self._mark_dirty(self.files_edit))
        self.bitrate_edit.textChanged.connect(
            lambda: self._mark_dirty(self.bitrate_edit)
        )
        self.size_edit.textChanged.connect(lambda: self._mark_dirty(self.size_edit))
        self.format_combo.currentIndexChanged.connect(
            lambda: (
                self._mark_dirty(self.format_combo)
                if getattr(self, "_in_edit_mode", False)
                else None
            )
        )
        self.path_edit.textChanged.connect(self._on_path_edit_changed)
        self.want_to_read_checkbox.toggled.connect(self._commit_want_to_read)

        # Combos
        self.author_combo.currentIndexChanged.connect(
            lambda: self._mark_dirty(self.author_combo)
        )
        self.author_combo.editTextChanged.connect(
            lambda: self._mark_dirty(self.author_combo)
        )
        self.series_combo.currentIndexChanged.connect(
            lambda: self._mark_dirty(self.series_combo)
        )
        self.series_combo.editTextChanged.connect(
            lambda: self._mark_dirty(self.series_combo)
        )
        self.series_combo.editTextChanged.connect(self._sync_series_number_tab)
        self.series_combo.currentIndexChanged.connect(self._sync_series_number_tab)
        self.genre_combo.currentIndexChanged.connect(
            lambda: self._mark_dirty(self.genre_combo)
        )
        self.genre_combo.editTextChanged.connect(
            lambda: self._mark_dirty(self.genre_combo)
        )
        self.collection_combo.currentIndexChanged.connect(
            lambda: self._mark_dirty(self.collection_combo)
        )
        self.collection_combo.currentIndexChanged.connect(self._show_book_cover)

        # Spinbox and date
        if getattr(self, "_year_is_masked", False):
            self.year_spin.valueChanged.connect(lambda: self._mark_dirty(self.year_spin))
            # valueChanged waits for editingFinished, so Escape while still typing
            # would close without the unsaved-changes prompt.
            self.year_spin.textEdited.connect(lambda: self._mark_dirty(self.year_spin))
        else:
            self.year_spin.valueChanged.connect(lambda: self._mark_dirty(self.year_spin))
        self.series_number_edit.textChanged.connect(
            lambda: self._mark_dirty(self.series_number_edit)
        )
        if getattr(self, "_read_date_is_masked", False):
            # FocusOut in eventFilter commits or shows the invalid-date warning.
            pass
        else:
            self.read_date.altStepped.connect(
                lambda: QTimer.singleShot(0, self._finish_read_date_step)
            )
            calendar = self.read_date.calendarWidget()
            if calendar is not None:
                calendar.installEventFilter(self)

    def _on_clear_read_date_clicked(self):
        """Clear read date from the Clear button (works in view and edit)."""
        if getattr(self, "_read_date_is_combo", False):
            if self.read_date.is_blank():
                self.set_status("Read date is already blank", announce=True)
                return
            self.read_date.setDate(self._null_read_date)
        elif getattr(self, "_read_date_is_masked", False):
            return
        else:
            if classic_date_is_blank(self.read_date):
                self.set_status("Read date is already blank", announce=True)
                return
            set_classic_date_blank(self.read_date)
        self._commit_read_date()
        self.read_date.setFocus(Qt.TabFocusReason)

    def _on_clear_listen_progress_clicked(self):
        """Clear saved listening position (works in view and edit)."""
        if self.is_new or self.book is None or self.book.book_id is None:
            self.set_status("No listening position to clear.", announce=True)
            return
        has_progress = (
            getattr(self.book, "listen_position_ms", None) is not None
            or bool((getattr(self.book, "listen_file_name", "") or "").strip())
        )
        if not has_progress:
            self.set_status("No listening position to clear.", announce=True)
            return
        self.book.listen_position_ms = None
        self.book.listen_file_name = ""
        self.book_queries.update_listen_progress(self.book.book_id, None, "")
        self.listen_progress_edit.clear()
        self.set_status("Listening position cleared.", announce=True)
        self.clear_listen_progress_button.setFocus(Qt.TabFocusReason)

    def _validate_year_on_focus_out(self):
        """Warn on year outside Preferences range (masked or classic)."""
        if getattr(self, "_loading_fields", False):
            return
        if getattr(self, "_suppress_year_validation", False):
            return
        if not (getattr(self, "_in_edit_mode", False) or self.is_new):
            return
        focus = QApplication.focusWidget()
        year_line = (
            self.year_spin.lineEdit()
            if hasattr(self.year_spin, "lineEdit")
            else None
        )
        if focus is self.year_spin or focus is year_line:
            return
        # A message box took focus (Save or Escape already checked the year),
        # or the window is closing. Warning again would stack a second box.
        # Focus left on a hidden window (closed Book Details in tests) must not
        # suppress validation on the open dialog.
        modal = QApplication.activeModalWidget()
        if modal is not None and modal is not self:
            return
        if focus is not None:
            other = focus.window()
            if (
                other is not None
                and other is not self
                and (other.isVisible() or isinstance(other, QMessageBox))
            ):
                return
        if self._year_matches_saved_value():
            return
        stored = getattr(self.book, "year", None) or self.year_spin.minimum()
        validate_year_spin(self.year_spin, self, restore_to=stored)

    def _year_matches_saved_value(self) -> bool:
        """True when the year field still shows the stored year (or blank for a new book)."""
        from src.accessibility.masked_date_fields import format_year

        stored = None if self.is_new else getattr(self.book, "year", None)
        if getattr(self, "_year_is_masked", False):
            return self.year_spin.text().strip() == format_year(stored)
        try:
            stored_value = int(stored) if stored else int(self.year_spin.minimum())
        except (TypeError, ValueError):
            stored_value = int(self.year_spin.minimum())
        return int(self.year_spin.value()) == stored_value

    def _validate_masked_read_date_on_focus_out(self):
        """Validate typed or classic read date, then confirm and save if it changed."""
        if getattr(self, "_loading_fields", False) or getattr(
            self, "_reverting_read_date", False
        ):
            return
        if self._focus_inside_read_date(QApplication.focusWidget()):
            return
        if not validate_date_edit(
            self.read_date,
            self,
            allow_blank=True,
            null_date=self._null_read_date,
            disallow_future=True,
        ):
            self.read_date.setFocus(Qt.TabFocusReason)
            return
        self._commit_read_date()

    def _read_date_widgets(self) -> tuple:
        """Widgets that take keys and focus for the read date."""
        field = getattr(self, "read_date", None)
        if field is None:
            return ()
        if getattr(self, "_read_date_is_combo", False):
            return field.parts()
        line = field.lineEdit()
        if line is None or line is field:
            return (field,)
        return (field, line)

    def _focus_inside_read_date(self, focus):
        """True while focus is still in the date field, its boxes, or its calendar or lists."""
        if focus is None:
            return False
        if focus is self.read_date:
            return True
        if getattr(self, "_read_date_is_combo", False):
            # An open box list is a popup window whose parent is the box.
            widget = focus
            while widget is not None:
                if widget is self.read_date:
                    return True
                widget = widget.parentWidget()
            return False
        if getattr(self, "_read_date_is_masked", False):
            return False
        line = self.read_date.lineEdit()
        if line is not None and focus is line:
            return True
        calendar = self.read_date.calendarWidget()
        widget = focus
        while widget is not None:
            if widget is self.read_date or widget is calendar:
                return True
            widget = widget.parentWidget()
        return False

    def _commit_read_date_if_focus_left(self):
        """Confirm only after the date changed and focus left the field."""
        if getattr(self, "_suppress_read_date_commit", False):
            return
        if self._focus_inside_read_date(QApplication.focusWidget()):
            return
        if getattr(self, "_read_date_is_masked", False):
            self._validate_masked_read_date_on_focus_out()
            return
        if not validate_date_edit(
            self.read_date,
            self,
            allow_blank=True,
            null_date=self._null_read_date,
            disallow_future=True,
        ):
            return
        self._commit_read_date()

    def _read_date_from_field(self):
        if getattr(self, "_read_date_is_masked", False):
            try:
                return self.read_date.validated_date()
            except ValueError:
                return self._stored_read_date()
        if self.read_date.date() == self._null_read_date:
            return None
        qdate = self.read_date.date()
        return datetime(qdate.year(), qdate.month(), qdate.day()).date()

    def _stored_read_date(self):
        value = getattr(self.book, "read_date", None)
        if isinstance(value, str):
            if not value or value == "2000-01-01":
                return None
            try:
                return datetime.strptime(value, "%Y-%m-%d").date()
            except ValueError:
                return None
        return value or None

    def _revert_read_date(self, stored):
        self._reverting_read_date = True
        self.read_date.blockSignals(True)
        try:
            if stored:
                self.read_date.setDate(QDate(stored.year, stored.month, stored.day))
            elif not getattr(self, "_read_date_is_masked", False):
                set_classic_date_blank(self.read_date)
            else:
                self.read_date.setDate(self._null_read_date)
        finally:
            self.read_date.blockSignals(False)
            self._reverting_read_date = False

    def _confirm_read_date_change(self, title, new_date) -> bool:
        """Same Yes/No prompt as the main window read date dialog. Enter confirms a date."""
        if new_date is not None:
            reply = exec_styled_message_box(
                self,
                self.scaler.get_scaled_size(20),
                icon=QMessageBox.Question,
                title="Confirm Read Date",
                text=f"Mark '{title}' as read on {new_date.isoformat()}?",
                buttons=QMessageBox.Yes | QMessageBox.No,
                default_button=QMessageBox.Yes,
            )
        else:
            reply = exec_styled_message_box(
                self,
                self.scaler.get_scaled_size(20),
                icon=QMessageBox.Question,
                title="Confirm Clear Read Date",
                text=f"Clear the read date for '{title}'?",
                buttons=QMessageBox.Yes | QMessageBox.No,
                default_button=QMessageBox.No,
            )
        return reply == QMessageBox.Yes

    def _hide_read_date_calendar(self) -> None:
        """Close the popup so a chosen date can be saved on the way out."""
        if getattr(self, "_read_date_is_masked", False):
            return
        calendar = getattr(self.read_date, "calendarWidget", lambda: None)()
        if calendar is not None and calendar.isVisible():
            calendar.hide()

    def _commit_read_date_before_navigation(self) -> bool:
        """Page Up/Down: confirm a typed read date before another book loads.

        False when the typed date is invalid (warning shown, focus stays on it).
        """
        if self.is_new or not getattr(self.book, "book_id", None):
            return True
        if getattr(self, "_read_date_is_masked", False):
            stored = self._stored_read_date()
            if self.read_date.text().strip() == (stored.isoformat() if stored else ""):
                return True
        elif self._read_date_from_field() == self._stored_read_date():
            return True
        was_suppressed = getattr(self, "_suppress_read_date_commit", False)
        self._suppress_read_date_commit = True
        try:
            valid = validate_date_edit(
                self.read_date,
                self,
                allow_blank=True,
                null_date=self._null_read_date,
                disallow_future=True,
            )
        finally:
            self._suppress_read_date_commit = was_suppressed
        if not valid:
            self.read_date.setFocus(Qt.TabFocusReason)
            return False
        self._commit_read_date()
        return True

    def _commit_read_date(self):
        """Save only the read date. Confirm a new date. Do not open Update."""
        if getattr(self, "_loading_fields", False) or getattr(self, "_reverting_read_date", False):
            return
        if getattr(self, "_committing_read_date", False):
            return
        if not getattr(self, "_read_date_is_masked", False):
            calendar = self.read_date.calendarWidget()
            if calendar is not None and calendar.isVisible():
                return
        if self.is_new or not getattr(self.book, "book_id", None):
            return
        new_date = self._read_date_from_field()
        old_date = self._stored_read_date()
        if new_date == old_date:
            return
        self._committing_read_date = True
        try:
            if not self._confirm_read_date_change(self.book.title, new_date):
                self._revert_read_date(old_date)
                self.set_status(
                    f"Read date update cancelled for {self.book.title}",
                    announce=True,
                )
                return
            self.book.read_date = new_date
            self.book_queries.update_many([(self.book.book_id, new_date)])
            self._data_was_changed = True
            self._read_date_saved_book_id = self.book.book_id
            cleared_want = False
            cleared_listen = False
            if new_date is not None and self.book.want_to_read:
                self.book.want_to_read = False
                self.want_to_read_checkbox.blockSignals(True)
                self.want_to_read_checkbox.setChecked(False)
                self.want_to_read_checkbox.blockSignals(False)
                self.book_queries.update_want_to_read(self.book.book_id, False)
                cleared_want = True
            if new_date is not None and (
                getattr(self.book, "listen_position_ms", None) is not None
                or bool((getattr(self.book, "listen_file_name", "") or "").strip())
            ):
                self.book.listen_position_ms = None
                self.book.listen_file_name = ""
                self.book_queries.update_listen_progress(self.book.book_id, None, "")
                if hasattr(self, "listen_progress_edit"):
                    self.listen_progress_edit.clear()
                cleared_listen = True
            if new_date is None:
                self.set_status(
                    f"Read date cleared for {self.book.title}", announce=True
                )
            else:
                extras = []
                if cleared_want:
                    extras.append("Want to read cleared")
                if cleared_listen:
                    extras.append("Listening position cleared")
                if extras:
                    self.set_status(
                        f"Read date set for {self.book.title}. "
                        + ". ".join(extras)
                        + ".",
                        announce=True,
                    )
                else:
                    self.set_status(
                        f"Read date set for {self.book.title}", announce=True
                    )
        finally:
            self._committing_read_date = False

    def _commit_want_to_read(self):
        """Save only Want to read. Do not open Update."""
        if getattr(self, "_loading_fields", False):
            return
        if self.is_new or not getattr(self.book, "book_id", None):
            return
        checked = self.want_to_read_checkbox.isChecked()
        if bool(self.book.want_to_read) == checked:
            return
        self.book.want_to_read = checked
        self.book_queries.update_want_to_read(self.book.book_id, checked)
        self._data_was_changed = True
        if checked:
            self.set_status(f"Want to read set for {self.book.title}", announce=True)
        else:
            self.set_status(
                f"Want to read cleared for {self.book.title}", announce=True
            )

    def _mark_dirty(self, widget=None):
        """bd#6: Mark form as having unsaved changes."""
        if getattr(self, "_loading_fields", False):
            return
        # View mode never opens Save from field signals. Want to read and read date
        # save on their own. Hidden combos must not flip dirty when Tab crosses them.
        if not getattr(self, "_in_edit_mode", False) and not getattr(self, "is_new", False):
            return
        if widget is not None:
            if widget is self.author_combo and (
                (widget.currentText() or "").strip()
                == (getattr(self, "_original_author", "") or "").strip()
            ):
                return
            if widget is self.series_combo and (
                (widget.currentText() or "").strip()
                == (getattr(self, "_original_series", "") or "").strip()
            ):
                return
            if widget is self.genre_combo and (
                (widget.currentText() or "").strip()
                == (getattr(self, "_original_genre", "") or "").strip()
            ):
                return
            self._pending_dirty_widgets.add(widget)
            self._last_dirty_widget = widget

        if not self._dirty:
            self._dirty = True
            self._first_dirty_widget = widget
            self._update_save_button_visibility()

    def _resolve_dirty_source(self, source):
        """Resolve focus-out source widget to tracked dirty control."""
        if source in self._pending_dirty_widgets:
            return source

        for combo in [
            self.author_combo,
            self.series_combo,
            self.genre_combo,
            self.collection_combo,
        ]:
            if combo in self._pending_dirty_widgets and source == combo.lineEdit():
                return combo

        parent = source.parentWidget() if hasattr(source, "parentWidget") else None
        if parent in self._pending_dirty_widgets:
            return parent

        return None

    def _clear_dirty(self, preserve_status: bool = False):
        """bd#6: Clear dirty flag after save or load."""
        self._dirty = False
        self._first_dirty_widget = None
        self._last_dirty_widget = None
        self._pending_dirty_widgets.clear()
        self._update_save_button_visibility()
        if not preserve_status:
            self._show_idle_status(announce=False)

    def _show_idle_status(self, announce: bool = False):
        """Show default status when form is not in edit/save mode."""
        self.set_status(self._idle_status_message(), announce=announce)

    def _update_save_button_visibility(self):
        """
        bd#6: Show save button only when there are unsaved changes.
        For new books, always show save button, hide Update button.
        For existing books in view mode, show Update button.
        In edit mode, hide Update button.
        """
        if self._in_edit_mode:
            self.new_button.setVisible(False)
            self.delete_button.setVisible(False)
            self.save_button.setVisible(True)
            self.edit_button.setVisible(False)
            self.get_web_details_button.setVisible(False)
            self._update_preview_button_state()
            return

        save_active = self._dirty or self.is_new
        self.new_button.setVisible(not save_active)
        self.delete_button.setVisible((not self.is_new) and (not save_active))
        self.save_button.setVisible(save_active)
        # Get Web Info: view mode only for saved books (not new or update/edit)
        self.get_web_details_button.setVisible(not self.is_new and not save_active)
        # Update button: hide for new books, hide in edit mode, show in view mode for existing
        self.edit_button.setVisible(not self.is_new and not save_active)
        self._update_preview_button_state()

    # Alt letters in Tab order through the form; letters not listed follow the footer keys.
    _F1_FIELD_ORDER = ("T", "A", "S", "G", "P", "Y", "M", "N", "C", "R", "K", "H", "B")

    def _shortcut_help_rows(self) -> list:
        """F1 rows: Alt keys from BOOK_DETAILS_SHORTCUTS plus this window's local keys."""
        from src.accessibility.shortcuts import ShortcutContext, shortcuts_for_context

        alt_rows = {
            key.upper(): desc
            for key, (desc, _widget_id) in shortcuts_for_context(
                ShortcutContext.BOOK_DETAILS
            ).items()
            if len(key) == 1 and key.isalpha()
        }
        rows = []
        skip_keys = {"R", "K"} if self._keep_edit_mode else set()
        for key in skip_keys:
            alt_rows.pop(key, None)
        for key in self._F1_FIELD_ORDER:
            if key in skip_keys:
                continue
            if key in alt_rows:
                rows.append((f"Alt+{key}", alt_rows.pop(key)))
                if key == "S":
                    rows.append(("Alt+S, then Tab", "Series number"))
        rows.extend(
            [
                ("Ctrl+N", "New book"),
                ("Alt+E", "Edit book"),
                ("Ctrl+S", "Save book"),
                ("Alt+D", "Delete book"),
            ]
        )
        rows.extend((f"Alt+{key}", desc) for key, desc in alt_rows.items())
        if SEND_SUPPORTED:
            rows.append(("Ctrl+T", "Send Book to Player"))
        rows.extend(
            [
                ("Ctrl+L", "Listen to audiobook"),
                ("Page Up", "Previous book"),
                ("Page Down", "Next book"),
                ("Escape", "Close"),
                ("Alt+/", "Read status bar"),
                ("F1", "Show keyboard shortcuts"),
            ]
        )
        return rows

    def on_show_shortcuts(self):
        """Show keyboard shortcuts help dialog."""
        from src.accessibility.shortcut_helpers import (
            get_accessible_shortcuts_list,
            build_accessible_f1_popup_style,
            prepend_help_doc_shortcut,
        )

        dlg = AccessibleDialog(self)
        dlg.setWindowTitle("Keyboard Shortcuts - Book Details")
        dlg.setAccessibleName("Keyboard Shortcuts")
        dlg.resize(580, 440)
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)
        table = QTableWidget()
        table.setAccessibleName("Shortcuts list")
        table.setColumnCount(1)
        table.setHorizontalHeaderLabels([""])
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.setTabKeyNavigation(False)
        table.setAlternatingRowColors(False)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setVisible(False)
        table.setShowGrid(False)
        table.setStyleSheet(build_accessible_f1_popup_style())
        shortcut_keys = prepend_help_doc_shortcut(
            get_accessible_shortcuts_list(self._shortcut_help_rows())
        )
        table.setRowCount(len(shortcut_keys))
        table.setVerticalHeaderLabels([""] * len(shortcut_keys))
        for row, (key, desc) in enumerate(shortcut_keys):
            item = QTableWidgetItem(f"{desc} - {key}")
            item.setData(Qt.AccessibleTextRole, f"{desc}: {key}")
            table.setItem(row, 0, item)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        font = table.font()
        font.setPointSize(self.scaler.get_scaled_size(11))
        table.setFont(font)
        layout.addWidget(table)
        dlg.exec()

    def load_combos(self, *, force: bool = False):
        """Load combo box data and build lookup indexes for fast access."""
        if self._combos_loaded and not force:
            return
        # PHASE 2 OPTIMIZATION: Build id->index lookup dicts to avoid slow findData()
        self._author_index_map: Dict[int, int] = {}
        self._series_index_map: Dict[int, int] = {}
        self._genre_index_map: Dict[int, int] = {}
        self._collection_index_map: Dict[int, int] = {}

        # Authors
        self.author_combo.blockSignals(True)
        self.author_combo.setUpdatesEnabled(False)
        self.author_combo.clear()
        authors = self.author_queries.get_all()
        for idx, author in enumerate(authors):
            self.author_combo.addItem(author.name, author.author_id)
            self._author_index_map[author.author_id] = idx
        self.author_combo.setMaxVisibleItems(20)  # Limit dropdown size
        self.author_combo.setUpdatesEnabled(True)
        self.author_combo.blockSignals(False)

        # Series
        self.series_combo.blockSignals(True)
        self.series_combo.setUpdatesEnabled(False)
        self.series_combo.clear()
        series_list = self.series_queries.get_all()
        for idx, series in enumerate(series_list):
            self.series_combo.addItem(series.name, series.series_id)
            self._series_index_map[series.series_id] = idx
        self.series_combo.setMaxVisibleItems(20)
        self.series_combo.setUpdatesEnabled(True)
        self.series_combo.blockSignals(False)

        # Genres
        self.genre_combo.blockSignals(True)
        self.genre_combo.setUpdatesEnabled(False)
        self.genre_combo.clear()
        genres = self.genre_queries.get_all()
        for idx, genre in enumerate(genres):
            self.genre_combo.addItem(genre.name, genre.genre_id)
            self._genre_index_map[genre.genre_id] = idx
        self.genre_combo.setMaxVisibleItems(20)
        self.genre_combo.setUpdatesEnabled(True)
        self.genre_combo.blockSignals(False)

        # Collections
        self.collection_combo.blockSignals(True)
        self.collection_combo.setUpdatesEnabled(False)
        self.collection_combo.clear()
        collections = self.collection_queries.get_all()
        for idx, coll in enumerate(collections):
            self.collection_combo.addItem(coll.name, coll.collection_id)
            self._collection_index_map[coll.collection_id] = idx
        self.collection_combo.setMaxVisibleItems(20)
        self.collection_combo.setUpdatesEnabled(True)
        self.collection_combo.blockSignals(False)
        self._combos_loaded = True

    def _set_series_number_field(self, value) -> None:
        """Show a stored series number, or leave the text box blank."""
        from src.utils.text_utils import series_number_for_storage, series_number_key

        number = series_number_for_storage(value)
        if number:
            self.series_number_edit.setText(series_number_key(number))
        else:
            self.series_number_edit.clear()

    def _series_number_from_field(self) -> int | float | None:
        """Number typed in Series number, or None when blank or zero."""
        from src.utils.text_utils import series_number_for_storage

        number = series_number_for_storage(self.series_number_edit.text().strip())
        if not number:
            return None
        return number

    def _ensure_comments_loaded(self) -> None:
        """List rows omit the plot. Load it for the book on screen only."""
        book = self.book
        if book is None or getattr(book, "comments_loaded", True):
            return
        book_id = getattr(book, "book_id", None)
        if not book_id:
            return
        full = self.book_queries.get_by_id(book_id)
        if full is not None:
            self.book = full

    def _show_plot_text(self, plot_text: str) -> None:
        """Fill the editor, and the review list only while that list is showing."""
        set_navigable_plain_text(self.comments_edit, plot_text)
        if getattr(self, "_in_edit_mode", False) or self.is_new:
            return
        self.plot_review.set_plot_text(plot_text)

    def load_book_data(self):
        """Load book data into form, suppressing dirty tracking."""
        self._ensure_comments_loaded()
        self._loading_fields = True
        self.setUpdatesEnabled(False)
        try:
            self.title_edit.setText(self.book.title)
            # View mode: set label text instead of loading combos (fast!)
            self.author_label_display.setText(self.book.author_name or "")
            if self.book.year:
                self.year_spin.setValue(self.book.year)
            else:
                self.year_spin.setValue(self.year_spin.minimum())
            # View mode: set label text instead of loading combos
            self.series_label_display.setText(self.book.series_name or "")
            self._set_series_number_field(self.book.series_number)
            self.genre_label_display.setText(self.book.genre_name or "")
            self.reader_edit.setText(self.book.reader or "")
            if self.is_new:
                if self.current_collection_id is not None:
                    coll_name = self.collection_queries.get_by_id(self.current_collection_id)
                    self.collection_label_display.setText(coll_name.name if coll_name else "")
                else:
                    self.collection_label_display.setText("")
            else:
                self.collection_label_display.setText(self.book.collection_name or "")
            self.time_edit.setText(self.book.time_display)
            self.files_edit.setText(str(self.book.tracks) if self.book.tracks else "")
            self.size_edit.setText(self.book.size_display if self.book.size_mb else "")
            self.bitrate_edit.setText(
                str(self.book.bitrate) if self.book.bitrate else ""
            )
            format_value = (self.book.file_format or "").lower()
            if format_value:
                idx = self.format_combo.findData(format_value)
                if idx >= 0:
                    self.format_combo.setCurrentIndex(idx)
                else:
                    self.format_combo.setCurrentIndex(-1)
            else:
                self.format_combo.setCurrentIndex(-1)
            self.path_edit.setText(self.book.path or "")
            self._show_location_error()
            self.source_edit.setText(self.book.source or "")
            if self.book.date_added:
                if isinstance(self.book.date_added, str):
                    self.added_edit.setText(self.book.date_added[:10])
                else:
                    self.added_edit.setText(self.book.date_added.strftime("%Y-%m-%d"))
            else:
                self.added_edit.setText("")
            self.listen_progress_edit.setText(self._format_listen_progress())
            self.want_to_read_checkbox.setChecked(bool(self.book.want_to_read))
            plot_text = canonicalize_plot_comments(self.book.comments or "")
            self._show_plot_text(plot_text)
            if self.book.read_date:
                read_date_value = self.book.read_date
                if isinstance(read_date_value, str):
                    try:
                        read_date_value = datetime.strptime(
                            read_date_value, "%Y-%m-%d"
                        ).date()
                    except ValueError:
                        read_date_value = None
                if read_date_value:
                    qdate = QDate(
                        read_date_value.year, read_date_value.month, read_date_value.day
                    )
                    self.read_date.setDate(qdate)
                else:
                    if not getattr(self, "_read_date_is_masked", False):
                        set_classic_date_blank(self.read_date)
                    else:
                        self.read_date.setDate(self._null_read_date)
            else:
                if not getattr(self, "_read_date_is_masked", False):
                    set_classic_date_blank(self.read_date)
                else:
                    self.read_date.setDate(self._null_read_date)
            # Store original values from book for change tracking
            self._original_author = self.book.author_name or ""
            self._original_series = self.book.series_name or ""
            self._original_genre = self.book.genre_name or ""
        finally:
            self._loading_fields = False
            self.setUpdatesEnabled(True)
        self._update_header_card()
        self._update_preview_button_state()

    def _check_combo_change(
        self, field_name: str, combo: QComboBox, original_value: str, query_obj
    ):
        """
        Check if a combo box value changed to a new (non-existing) value.
        Called on focusOut for author, series, genre combos.
        Shows Yes/No dialog - if No, reverts to original value.
        """
        current_text = combo.currentText().strip()

        # Skip if empty, unchanged, or "None" (clear option)
        if not current_text or current_text == original_value:
            return

        # Check if this value exists in the database
        existing = query_obj.get_by_name(current_text)
        if existing:
            self._set_original_combo_value(field_name, current_text)
            return  # Value exists, no warning needed

        # Value is new - ask Yes/No
        msg = (
            f"'{current_text}' is a new {field_name}.\n\nCreate this new {field_name}?"
        )
        reply = exec_styled_message_box(
            self,
            self.scaler.get_scaled_size(20),
            icon=QMessageBox.Question,
            title=f"New {field_name}",
            text=msg,
            buttons=QMessageBox.Yes | QMessageBox.No,
            default_button=QMessageBox.No,
        )

        if reply != QMessageBox.Yes:
            # Revert to original value
            combo.setEditText(original_value)
            return

        self._set_original_combo_value(field_name, current_text)

    def _set_original_combo_value(self, field_name: str, value: str):
        """Update original text snapshot to avoid repeated 'new value' prompts."""
        if field_name == "Author":
            self._original_author = value
        elif field_name == "Series":
            self._original_series = value
        elif field_name == "Genre":
            self._original_genre = value

    def on_save(self):
        """Save book data with mandatory sanitization (title, author, genre, series, reader)."""
        if self.time_edit.hasFocus():
            self._normalize_time_on_focus_out()

        from src.core.validator import ImportValidator

        validator = ImportValidator()
        # Collect all editable fields to sanitize
        book_dict = {
            "title": self.title_edit.text(),
            "author": self.author_combo.currentText(),
            "series": self.series_combo.currentText(),
            "genre": self.genre_combo.currentText(),
            "reader": self.reader_edit.text(),
        }
        # Sanitize all fields (ignore C: flags, silent correction)
        for field in ["title", "author", "series", "genre", "reader"]:
            temp = {field: book_dict[field]}
            validator.sanitize_metadata(temp)
            book_dict[field] = temp[field]
        # Ensure author field is sanitized even if user did not leave the field
        temp = {"author": book_dict["author"]}
        validator.sanitize_metadata(temp)
        book_dict["author"] = temp["author"]
        # Update UI fields with sanitized values
        self._loading_fields = True
        try:
            self.title_edit.setText(book_dict["title"])
            self.author_combo.setEditText(book_dict["author"])
            self.series_combo.setEditText(book_dict["series"])
            self.genre_combo.setEditText(book_dict["genre"])
            self.reader_edit.setText(book_dict["reader"])
        finally:
            self._loading_fields = False

        # Validate
        if not book_dict["title"]:
            exec_styled_message_box(
                self,
                self.scaler.get_scaled_size(20),
                icon=QMessageBox.Warning,
                title="Validation Error",
                text="Title is required.",
            )
            self.title_edit.setFocus()
            self.set_status("Title is required")
            return
        if not book_dict["author"]:
            exec_styled_message_box(
                self,
                self.scaler.get_scaled_size(20),
                icon=QMessageBox.Warning,
                title="Validation Error",
                text="Author is required.",
            )
            self.author_combo.setFocus()
            self.set_status("Author is required")
            return
        if not validate_year_spin(
            self.year_spin,
            self,
            restore_to=getattr(self.book, "year", None) or self.year_spin.minimum(),
        ):
            return
        if not validate_date_edit(
            self.read_date,
            self,
            allow_blank=True,
            null_date=self._null_read_date,
            disallow_future=True,
        ):
            return

        # Get or create author (confirmation already done on focusOut)
        author_id = self.author_queries.get_or_create(book_dict["author"])
        # Get or create series
        series_id = None
        if book_dict["series"]:
            series_id = self.series_queries.get_or_create(book_dict["series"])
        # Get or create genre
        genre_id = None
        if book_dict["genre"]:
            genre_id = self.genre_queries.get_or_create(book_dict["genre"])
        reader_text = book_dict["reader"]
        # Get collection
        collection_id = self.collection_combo.currentData()
        if collection_id is None:
            exec_styled_message_box(
                self,
                self.scaler.get_scaled_size(14),
                icon=QMessageBox.Warning,
                title="Missing Collection",
                text="Please select a collection before saving.",
            )
            self.collection_combo.setFocus()
            return
        self.book.collection_id = collection_id

        # Parse time with normalization
        time_text = self.time_edit.text().strip()
        time_hours = 0
        time_minutes = 0
        if time_text:
            normalized_time = self._normalize_time_text(time_text)
            if normalized_time:
                try:
                    parts = normalized_time.split(":")
                    time_hours = int(parts[0])
                    time_minutes = int(parts[1])
                except (ValueError, IndexError):
                    pass

        # Get read date
        read_date = None
        if getattr(self, "_read_date_is_masked", False):
            read_date = self.read_date.validated_date()
        elif self.read_date.date() != self._null_read_date:
            qdate = self.read_date.date()
            read_date = datetime(qdate.year(), qdate.month(), qdate.day()).date()

        stored_read_date = None if self.is_new else self._stored_read_date()
        read_date_note = ""
        clear_listen_for_read_date = False
        if read_date != stored_read_date:
            # The prompt takes focus from the date field; its focus-out commit must not prompt again.
            self._committing_read_date = True
            try:
                confirmed = self._confirm_read_date_change(book_dict["title"], read_date)
            finally:
                self._committing_read_date = False
            if confirmed:
                clear_listen_for_read_date = read_date is not None
            else:
                read_date = stored_read_date
                self._revert_read_date(stored_read_date)
                read_date_note = " Read date not changed."

        year_value = self.year_spin.value()
        year_value = None if year_value == self.year_spin.minimum() else year_value
        series_number = self._series_number_from_field()
        self._set_series_number_field(series_number)

        # Removed legacy normalization methods (_to_proper_case, _is_proper_case_enabled, _normalize_name_field)
        self.book.year = year_value
        self.book.series_number = series_number
        self.book.title = book_dict["title"]
        self.book.author_name = book_dict["author"]
        self.book.author_id = author_id
        self.book.series_id = series_id
        self.book.genre_id = genre_id
        self.book.collection_id = collection_id
        self.book.reader = reader_text
        self.book.time_hours = time_hours
        self.book.time_minutes = time_minutes
        # The following assignments must come after tracks, size_mb, bitrate, file_format, source_text, path_text are defined
        # (moved below after those variables are set)

        # Parse files, bitrate, size, format, source, path
        tracks = 0
        files_text = self.files_edit.text().strip()
        if files_text:
            try:
                tracks = int(files_text)
            except ValueError:
                tracks = 0

        bitrate = 0
        bitrate_text = self.bitrate_edit.text().strip()
        if bitrate_text:
            try:
                bitrate = int(bitrate_text)
            except ValueError:
                bitrate = 0

        size_mb = 0.0
        size_text = self.size_edit.text().strip()
        if size_text:
            try:
                size_mb = float(size_text)
            except ValueError:
                size_mb = 0.0

        file_format = ""
        if self.format_combo.currentIndex() >= 0:
            file_format = self.format_combo.currentData() or ""
        source_text = self.source_edit.text().strip()
        path_text = self.path_edit.text().strip()

        self.book.tracks = tracks
        self.book.size_mb = size_mb
        self.book.bitrate = bitrate
        self.book.file_format = file_format
        self.book.source = source_text
        self.book.path = path_text
        self.book.comments = canonicalize_plot_comments(self.comments_edit.toPlainText())
        self.book.read_date = read_date
        if read_date is not None:
            self.want_to_read_checkbox.blockSignals(True)
            self.want_to_read_checkbox.setChecked(False)
            self.want_to_read_checkbox.blockSignals(False)
        self.book.want_to_read = self.want_to_read_checkbox.isChecked()
        if clear_listen_for_read_date:
            self.book.listen_position_ms = None
            self.book.listen_file_name = ""
            self.listen_progress_edit.clear()

        # Save to database
        try:
            if self.is_new:
                self.book.date_added = datetime.now()
                if not self.book.source:
                    self.book.source = "Manual Entry"
                book_id = self.book_queries.insert(self.book)
                self.book.book_id = book_id
                self.is_new = False
                self.set_status("Book added successfully" + read_date_note)
            else:
                self.book_queries.update(self.book)
                # Update the book in books_list
                if self.books_list and 0 <= self.current_index < len(self.books_list):
                    self.books_list[self.current_index] = self.book
                self.set_status("Book updated successfully" + read_date_note)

            self._data_was_changed = True
            if self.book.book_id is not None:
                self._books_touched_in_session.add(int(self.book.book_id))

            # Clear dirty and update original values (don't close window)
            self._clear_dirty(preserve_status=True)
            self._original_author = self.author_combo.currentText()
            self._original_series = self.series_combo.currentText()
            self._original_genre = self.genre_combo.currentText()
            self.setWindowTitle("Book Details")

            # Switch back to view mode (hide combos, show labels)
            self._show_view_labels()
            # Update labels with saved values
            self.author_label_display.setText(self.author_combo.currentText())
            self.series_label_display.setText(self.series_combo.currentText())
            self.genre_label_display.setText(self.genre_combo.currentText())
            self.collection_label_display.setText(self.collection_combo.currentText())
            self._update_header_card()
            saved_message = self.status_bar.currentMessage()
            if self._keep_edit_mode:
                self.on_edit_mode()
            # Show edit button, hide save button
            self._clear_dirty(preserve_status=True)
            self.set_status(saved_message)

            def _focus_title_and_announce():
                self.title_edit.setFocus()
                self.set_status(saved_message, announce=True)

            QTimer.singleShot(0, _focus_title_and_announce)

        except Exception as e:
            self.set_status("Error saving book")
            exec_styled_message_box(
                self,
                self.scaler.get_scaled_size(20),
                icon=QMessageBox.Critical,
                title="Error",
                text=f"Error saving book: {str(e)}",
            )

    def on_delete(self):
        """Delete book, with confirmation dialog using standardized message box."""
        if not self.book or not self.book.book_id:
            return

        # Prepare accessible title/author for dialogs
        book_title = self.book.title or "(Untitled)"
        # Prefer denormalized author_name, fallback to author_id if needed
        author_name = getattr(self.book, "author_name", None) or ""
        if not author_name and hasattr(self, "author_combo"):
            author_name = self.author_combo.currentText().strip() or "(Unknown author)"
        if not author_name:
            author_name = "(Unknown author)"

        # Confirm delete using standardized message box
        confirm_text = (
            f"Are you sure you want to delete this book?\n\n"
            f"Title: {book_title}\nAuthor: {author_name}"
        )
        reply = exec_styled_message_box(
            self,
            self.scaler.get_scaled_size(20),
            icon=QMessageBox.Question,
            title="Confirm Delete",
            text=confirm_text,
            buttons=QMessageBox.Yes | QMessageBox.No,
            default_button=QMessageBox.No,
            button_icon_roles=MESSAGE_BOX_DELETE_CONFIRM_ICONS,
        )
        if reply != QMessageBox.Yes:
            self.set_status("Delete canceled.")
            return
        try:
            deleted_index = self.current_index
            self.book_queries.delete(self.book.book_id)
            self._data_was_changed = True

            # Remove from books_list and navigate
            if self.books_list:
                self.books_list.pop(deleted_index)

                if len(self.books_list) == 0:
                    # No more books - close the window
                    exec_styled_message_box(
                        self,
                        self.scaler.get_scaled_size(20),
                        icon=QMessageBox.Information,
                        title="Success",
                        text=f"Book deleted. No more books.\n\nTitle: {book_title}\nAuthor: {author_name}",
                    )
                    self.set_status("Book deleted. No more books")
                    super().reject()
                    return
                elif deleted_index >= len(self.books_list):
                    # Was last book, move back one
                    self.current_index = len(self.books_list) - 1
                # else: stay at same index (now points to next book)

                self.book = self.books_list[self.current_index]
                self.is_new = False
                self.load_book_data()
                self._clear_dirty()
                self.update_navigation_state()
                self.setWindowTitle("Book Details")
                exec_styled_message_box(
                    self,
                    self.scaler.get_scaled_size(20),
                    icon=QMessageBox.Information,
                    title="Success",
                    text=f"Book deleted successfully!\n\nTitle: {book_title}\nAuthor: {author_name}",
                )
                self.set_status("Book deleted successfully")
                QTimer.singleShot(0, self.title_edit.setFocus)
            else:
                exec_styled_message_box(
                    self,
                    self.scaler.get_scaled_size(20),
                    icon=QMessageBox.Information,
                    title="Success",
                    text=f"Book deleted successfully!\n\nTitle: {book_title}\nAuthor: {author_name}",
                )
                self.set_status("Book deleted successfully")
                super().reject()
        except Exception as e:
            self.set_status("Error deleting book")
            exec_styled_message_box(
                self,
                self.scaler.get_scaled_size(20),
                icon=QMessageBox.Critical,
                title="Error",
                text=f"Error deleting book: {str(e)}",
            )

    def on_new(self):
        """
        bd#4: Clear form for new book entry.
        Resets all fields and switches to 'new book' mode.
        """
        # Reset book object
        self.book = Book()
        self.is_new = True

        # Load combos and switch to edit mode (show combos, hide labels)
        self.load_combos()
        self._hide_view_labels()

        # Clear form fields
        self._reset_new_fields()
        self._update_header_card()

        # Update window title
        self.setWindowTitle("New Book")

        # Update button states
        self.delete_button.setVisible(False)
        self._update_save_button_visibility()  # bd#6: Show save for new book

        # Focus title field
        self.title_edit.setFocus()
        self.set_status("")

    def on_edit_mode(self):
        """
        Switch from view mode to edit mode.
        Loads combo boxes and shows them for editing.
        """
        # Load combo data (this is the slow part - only done when needed)
        self.load_combos()

        # Switch from labels to combos and unlock all fields
        self._in_edit_mode = True
        self._hide_view_labels()

        # Now set combo values using the fast index maps
        # PHASE 2 OPTIMIZATION: Block signals to prevent slow event cascades
        self._loading_fields = True
        try:
            self.author_combo.blockSignals(True)
            idx = self._author_index_map.get(self.book.author_id, -1)
            if idx >= 0:
                self.author_combo.setCurrentIndex(idx)
            self.author_combo.blockSignals(False)

            self.series_combo.blockSignals(True)
            if self.book.series_id:
                idx = self._series_index_map.get(self.book.series_id, -1)
                if idx >= 0:
                    self.series_combo.setCurrentIndex(idx)
            else:
                self.series_combo.setCurrentIndex(-1)
                self.series_combo.clearEditText()
            self.series_combo.blockSignals(False)

            self.genre_combo.blockSignals(True)
            if self.book.genre_id:
                idx = self._genre_index_map.get(self.book.genre_id, -1)
                if idx >= 0:
                    self.genre_combo.setCurrentIndex(idx)
            else:
                self.genre_combo.setCurrentIndex(-1)
                self.genre_combo.clearEditText()
            self.genre_combo.blockSignals(False)

            self.collection_combo.blockSignals(True)
            if self.book.collection_id:
                idx = self._collection_index_map.get(self.book.collection_id, -1)
                if idx >= 0:
                    self.collection_combo.setCurrentIndex(idx)
            else:
                self.collection_combo.setCurrentIndex(-1)
            self.collection_combo.blockSignals(False)
        finally:
            self._loading_fields = False

        # Hide edit button in edit mode, show save instead
        self.new_button.setVisible(False)
        self.delete_button.setVisible(False)
        self.edit_button.setVisible(False)
        self.save_button.setVisible(True)
        self.get_web_details_button.setVisible(False)
        self._update_preview_button_state()
        self._sync_series_number_tab()

        # Focus the title field (most logical starting point for editing)
        self.title_edit.setFocus()

    def _show_view_labels(self):
        """Show view labels and hide combos for fast display mode."""
        self.author_field_stack.setCurrentWidget(self.author_label_display)
        self.series_field_stack.setCurrentWidget(self.series_label_display)
        self.genre_field_stack.setCurrentWidget(self.genre_label_display)
        self.collection_field_stack.setCurrentWidget(self.collection_label_display)
        self._in_edit_mode = False
        self._sync_view_edit_focus_policies()
        self._sync_series_number_tab()
        # Make other fields read-only in view mode
        self._set_fields_read_only(True)

    def _hide_view_labels(self):
        """Hide view labels and show combos for edit mode."""
        self._in_edit_mode = True
        self.author_field_stack.setCurrentWidget(self.author_combo)
        self.series_field_stack.setCurrentWidget(self.series_combo)
        self.genre_field_stack.setCurrentWidget(self.genre_combo)
        self.collection_field_stack.setCurrentWidget(self.collection_combo)
        self._sync_view_edit_focus_policies()
        # Make other fields editable in edit mode
        self._set_fields_read_only(False)

    def _sync_view_edit_focus_policies(self):
        """In view mode Tab must skip the hidden combos so they do not mark dirty."""
        if getattr(self, "_in_edit_mode", False):
            label_policy = Qt.NoFocus
            combo_policy = Qt.StrongFocus
        else:
            label_policy = Qt.StrongFocus
            combo_policy = Qt.NoFocus
        for label in (
            self.author_label_display,
            self.series_label_display,
            self.genre_label_display,
            self.collection_label_display,
        ):
            label.setFocusPolicy(label_policy)
        for combo in (
            self.author_combo,
            self.series_combo,
            self.genre_combo,
            self.collection_combo,
        ):
            combo.setFocusPolicy(combo_policy)
            line = combo.lineEdit()
            if line is not None:
                line.setFocusPolicy(combo_policy)
        # Rebuild tab order so Tab never visits the hidden stack page.
        if getattr(self, "_in_edit_mode", False):
            edit_tab_order = self._edit_mode_tab_order()
            for index, widget in enumerate(edit_tab_order):
                self.setTabOrder(
                    widget, edit_tab_order[(index + 1) % len(edit_tab_order)]
                )
        else:
            view_tab_order = self._view_mode_tab_order()
            for index, widget in enumerate(view_tab_order):
                self.setTabOrder(
                    widget, view_tab_order[(index + 1) % len(view_tab_order)]
                )

    def _view_mode_tab_order(self):
        read_date_stops = (
            self.read_date.parts()
            if getattr(self, "_read_date_is_combo", False)
            else (self.read_date,)
        )
        return (
            self.title_edit,
            self.author_label_display,
            self.series_label_display,
            self.series_number_edit,
            self.genre_label_display,
            self.plot_stack,
            self.cover_label,
            self.year_spin,
            self.time_edit,
            self.listen_progress_edit,
            self.clear_listen_progress_button,
            self.files_edit,
            self.format_combo,
            self.bitrate_edit,
            self.reader_edit,
            self.collection_label_display,
            *read_date_stops,
            self.clear_read_date_button,
            self.want_to_read_checkbox,
            self.size_edit,
            self.source_edit,
            self.added_edit,
            self.path_edit,
            self.new_button,
            self.edit_button,
            self.save_button,
            self.delete_button,
            self.get_web_details_button,
            self.preview_button,
            self.send_book_button,
        )

    def _edit_mode_tab_order(self):
        read_date_stops = (
            self.read_date.parts()
            if getattr(self, "_read_date_is_combo", False)
            else (self.read_date,)
        )
        order = [
            self.title_edit,
            self.author_combo,
            self.series_combo,
            self.series_number_edit,
            self.genre_combo,
            self.comments_edit,
            self.cover_label,
            self.year_spin,
            self.time_edit,
            self.listen_progress_edit,
            self.clear_listen_progress_button,
            self.files_edit,
            self.format_combo,
            self.bitrate_edit,
            self.reader_edit,
            self.collection_combo,
            *read_date_stops,
            self.clear_read_date_button,
            self.want_to_read_checkbox,
            self.size_edit,
            self.source_edit,
            self.added_edit,
            self.path_edit,
            self.browse_path_button,
        ]
        if self.errors_edit is not None:
            order.append(self.errors_edit)
        order.append(self.save_button)
        return tuple(order)

    def focusNextPrevChild(self, next_widget):
        """Route Tab through the visible field page in either mode."""
        if self._route_tab_focus(next_widget):
            return True
        return super().focusNextPrevChild(next_widget)

    def _route_tab_focus(self, forward, source=None):
        order = (
            self._edit_mode_tab_order()
            if getattr(self, "_in_edit_mode", False)
            else self._view_mode_tab_order()
        )
        current = self.focusWidget()
        current_index = next(
            (
                index
                for index, widget in enumerate(order)
                if current in (widget, widget.focusProxy())
                or (
                    source is not None
                    and source in (widget, widget.focusProxy())
                )
            ),
            None,
        )
        if current_index is not None:
            direction = 1 if forward else -1
            for offset in range(1, len(order)):
                target = order[(current_index + direction * offset) % len(order)]
                if (
                    target is current
                    or not target.isVisibleTo(self)
                    or not target.isEnabled()
                    or not target.focusPolicy() & Qt.TabFocus
                ):
                    continue
                target.setFocus(Qt.TabFocusReason)
                return True
        return False

    def _set_read_date_tab_order(self, before):
        """Tab from ``before`` through the read date, Clear, then Want to read.

        Qt's setTabOrder on the date boxes' container skips Month and Day,
        so each box is chained by itself.
        """
        if getattr(self, "_read_date_is_combo", False):
            parts = self.read_date.parts()
        else:
            parts = (self.read_date,)
        chain = (before, *parts, self.clear_read_date_button, self.want_to_read_checkbox)
        for first, second in zip(chain, chain[1:]):
            self.setTabOrder(first, second)

    def _set_fields_read_only(self, read_only: bool):
        """Set all non-combo fields to read-only or editable."""
        # Title
        self.title_edit.setReadOnly(read_only)
        # Plot/Comments
        self.comments_edit.setReadOnly(read_only)
        if read_only:
            restored_plot = canonicalize_plot_comments(self.comments_edit.toPlainText())
            set_navigable_plain_text(self.comments_edit, restored_plot)
            self.plot_review.set_plot_text(restored_plot)
            self.plot_stack.setCurrentWidget(self.plot_review)
            self.plot_stack.setFocusProxy(self.plot_review)
        else:
            self.plot_stack.setCurrentWidget(self.comments_edit)
            self.plot_stack.setFocusProxy(self.comments_edit)
        # Year
        self.year_spin.setReadOnly(read_only)
        self.series_number_edit.setReadOnly(read_only)
        self.series_number_edit.setAccessibleDescription(
            ""
            if read_only
            else "Type a number such as 3 or 6.5, or leave blank."
        )
        # Time
        self.time_edit.setReadOnly(read_only)
        # Reader
        self.reader_edit.setReadOnly(read_only)
        # Read date stays editable in view mode (like Want to read). Clear stays on.
        if not getattr(self, "_read_date_is_combo", False):
            self.read_date.setReadOnly(False)
        self.clear_read_date_button.setEnabled(True)
        if getattr(self, "clear_listen_progress_button", None) is not None:
            self.clear_listen_progress_button.setEnabled(not self.is_new)
        # Files
        self.files_edit.setReadOnly(read_only)
        # Bitrate
        self.bitrate_edit.setReadOnly(read_only)
        # Size
        self.size_edit.setReadOnly(read_only)
        # Path
        self.path_edit.setReadOnly(read_only)
        if getattr(self, "browse_path_button", None) is not None:
            self.browse_path_button.setEnabled(not read_only)
            self.browse_path_button.setVisible(not read_only)
        # Source
        self.source_edit.setReadOnly(read_only)
        # Added date is maintained by the app when the book is saved.
        self.added_edit.setReadOnly(True)

    def _focus_plot(self):
        """Focus plot line list in view mode or editor in edit mode."""
        if self.plot_stack.currentWidget() is self.plot_review:
            self.plot_review.setFocus()
        else:
            self.comments_edit.setFocus()

    def _focus_author(self):
        """Focus author - view label in view mode, combo in edit mode."""
        if self.author_label_display.isVisible():
            self.author_label_display.setFocus()
        else:
            self.author_combo.setFocus()

    def _focus_series(self):
        """Focus series - view label in view mode, combo in edit mode."""
        if self.series_label_display.isVisible():
            self.series_label_display.setFocus()
        else:
            self.series_combo.setFocus()

    def _focus_genre(self):
        """Focus genre - view label in view mode, combo in edit mode."""
        if self.genre_label_display.isVisible():
            self.genre_label_display.setFocus()
        else:
            self.genre_combo.setFocus()

    def _focus_collection(self):
        """Focus collection - view label in view mode, combo in edit mode."""
        if self.collection_label_display.isVisible():
            self.collection_label_display.setFocus()
        else:
            self.collection_combo.setFocus()

    def _apply_new_defaults(self):
        """Apply defaults for new entries without auto-selecting choices."""
        # Only set source field here; collection logic moved to _reset_new_fields
        if not self.source_edit.text().strip():
            self.source_edit.setText(getpass.getuser())

    def _reset_new_fields(self):
        """Reset all editable fields for a new book without prepopulation, suppressing dirty tracking."""
        self._loading_fields = True
        try:
            self.title_edit.clear()
            # Clear view labels (QLineEdit widgets)
            self.author_label_display.clear()
            self.series_label_display.clear()
            self.genre_label_display.clear()
            self.collection_label_display.clear()
            # Clear combos
            self.author_combo.setCurrentIndex(-1)
            self.author_combo.clearEditText()
            self.year_spin.setValue(self.year_spin.minimum())
            self.series_number_edit.clear()
            self.series_combo.setCurrentIndex(-1)
            self.series_combo.clearEditText()
            self.genre_combo.setCurrentIndex(-1)
            self.genre_combo.clearEditText()
            self.reader_edit.clear()
            self.time_edit.clear()
            self.files_edit.clear()
            self.size_edit.clear()
            self.bitrate_edit.clear()
            self.format_combo.setCurrentIndex(-1)
            self.path_edit.clear()
            self.source_edit.clear()
            self.added_edit.setText("")
            self.listen_progress_edit.clear()
            self.want_to_read_checkbox.setChecked(False)
            self.book.want_to_read = False
            self.book.listen_position_ms = None
            self.book.listen_file_name = ""
            self.comments_edit.clear()
            self.plot_review.clear()
            if not getattr(self, "_read_date_is_masked", False):
                set_classic_date_blank(self.read_date)
            else:
                self.read_date.setDate(self._null_read_date)
            if self.current_collection_id is not None:
                idx = self.collection_combo.findData(self.current_collection_id)
                if idx >= 0:
                    self.collection_combo.setCurrentIndex(idx)
                else:
                    self.collection_combo.setCurrentIndex(-1)
            else:
                if self.collection_combo.count() == 1:
                    self.collection_combo.setCurrentIndex(0)
                else:
                    self.collection_combo.setCurrentIndex(-1)
            self._apply_new_defaults()
            self.reader_edit.setText("")
        finally:
            self._loading_fields = False
        self._show_book_cover()
        self._update_preview_button_state()

    def _on_path_edit_changed(self):
        self._mark_dirty(self.path_edit)
        if getattr(self, "_loading_fields", False):
            return
        self._update_preview_button_state()

    def _show_location_error(self) -> None:
        """Show the Check Book Locations error for the book on this screen."""
        edit = getattr(self, "errors_edit", None)
        if edit is None:
            return
        text = ""
        parent = self.owner_widget
        book_id = getattr(self.book, "book_id", None)
        for row in getattr(parent, "_scan_rows_all", None) or []:
            if getattr(row, "book_id", None) != book_id:
                continue
            text = (getattr(row, "reason", "") or "").strip()
            if not text and (
                getattr(row, "problem", "") == "incorrect"
                or getattr(row, "status", "") == "Incorrect"
            ):
                text = "Incorrect"
            break
        edit.setPlainText(text)
        if text:
            edit.setAccessibleDescription(text)

    def on_browse_path(self):
        """Pick a folder or audio file for books.path (edit/new mode only)."""
        from pathlib import Path

        from src.core.library_root import (
            IMPORT_DEFAULT_DIRECTORY_KEY,
            browse_start_directory,
            path_is_under_root,
        )
        from src.core.tag_reader import TagReader

        if getattr(self, "browse_path_button", None) is None:
            return
        if not self.browse_path_button.isEnabled() or not self.browse_path_button.isVisible():
            return

        current = self.path_edit.text().strip()
        try:
            prefs = app_settings().value(IMPORT_DEFAULT_DIRECTORY_KEY, "", type=str)
        except TypeError:
            prefs = app_settings().value(IMPORT_DEFAULT_DIRECTORY_KEY, "")
        prefs = (prefs or "").strip()
        root = self._preview_collection_root()
        start_dir = browse_start_directory(
            current,
            root,
            prefs,
        )
        if self._keep_edit_mode:
            from src.core.library_root import author_folder_in_collection

            author_dir = author_folder_in_collection(
                root, self._preview_author_name()
            )
            if author_dir:
                start_dir = author_dir

        current_p = Path(current) if current else None
        if current_p is not None and current_p.is_file():
            audio_exts = " ".join(
                f"*{ext}" for ext in sorted(TagReader.SUPPORTED_EXTENSIONS)
            )
            audio_filters = f"Audio Files ({audio_exts});;All Files (*.*)"
            selected, _ = QFileDialog.getOpenFileName(
                self,
                "Select Audio File",
                start_dir or current,
                audio_filters,
            )
        else:
            selected = QFileDialog.getExistingDirectory(
                self,
                "Select Book Folder",
                start_dir,
            )
        if not selected:
            self.browse_path_button.setFocus(Qt.TabFocusReason)
            return

        self.path_edit.setText(selected)
        self._mark_dirty(self.path_edit)
        self._update_preview_button_state()
        root = self._preview_collection_root().strip()
        if root and not path_is_under_root(selected, root):
            self.set_status(
                "Path updated. Not under the collection folder.",
                announce=True,
            )
        else:
            self.set_status("Path updated.", announce=True)
        self.browse_path_button.setFocus(Qt.TabFocusReason)

    def _preview_source(self):
        """Resolve one playable file once for Listen availability and cover art."""
        from src.core.audio_launcher import resolve_preview_source

        key = (
            self.path_edit.text() if hasattr(self, "path_edit") else "",
            self._preview_collection_root(),
            self._preview_import_dir(),
            self._preview_author_name(),
            self._preview_book_title(),
            self._preview_series_name(),
            self._preview_collection_name(),
            self._preview_series_number(),
        )
        if key != self._preview_source_cache_key:
            self._preview_source_cache_key = key
            self._preview_source_cache = resolve_preview_source(
                key[0],
                collection_root=key[1],
                import_dir=key[2],
                author_name=key[3],
                book_title=key[4],
                series_name=key[5],
                collection_name=key[6],
                series_number=key[7],
            )
        return self._preview_source_cache

    def _preview_collection_name(self) -> str:
        combo = getattr(self, "collection_combo", None)
        if combo is not None and combo.currentData() is not None:
            return combo.currentText().strip()
        return (getattr(self.book, "collection_name", "") or "").strip()

    def _show_found_book_path(self) -> None:
        """Show a path Listen found under the collection folder and saved."""
        saved = (getattr(self.book, "path", "") or "").strip() if self.book else ""
        if not saved or not hasattr(self, "path_edit"):
            return
        if self.path_edit.text().strip() == saved:
            return
        self.path_edit.setText(saved)
        self._data_was_changed = True

    def _show_filled_file_stats(self) -> None:
        """Show length, files, size, and bitrate Listen read from the audio files."""
        if not self.book or not hasattr(self, "files_edit"):
            return
        values = (
            (self.time_edit, self.book.time_display if (self.book.time_hours or self.book.time_minutes) else ""),
            (self.files_edit, str(self.book.tracks) if self.book.tracks else ""),
            (self.size_edit, self.book.size_display if self.book.size_mb else ""),
            (self.bitrate_edit, str(self.book.bitrate) if self.book.bitrate else ""),
        )
        changed = False
        self._loading_fields = True
        try:
            for edit, text in values:
                if text and edit.text().strip() != text:
                    edit.setText(text)
                    changed = True
        finally:
            self._loading_fields = False
        if changed:
            self._data_was_changed = True

    def _preview_book_title(self) -> str:
        if hasattr(self, "title_edit"):
            return self.title_edit.text().strip()
        return ""

    def _listen_blocked_by_edit(self) -> bool:
        """Listen waits for a new book to be saved or for unsaved edits to be saved."""
        if self.is_new:
            return True
        return bool(getattr(self, "_in_edit_mode", False)) and bool(
            getattr(self, "_dirty", False)
        )

    def _update_preview_button_state(self):
        in_edit = bool(getattr(self, "_in_edit_mode", False)) or bool(self.is_new)
        target = None if in_edit else self._preview_source()
        available = bool(target is not None and target.path is not None)
        can_browse = bool(
            target is not None
            and target.browse_dir
            and getattr(self.book, "book_id", None) is not None
        )
        self.preview_button.setVisible(not in_edit)
        self.preview_button.setEnabled(available or can_browse)
        self.send_book_button.setVisible(SEND_SUPPORTED and not in_edit)
        self.send_book_button.setEnabled(not in_edit and bool(getattr(self.book, "book_id", None)))
        if hasattr(self, "send_book_shortcut"):
            self.send_book_shortcut.setEnabled(self.send_book_button.isEnabled())
        if in_edit:
            self.preview_button.setAccessibleDescription(
                "Listen is unavailable while editing. Save or cancel first."
            )
        elif available:
            self.preview_button.setAccessibleDescription(
                "Listen to this book inside AbCS"
            )
        elif can_browse:
            self.preview_button.setAccessibleDescription(
                "Book folder not found. Listen offers to browse for it"
            )
        else:
            reason = (getattr(target, "error", "") or "").strip()
            self.preview_button.setAccessibleDescription(
                f"Listen is unavailable. {reason}"
                if reason
                else "Listen is unavailable because the path is missing or has no playable file."
            )
        if not in_edit:
            self._show_book_cover(target)

    def _cover_side(self) -> int:
        return self.scaler.get_scaled_size(120)

    def _format_listen_progress(self) -> str:
        """Show the saved listening progress as a percentage when available."""
        ms = getattr(self.book, "listen_position_ms", None)
        if ms is None:
            return ""
        try:
            book_hours = int(getattr(self.book, "time_hours", 0) or 0)
            book_minutes = int(getattr(self.book, "time_minutes", 0) or 0)
        except (TypeError, ValueError):
            book_hours = 0
            book_minutes = 0
        total_ms = (book_hours * 3600 + book_minutes * 60) * 1000
        listen_file = (getattr(self.book, "listen_file_name", "") or "").strip()
        playlist = None
        if listen_file or total_ms <= 0:
            from src.core.audio_launcher import resolve_preview_playlist

            key = (
                self.path_edit.text(),
                self._preview_collection_root(),
                self._preview_import_dir(),
                listen_file,
                self._preview_author_name(),
                self._preview_book_title(),
                self._preview_series_name(),
                self._preview_series_number(),
            )
            if key != getattr(self, "_listen_playlist_cache_key", None):
                self._listen_playlist_cache_key = key
                self._listen_playlist_cache = resolve_preview_playlist(
                    key[0],
                    collection_root=key[1],
                    import_dir=key[2],
                    listen_file_name=key[3],
                    author_name=key[4],
                    book_title=key[5],
                    series_name=key[6],
                    series_number=key[7],
                )
            playlist = self._listen_playlist_cache
            if playlist.error or not playlist.files:
                playlist = None
        if total_ms > 0:
            elapsed_ms = max(int(ms), 0)
            if playlist is not None and listen_file:
                from src.core.audio_launcher import playlist_elapsed_ms

                current_index = next(
                    (
                        index
                        for index, path in enumerate(playlist.files)
                        if path.name.casefold() == listen_file.casefold()
                    ),
                    None,
                )
                if current_index is not None:
                    elapsed_ms = playlist_elapsed_ms(
                        playlist.files, current_index, elapsed_ms
                    )
            percent = min(100, int(round(100.0 * elapsed_ms / total_ms)))
            return f"{percent}%"
        elif playlist is not None:
            current_index = next(
                (
                    index
                    for index, path in enumerate(playlist.files)
                    if path.name.casefold() == listen_file.casefold()
                ),
                0,
            )
            percent = int(round(100.0 * (current_index + 1) / len(playlist.files)))
            return f"{percent}%"
        return ""

    def _placeholder_cover(self) -> QPixmap:
        """Missing-cover picture. graphics/no_book_cover_512x512.png."""
        from src.accessibility.graphics_paths import resolve_graphics_path

        pixmap = QPixmap(resolve_graphics_path("no_book_cover_512x512.png"))
        if pixmap.isNull():
            return QPixmap()
        side = self._cover_side()
        return pixmap.scaled(
            side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )

    def _show_book_cover(self, target=None) -> None:
        """Show cached embedded art, or the placeholder while the file is read."""
        from src.core.audio_launcher import read_embedded_cover

        if not hasattr(self, "cover_label"):
            return
        side = self._cover_side()
        self.cover_label.setFixedSize(side, side)
        target_path = target.path if target is not None else None
        cache_key = (str(target_path) if target_path is not None else "", side)
        if cache_key != self._cover_cache_key:
            self._cover_cache_key = cache_key
            self._cover_cache_data = None
            if target_path is not None:
                self._start_cover_read(cache_key, target_path, read_embedded_cover)
        self._apply_cover_pixmap(self._cover_cache_data)

    def _start_cover_read(self, cache_key, path, reader) -> None:
        """Read cover art off the UI thread; slow USB drives can take seconds."""
        result = {}

        def _read() -> None:
            try:
                result["data"] = reader(path)
            except Exception:
                result["data"] = None

        thread = threading.Thread(target=_read, name="abcs-cover-read", daemon=True)
        self._cover_read = (cache_key, thread, result)
        thread.start()
        self._cover_poll_timer.start()

    def _poll_cover_read(self) -> None:
        pending = self._cover_read
        if pending is None:
            self._cover_poll_timer.stop()
            return
        cache_key, thread, result = pending
        if thread.is_alive():
            return
        self._cover_poll_timer.stop()
        self._cover_read = None
        if cache_key != self._cover_cache_key:
            return
        self._cover_cache_data = result.get("data")
        self._apply_cover_pixmap(self._cover_cache_data)

    def _cancel_cover_read(self) -> None:
        self._cover_poll_timer.stop()
        if self._cover_read is not None:
            self._cover_read = None
            self._cover_cache_key = None

    def _apply_cover_pixmap(self, data) -> None:
        side = self._cover_side()
        pixmap = QPixmap()
        has_art = False
        if data and pixmap.loadFromData(data):
            has_art = True
            pixmap = pixmap.scaled(
                side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
        if not has_art:
            pixmap = self._placeholder_cover()
            self.cover_label.setAccessibleName("No cover")
            self.cover_label.setAccessibleDescription("")
        else:
            self.cover_label.setAccessibleName("Book cover")
            self.cover_label.setAccessibleDescription("")
        self.cover_label.setPixmap(pixmap)
        self.cover_label.show()

    def _preview_import_dir(self) -> str:
        from src.core.library_root import IMPORT_DEFAULT_DIRECTORY_KEY

        try:
            prefs = app_settings().value(IMPORT_DEFAULT_DIRECTORY_KEY, "", type=str)
        except TypeError:
            prefs = app_settings().value(IMPORT_DEFAULT_DIRECTORY_KEY, "")
        return (prefs or "").strip()

    def _preview_collection_root(self) -> str:
        collection_id = None
        if hasattr(self, "collection_combo"):
            collection_id = self.collection_combo.currentData()
        if collection_id is None and getattr(self, "book", None) is not None:
            collection_id = self.book.collection_id
        if collection_id is None or not hasattr(self, "collection_queries"):
            return ""
        collection = self.collection_queries.get_by_id(collection_id)
        if collection is None:
            return ""
        return collection.root_path or ""

    def _preview_series_name(self) -> str:
        combo = getattr(self, "series_combo", None)
        label = getattr(self, "series_label_display", None)
        stack = getattr(self, "series_field_stack", None)
        if stack is not None and combo is not None and stack.currentWidget() is combo:
            return combo.currentText().strip()
        if label is not None and label.text().strip():
            return label.text().strip()
        if combo is not None:
            return combo.currentText().strip()
        return ""

    def _preview_series_number(self) -> str:
        if hasattr(self, "series_number_edit"):
            return self.series_number_edit.text().strip()
        return ""

    def _preview_author_name(self) -> str:
        combo = getattr(self, "author_combo", None)
        label = getattr(self, "author_label_display", None)
        stack = getattr(self, "author_field_stack", None)
        if stack is not None and combo is not None and stack.currentWidget() is combo:
            return combo.currentText().strip()
        if label is not None and label.text().strip():
            return label.text().strip()
        if combo is not None:
            return combo.currentText().strip()
        return ""

    def on_send_book(self):
        if self.is_new or self._listen_blocked_by_edit():
            self.set_status("Save the book before sending, or cancel your edits.", announce=True)
            return
        from src.ui.send_book_dialog import send_saved_book

        try:
            send_saved_book(self, self.book, self._preview_collection_root())
        finally:
            self.send_book_button.setFocus(Qt.TabFocusReason)

    def on_preview(self):
        from src.ui.preview_window import show_preview

        if self.is_new:
            self.set_status("Save the book before listening.", announce=True)
            return
        if self._listen_blocked_by_edit():
            self.set_status("Save or cancel edit before listening.", announce=True)
            return
        ok, message = show_preview(
            self,
            self.path_edit.text(),
            self.scaler,
            self.theme_manager,
            book_title=self.title_edit.text() if hasattr(self, "title_edit") else "",
            author_name=self._preview_author_name(),
            series_name=self._preview_series_name(),
            series_number=self._preview_series_number(),
            length_text=self.time_edit.text() if hasattr(self, "time_edit") else "",
            collection_root=self._preview_collection_root(),
            book=self.book if not self.is_new else None,
            db=self.db,
            collection_name=self._preview_collection_name(),
            narrator_name=self.reader_edit.text(),
        )
        self._show_found_book_path()
        self._show_filled_file_stats()
        if ok:
            if hasattr(self, "listen_progress_edit"):
                self.listen_progress_edit.setText(self._format_listen_progress())
            self.preview_button.setFocus(Qt.TabFocusReason)
            return
        if not message:
            self.set_status("Listen canceled. Book path not changed.", announce=True)
            self.preview_button.setFocus(Qt.TabFocusReason)
            return
        exec_styled_message_box(
            self,
            self.scaler.get_scaled_size(20),
            icon=QMessageBox.Warning,
            title="Listen",
            text=message,
        )
        self.set_status(message, announce=True)
        self.preview_button.setFocus(Qt.TabFocusReason)

    def on_get_web_details(self):
        """Open web book details window to fetch and review web metadata."""
        from PySide6.QtCore import QTimer

        if not self.book:
            self.set_status("No book selected for web lookup")
            return
        try:
            from src.ui.web_metadata import WebMetadataWindow
            from src.web.web_fetch_service import fetch_web_metadata_for_book

            fetch = fetch_web_metadata_for_book(self.book, parent=self, refresh=0)
            try:
                if fetch.canceled:
                    self.set_status(fetch.status_message, announce=True)
                    QTimer.singleShot(0, self.title_edit.setFocus)
                    return

                cleaned_web_data = fetch.cleaned_data
                web_data = fetch.raw_data
                if cleaned_web_data and WebMetadataWindow.web_data_offers_changes(
                    self.book, cleaned_web_data
                ):
                    web_window = WebMetadataWindow(
                        self.db,
                        self.book,
                        self.scaler,
                        self.theme_manager,
                        self,
                        refresh_callback=self.load_book_data,
                        web_data=web_data,
                    )
                    # Show Web Metadata before closing progress so JAWS does not
                    # speak Book Details between the two windows.
                    web_window.show()
                    web_window.raise_()
                    web_window.activateWindow()
                    fetch.dismiss_progress()
                    result = web_window.exec()
                    saved_message = getattr(web_window, "saved_message", "")
                    web_window.deleteLater()
                    if result == QDialog.Accepted:
                        self._data_was_changed = True
                        message = saved_message or "Web details applied successfully"
                        self.set_status(message)

                        def _focus_plot_then_announce():
                            # Focus first: moving focus after announcing cuts the speech off.
                            self._focus_plot()
                            self.set_status(message, announce=True)

                        QTimer.singleShot(0, _focus_plot_then_announce)
                else:
                    if fetch.errors:
                        status_msg = fetch.status_message
                        no_web_text = fetch.dialog_text
                    elif cleaned_web_data:
                        status_msg = "No new web information found for this book."
                        no_web_text = (
                            "Web sources were searched but no new information was found "
                            "for this book. Existing metadata is already up to date."
                        )
                    else:
                        status_msg = (
                            fetch.status_message or "No web data found for this book."
                        )
                        no_web_text = fetch.dialog_text or (
                            "No information found for this book in any web source."
                        )
                    fetch.dismiss_progress()
                    self.set_status(status_msg, announce=True)
                    exec_styled_message_box(
                        self,
                        self.scaler.get_scaled_size(20),
                        icon=QMessageBox.Information,
                        title=(
                            "Web Source Unavailable"
                            if "rate limited" in (status_msg or "").lower()
                            else "No Web Data Found"
                        ),
                        text=no_web_text,
                    )
                    QTimer.singleShot(0, self.title_edit.setFocus)
            finally:
                fetch.dismiss_progress()
        except Exception as e:
            import traceback

            traceback.print_exc()
            self.set_status(f"Error opening web details: {str(e)}")

    def _last_dirty_focus_target(self):
        """Last changed field that can take focus, else the title."""
        widget = self._last_dirty_widget
        if widget is not None and widget.isVisible() and widget.isEnabled():
            return widget
        return self.title_edit

    def _focus_after_prompt(self, widget):
        """Return focus to a field after a prompt, so the screen reader reads it."""
        if not self.isVisible():
            return
        widget.setFocus(Qt.TabFocusReason)

    def _focus_first_dirty_field(self):
        """Focus the first dirty field if any, else title_edit."""
        if self._first_dirty_widget:
            self._first_dirty_widget.setFocus()
        else:
            self.title_edit.setFocus()

    def _confirm_save_or_cancel(self, nav_callback):
        """Show unsaved changes popup for navigation. If Yes, save and navigate; if No, stay and focus dirty field."""
        from src.accessibility.icon_helper import get_app_icon

        msg_text = (
            "You have unsaved changes.\n\n"
            "Yes = Save and continue\n"
            "No = Stay and continue editing"
        )
        reply = exec_styled_message_box(
            self,
            self.scaler.get_scaled_size(20),
            icon=QMessageBox.Question,
            title="Unsaved Changes",
            text=msg_text,
            buttons=QMessageBox.Yes | QMessageBox.No,
            default_button=QMessageBox.No,
            button_texts={QMessageBox.Yes: "&Yes", QMessageBox.No: "&No"},
            window_icon=get_app_icon(),
            button_icon_roles=MESSAGE_BOX_UNSAVED_TWO_ICONS,
        )
        if reply == QMessageBox.Yes:
            self.on_save()
            nav_callback()
        else:
            self._focus_first_dirty_field()

    def on_prev(self):
        """Navigate to previous book in the list, with dirty check and popup."""

        def do_nav():
            if self.books_list and self.current_index > 0:
                self._blur_title_before_navigation_load()
                self.current_index -= 1
                self.book = self.books_list[self.current_index]
                self.is_new = False
                self.load_book_data()
                if self._keep_edit_mode or self._in_edit_mode:
                    self.on_edit_mode()
                self._clear_dirty(preserve_status=True)
                self.update_navigation_state()
                self._focus_title_after_navigation()

        if not self._commit_read_date_before_navigation():
            return
        if self._dirty:
            self._confirm_save_or_cancel(do_nav)
        else:
            do_nav()

    def on_next(self):
        """Navigate to next book in the list, with dirty check and popup."""

        def do_nav():
            if self.books_list and self.current_index < len(self.books_list) - 1:
                self._blur_title_before_navigation_load()
                self.current_index += 1
                self.book = self.books_list[self.current_index]
                self.is_new = False
                self.load_book_data()
                if self._keep_edit_mode or self._in_edit_mode:
                    self.on_edit_mode()
                self._clear_dirty(preserve_status=True)
                self.update_navigation_state()
                self._focus_title_after_navigation()

        if not self._commit_read_date_before_navigation():
            return
        if self._dirty:
            self._confirm_save_or_cancel(do_nav)
        else:
            do_nav()

    def update_navigation_state(self):
        """Update button states based on current position."""
        self.delete_button.setVisible(not self.is_new)
