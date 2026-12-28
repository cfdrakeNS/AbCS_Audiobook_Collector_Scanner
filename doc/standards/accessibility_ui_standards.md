# Accessibility and UI Formatting Standards

**Source:** the "Cross-cutting principles" and "Accessibility and UI formatting standards (all phases)" sections of `archive/doc/plan_enhancements_version3_release.md` (v3 master roadmap), copied here so the standard is tracked in git.  
**Related:** [standard_shortcuts.md](standard_shortcuts.md), [shortcut_centralization_status.md](shortcut_centralization_status.md), [shortcut_normalization_plan.md](shortcut_normalization_plan.md), [../help_docs_authoring.md](../help_docs_authoring.md)

---

## Cross-cutting principles

1. Add or extend tests from each plan's checklist before starting the next phase.
2. Run `python -m pytest test/` — **all** tests green before merge, including files this phase did not touch. Collection must succeed (a SyntaxError in any `test_*.py` fails the suite).
3. Test logic modules first; mock HTTP and DB in CI.
4. Include tests in the same commit/PR as the feature.
5. NVDA/JAWS smoke after each phase. Ship help with each feature.
6. Every UI change must meet the standards below (buttons, dialogs, focus, styles).

---

## Accessibility and UI formatting standards

Mandatory for any new or changed window, dialog, footer button, combo, or status path. Match existing main-window / Book Details / Preferences patterns — do not invent one-off styles or announcement paths.

### Screen reader (JAWS / NVDA)

- Dialogs subclass [`AccessibleDialog`](../../src/ui/accessible_dialog.py) (or reuse `exec_styled_message_box` for simple prompts).
- Set **accessible name** and **description** on the dialog and on every interactive control (buttons, combos, lists, edits). `QAction` menu items use menu text only — do **not** call `setAccessibleName` on `QAction` (not supported).
- Meaningful state changes: `set_status(..., announce=True)` via [`announce_status_message`](../../src/accessibility/accessible_events.py). Do not rely on `QStatusBar.showMessage()` alone.
- Every major window/dialog: **Alt+/** re-reads status ([`read_status_bar_message`](../../src/accessibility/accessible_events.py)).
- After modal close: restore focus intentionally (`restore_main_focus_after_modal` / focus title or table as the parent window already does).
- Window open (name list pattern): pass starting values (collection, filter) through the constructor; do not change combos after construction. Set first focus in `showEvent` with `QTimer.singleShot(0, ...)`. Never `set_status(..., announce=True)` while the window is hidden (`announce=self.isVisible()`), because the focus pulse lands on the parent window and the screen reader reads its title. If an open message is needed, keep it and announce it after `showEvent`.
- Menu items that open windows: the main window holds focus on the menu bar while a keyboard-chosen menu item runs (`_hold_focus_for_menu_action` in [`main_window.py`](../../src/ui/main_window.py)), so the screen reader does not say "book table" before the new window. Menus added in `create_menu_bar` are covered automatically; a menu created elsewhere must connect its `aboutToHide` the same way. Do not add per-window workarounds for this.
- Prepare confirmation text and the initial action before showing the dialog, as Delete does. A transfer that already has a destination opens directly to its complete confirmation. Avoid showing a preflight status in the confirmation window or refiring focus after it has opened on the intended button.
- Message boxes over dialogs: always use `exec_styled_message_box`. When its parent is an `AccessibleDialog`, it keeps the dialog enabled (no Qt parent, Win32 owner, window modal) so JAWS does not say "<title> unavailable" before the box. A raw `QMessageBox(dialog).exec()` brings that noise back.
- Opening a progress window from a window: show, raise, activate, and focus the progress window **before** disabling the caller's buttons. Disabling the focused button first moves focus to the next control (for example an instructions label), and the screen reader reads it.
- Modal completion after background work: `raise_()` + `activateWindow()` + focus on the **default button** before announce (learned from fetch/Calibre issues).
- Worker threads must not touch widgets. Progress/UI updates go through a **GUI-thread `QObject` bridge** with `QueuedConnection` to `@Slot` methods — plain Python callables are not enough.
- Block unmapped Alt+letter in text fields (`is_unmapped_alt_letter`). Combos that hold book or preference values: block plain Up/Down via [`blocks_plain_combo_arrow`](../../src/accessibility/key_filters.py) (or the same rule inline); change with Alt+Up/Down or the mouse. Read-date Year/Month/Day boxes are the exception and keep plain stepping. Sliders (Preferences zoom) keep plain arrows.
- No global Enter/Return shortcuts that steal default button activation.
- Help: F1 shortcuts; Shift+F1 process help via [`help_router.py`](../../src/ui/help_router.py); ship or update `help_docs/` with the feature.

### Confirmed in testing (November 2026)

These come from the JAWS and NVDA pass on branch `a11y-fixes`, on Windows 11 Pro 26H2 with JAWS 2026, NVDA 2026.3.1, and Qt 6.11.2 (PySide6 6.11.2). JAWS 2026 and NVDA 2026.3.1 were the current releases of those readers then. A new or changed window follows them. Older windows do not all follow the default-button, first-focus, shortcut-hint, and single Alt-beep rules yet. Leave those until a reported problem calls for a change.

- Screen reader detection: use [`is_screen_reader_active`](../../src/accessibility/screen_reader.py) (process detection) to change the interface, such as the typed year field, the read date boxes, or hiding the Book Details header card. `QAccessible.isActive()` alone also turns on for Magnifier and the touch keyboard. Announcements may use either check ([`_accessibility_announcements_enabled`](../../src/accessibility/accessible_events.py)).
- Dialog prose (About, License, Setup) does not wrap. Call [`prepare_dialog_prose`](../../src/accessibility/dialog_prose.py) so each paragraph stays on one line and is read once. Help may wrap, and it keeps one sentence per paragraph.
- After a message box closes, put focus back on the field that needs it. Book Details returns to the last changed field after No, and to Year after the year warning. One Enter closes that warning. Escape on the warning does not also open the unsaved-changes prompt.
- A popup or progress window that opens right after a dialog closes must let the owner finish becoming active, or the screen reader reads the owner instead of the popup. [`exec_styled_message_box`](../../src/accessibility/style_helpers.py) does this in `_settle_owner_activation`. Any other popup opened at that moment does the same: raise, activate, and process events.
- When a long operation starts, the progress window is the next thing spoken. Show, raise, activate, and focus it before disabling the caller's controls. If a confirm box just closed, let that window finish reactivating before the progress window opens.
- Once focus has been in any text field (typed date, `QDateEdit`, editable combo, read-only `QLineEdit`), the JAWS and NVDA read-dialog key reads only the window title and the focused control for the rest of that dialog's life. A small dialog that must be read whole with that key has no text fields. Dates in it use Year, Month, and Day non-editable combo boxes ([`DateComboFields`](../../src/accessibility/date_combo_fields.py)), which step with plain Up and Down, so do not block those keys on them. Read date and Recently Added follow this when a screen reader is running. Without a screen reader, both keep the date field with a calendar, because the read-dialog problem only happens with a screen reader. The Book Details read date matches the Read date popup: boxes with a screen reader (each with a "Not set" entry for no date, and a Clear button), the calendar field without one. Book Details is not a small dialog, so this is for one way of setting a read date, not for the read-dialog key. Labels, a dialog description, a status bar, focus timing, and a native window for the field did not help in testing.
- Shortcut hints stay out of status text, except "Press Escape to cancel" or "Esc to close" while a long operation is running. Hints belong in descriptions and F1. Find adds "Alt+/ read status" to the on-screen status only when a screen reader is running.
- Accessible descriptions leave out standard navigation ("Use Up and Down arrows", "Press Tab to move to OK", "Use arrow keys to read line by line", "Press Enter to open", "Alt+Down opens the list"); Help covers it. Keep short hints specific to the control (date format, value range, step size) and the AbCS shortcut after a dash ("- Ctrl+S"). Users can turn descriptions off, so nothing essential lives only in a description. "Escape to cancel" on a long-operation progress window stays.
- In an AbCS message, Escape works like Cancel, or like No when the message has no Cancel. When Escape must not answer a visible button, pass `escape_only_button` to `exec_styled_message_box`. Review each stays on the book this way. Book Details, Import Detail, and Name List unsaved changes discard this way. Preferences reverts and closes this way. Escape and the close box both run the same unsaved-changes check.
- If Tab would leave a table and the next control is hidden, keep focus on the current cell. The main table does this when no footer button is showing.
- Selecting many table rows uses [`rows_to_selection`](../../src/ui/table_selection.py): one range per run of consecutive rows, not one selection per cell.
- Speech of the main window, the book table, and the selected book when a dialog closes is expected. Treat it as a bug only when that speech cuts off a message the user still needs, or when focus goes to the wrong window. Web Metadata stores `saved_message` and the caller announces it after focus is back.
- Long forms (Book Details, Web Metadata): when a screen reader is active, put the form widget directly in the window layout — do not wrap it in a named `QScrollArea`. JAWS reads every label inside a named scroll area on focus entry. Sighted layouts keep the scroll area. Visible caption `QLabel`s use accessible name U+200B (zero-width space); an empty name still falls back to the label text.
- Progress → next dialog handoff: [`fetch_web_metadata_for_book`](../../src/web/web_fetch_service.py) leaves the wait dialog open on `WebFetchResult.progress_dialog`. The caller shows, raises, and activates the next window (Web Metadata or a message box), then calls `dismiss_progress()`. Closing progress first lets JAWS speak the owner between the two windows. Callers use `try`/`finally` so a cancel or error still dismisses.

Still not on every window:

- Unmapped Alt+letter beeps from one shared place. Several windows are still silent.
- First focus is `showEvent` plus `QTimer.singleShot(0, ...)`, not the constructor and not a timer started in `__init__`. Read date and Recently Added were moved. About, License, Backup, Book Details, Collection, Help, and the update check still set focus earlier.
- Shortcut hints are not yet removed from every status message.

External reference (patterns + principles):

- [PySide6 Accessibility Patterns](https://github.com/cfdrakeNS/pyside6-screen-reader-accessibility/blob/main/doc/PySide6_Accessibility_Patterns_and_Implementation_Reference.md)
- [Screen Reader Best Practices](https://github.com/cfdrakeNS/pyside6-screen-reader-accessibility/blob/main/doc/PySide6_Screen_Reader_Accessibility_Best_Practices.md)
- [AbCS Standards Crosswalk](https://github.com/cfdrakeNS/pyside6-screen-reader-accessibility/blob/main/doc/AbCS_Standards_Crosswalk.md) (maps each standard here to the reference section and demo code)

### Buttons, footers, and control formatting

- New **QPushButton**s use [`build_accessible_button_style`](../../src/accessibility/style_helpers.py) with scaled height from `UIScaler` (same as Update / Delete / Import footers). Do not invent per-dialog button CSS.
- Footer action buttons on the main window follow `update_selection_ui()` visibility/enable rules (multi-select patterns like Update/Delete).
- Default button: only on a dialog with one clear main action. A form turns defaults off, and Enter clicks the focused button (Preferences). Not every existing form does this yet; a new or changed form must.
- Decorative icons only via [`apply_decorative_action_icon`](../../src/accessibility/icon_helper.py) / `get_app_icon()` — icons must not be the only label.
- Combos: [`build_accessible_combo_box_style`](../../src/accessibility/style_helpers.py) where other prefs/main combos already use it; set accessible name/description; anti-noise event filter when editable.
- Checkboxes: [`build_accessible_checkbox_style`](../../src/accessibility/style_helpers.py) when adding new check groups.
- Message boxes: [`exec_styled_message_box`](../../src/accessibility/style_helpers.py) with scaled font and app window icon — not raw `QMessageBox` with default look.
- Scaling: respect `UIScaler` / theme; no hard-coded px that break zoom or high-contrast themes.
- Tooltips: pair short sighted tooltips with SR descriptions via existing helpers (`apply_visual_tooltip_map`) where the parent window already does.

### Per-change gate (JAWS smoke)

Before marking a change done:

1. Tab through every new control; JAWS/NVDA speaks a useful name (and value where applicable).
2. Activate primary and Cancel/Close with keyboard only (including Alt+letter if registered).
3. Alt+/ reads the latest status after a meaningful action.
4. Focus returns to a sensible place after the dialog closes.
5. Open the window both ways — its Ctrl shortcut and its menu item (Alt+menu letter) — and confirm only the new window is spoken, not the main window title or book table. Trigger any confirm box (for example Escape with changes) and confirm no "<title> unavailable" before it. Speech of the main window and table when a dialog closes is expected; item 5 is about opening a window.
6. New buttons look and focus like existing AbCS buttons (highlight focus ring, scaled height).
7. Arrow through a table. Each move reads the cell content, not "row 2 column 1" or a row number.
8. Arrow through dialog prose. Each line is read once, not again as part of a longer line.
9. Up or Down on a year or date field speaks the new value. Arrowing a table or list does not fire a status announcement for that move. Extending a selection may still speak the title and the count.
10. An unavailable action says why. Escape and the window's close box both run the unsaved-changes check.
