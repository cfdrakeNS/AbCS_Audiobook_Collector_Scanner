"""PreferencesWindow persistence via QSettings."""

from __future__ import annotations

from PySide6.QtCore import QSettings

from src.core.update_check import AUTO_CHECK_UPDATES_SETTING
from src.ui.preferences_window import PreferencesWindow


def test_enter_presses_focused_preferences_button(
    ui_scaler, theme_manager, isolated_qsettings, qtbot, monkeypatch
):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(
        "src.ui.preferences_window.exec_styled_message_box",
        lambda *a, **k: QMessageBox.No,
    )
    window = PreferencesWindow(ui_scaler, theme_manager)
    qtbot.addWidget(window)
    clicked = []
    window.restore_defaults_button.clicked.connect(lambda: clicked.append("restore"))
    window.save_button.clicked.connect(lambda: clicked.append("save"))

    for button, key in (
        (window.restore_defaults_button, Qt.Key_Return),
        (window.save_button, Qt.Key_Enter),
    ):
        monkeypatch.setattr(window, "focusWidget", lambda b=button: b)
        event = QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier)
        window.keyPressEvent(event)
        assert event.isAccepted()

    assert clicked == ["restore", "save"]
    window.close()


def test_restore_defaults_confirms_with_a_popup(
    ui_scaler, theme_manager, isolated_qsettings, qtbot, monkeypatch
):
    from PySide6.QtWidgets import QMessageBox

    boxes = []

    def record_box(*_args, **kwargs):
        boxes.append(kwargs)
        return QMessageBox.Yes

    monkeypatch.setattr("src.ui.preferences_window.exec_styled_message_box", record_box)
    window = PreferencesWindow(ui_scaler, theme_manager)
    qtbot.addWidget(window)
    try:
        window.on_restore_defaults()
        assert len(boxes) == 2
        assert boxes[1]["text"] == "All preferences restored to default values."
        assert boxes[1]["buttons"] == QMessageBox.Ok
    finally:
        window.close()


def test_auto_check_updates_defaults_off_and_restores(
    ui_scaler, theme_manager, isolated_qsettings, qtbot
):
    from unittest.mock import patch

    from PySide6.QtWidgets import QMessageBox

    window = PreferencesWindow(ui_scaler, theme_manager)
    qtbot.addWidget(window)
    assert window.auto_check_updates_checkbox.isChecked() is False

    window.auto_check_updates_checkbox.setChecked(True)
    window.on_save()

    stored = QSettings("AbCS", "AudioBookCollector")
    assert stored.value(AUTO_CHECK_UPDATES_SETTING, False, type=bool) is True

    reopened = PreferencesWindow(ui_scaler, theme_manager)
    qtbot.addWidget(reopened)
    assert reopened.auto_check_updates_checkbox.isChecked() is True

    with patch(
        "src.ui.preferences_window.exec_styled_message_box",
        return_value=QMessageBox.Yes,
    ):
        reopened.on_restore_defaults()
    assert reopened.auto_check_updates_checkbox.isChecked() is False
    assert stored.value(AUTO_CHECK_UPDATES_SETTING, True, type=bool) is False
    reopened.close()


def test_preferences_author_fallback_persists_on_save(
    ui_scaler, theme_manager, isolated_qsettings, qtbot
):
    settings = QSettings("AbCS", "AudioBookCollector")
    settings.clear()
    settings.setValue("import/fallback/author_to_folder", True)
    settings.sync()

    window = PreferencesWindow(ui_scaler, theme_manager)
    qtbot.addWidget(window)
    assert window.author_fallback_checkbox.isChecked() is True

    window.author_fallback_checkbox.setChecked(False)
    window.on_save()

    stored = QSettings("AbCS", "AudioBookCollector")
    assert stored.value("import/fallback/author_to_folder", True, type=bool) is False

    reopened = PreferencesWindow(ui_scaler, theme_manager)
    qtbot.addWidget(reopened)
    assert reopened.author_fallback_checkbox.isChecked() is False
    reopened.close()


def test_import_settings_have_no_tag_mapping(
    ui_scaler, theme_manager, isolated_qsettings, qtbot
):
    from PySide6.QtWidgets import QComboBox, QGroupBox

    window = PreferencesWindow(ui_scaler, theme_manager)
    qtbot.addWidget(window)
    group_titles = {group.title() for group in window.findChildren(QGroupBox)}
    combo_names = {combo.accessibleName() for combo in window.findChildren(QComboBox)}
    assert "Tag mapping" not in group_titles
    assert "Book title tag" not in combo_names
    assert "Author tag" not in combo_names
    assert "title_tag" not in window._capture_state()
    window.close()


def test_fresh_install_shows_restore_defaults_values(
    ui_scaler, theme_manager, isolated_qsettings, qtbot
):
    from unittest.mock import patch

    from PySide6.QtWidgets import QMessageBox

    window = PreferencesWindow(ui_scaler, theme_manager)
    qtbot.addWidget(window)
    fresh = window._capture_state()

    with patch(
        "src.ui.preferences_window.exec_styled_message_box",
        return_value=QMessageBox.Yes,
    ):
        window.on_restore_defaults()
    restored = window._capture_state()
    window.close()

    # Theme and zoom follow the running app, not stored import defaults.
    for key in ("theme", "scale"):
        fresh.pop(key)
        restored.pop(key)
    assert fresh == restored


def test_aac_and_opus_formats_listed_and_checked_by_default(
    ui_scaler, theme_manager, isolated_qsettings, qtbot
):
    window = PreferencesWindow(ui_scaler, theme_manager)
    qtbot.addWidget(window)
    assert window.format_checks["aac"].isChecked()
    assert window.format_checks["opus"].isChecked()
    assert window.format_checks["aac"].accessibleName() == "AAC format"
    window.format_checks["opus"].setChecked(False)
    window.on_save()
    stored = QSettings("AbCS", "AudioBookCollector")
    assert stored.value("import/formats/opus", True, type=bool) is False
    window.close()


def test_preferences_unsaved_prompt_hides_cancel(
    ui_scaler, theme_manager, isolated_qsettings, monkeypatch
):
    from PySide6.QtWidgets import QMessageBox

    seen = {}

    def fake_box(*args, **kwargs):
        seen.update(kwargs)
        return QMessageBox.No

    monkeypatch.setattr("src.ui.preferences_window.exec_styled_message_box", fake_box)
    window = PreferencesWindow(ui_scaler, theme_manager)
    try:
        reply = window._confirm_exit_with_changes()
        assert reply == QMessageBox.No
        assert "Press Escape to cancel" in seen["text"]
        assert "reverts the changes" in seen["text"]
        assert QMessageBox.Cancel not in seen["button_texts"]
        assert seen["escape_only_button"] == QMessageBox.Cancel
    finally:
        window.close()


def test_fresh_install_import_checks_use_restore_defaults_values(isolated_qsettings, qapp):
    from src.core.validator import ImportValidator

    validator = ImportValidator()
    assert validator.duplicate_match_mode == "title_author_only"
    assert validator.duplicate_fuzzy_threshold == 90
    rules = validator.rules_engine._rule_settings
    assert rules["title_in_author_name"].severity == "warning"
    assert rules["minimum_title_length"].enabled is True
    assert rules["file_structure"].enabled is True
    assert rules["year_out_of_range"].enabled is True


def test_audio_players_preferences_set_up_change_and_clear_one_player(
    tmp_path, ui_scaler, theme_manager, isolated_qsettings, qtbot, monkeypatch
):
    import sys
    import pytest
    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtWidgets import QApplication, QPushButton

    from src.core.player_preferences import load_player_preferences
    from src.core.player_transfer import PlayerProfile
    from src.core.player_volumes import WindowsVolume
    from src.ui.audio_players_preferences import _DestinationEditor

    if sys.platform != "win32":
        pytest.skip("Windows Audio Players Preferences")

    folder = tmp_path / "card"
    folder.mkdir()
    volume = WindowsVolume(folder, "Test card", 42, "FAT32", False)
    monkeypatch.setattr("src.ui.audio_players_preferences.discover_removable_volumes", lambda: (volume,))
    monkeypatch.setattr("src.core.player_preferences.volume_for_folder", lambda path: volume)

    window = PreferencesWindow(ui_scaler, theme_manager)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitUntil(lambda: window.focusWidget() is not None)
    qtbot.keyClick(window.focusWidget(), Qt.Key.Key_A, Qt.KeyboardModifier.AltModifier)
    qtbot.waitUntil(lambda: window.tab_widget.currentIndex() == window.TAB_AUDIO_PLAYERS)
    panel = window.audio_players

    def choose(profile):
        modal = QApplication.activeModalWidget()
        assert isinstance(modal, _DestinationEditor)
        modal.profile.setCurrentIndex(modal.profile.findData(profile))
        assert modal.profile.currentData() is profile
        assert modal.devices.isVisible()
        modal.devices.setCurrentIndex(1)
        next(b for b in modal.findChildren(QPushButton) if b.text() == "OK").click()

    assert panel.configure_button.text() == "Set up player…"
    assert not panel.clear_button.isEnabled()
    QTimer.singleShot(0, lambda: choose(PlayerProfile.STREAM_3_SD))
    panel.configure_button.click()
    assert panel.details.text().startswith("Victor Reader Stream 3 — SD card")
    assert panel.preferences.default.last_folder == folder
    assert window._has_unsaved_changes()
    assert load_player_preferences(window.settings).default is None
    window.save_button.click()

    reopened = PreferencesWindow(ui_scaler, theme_manager)
    qtbot.addWidget(reopened)
    reopened.show()
    reopened.tab_widget.setCurrentIndex(reopened.TAB_AUDIO_PLAYERS)
    panel = reopened.audio_players
    assert panel.preferences.default.name == "Victor Reader Stream 3"
    assert panel.preferences.default.profile is PlayerProfile.STREAM_3_SD
    assert panel.configure_button.text() == "Change player…"
    QTimer.singleShot(0, lambda: choose(PlayerProfile.NLS_DA2_USB))
    panel.configure_button.click()
    assert panel.preferences.default.profile is PlayerProfile.NLS_DA2_USB
    assert len(panel.preferences.destinations) == 1
    reopened.save_button.click()

    final = PreferencesWindow(ui_scaler, theme_manager)
    qtbot.addWidget(final)
    assert final.audio_players.preferences.default.profile is PlayerProfile.NLS_DA2_USB
    final.audio_players.clear_button.click()
    assert final.audio_players.preferences.default is None
    assert final.audio_players.details.text() == "No player configured."
    final.save_button.click()
    assert load_player_preferences(final.settings).destinations == ()


def test_destination_editor_starts_with_player_then_device_and_uses_device_name(
    tmp_path, ui_scaler, theme_manager, isolated_qsettings, qtbot, monkeypatch
):
    import sys
    import pytest
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialog, QLineEdit, QPushButton

    from src.core.player_volumes import WindowsVolume
    from src.ui.audio_players_preferences import _DestinationEditor

    if sys.platform != "win32":
        pytest.skip("Windows Audio Players Preferences")

    volume = WindowsVolume(tmp_path, "CFD30gb", 42, "exFAT", False)
    monkeypatch.setattr(
        "src.ui.audio_players_preferences.discover_removable_volumes", lambda: (volume,)
    )
    monkeypatch.setattr("src.core.player_preferences.volume_for_folder", lambda path: volume)
    owner = PreferencesWindow(ui_scaler, theme_manager)
    qtbot.addWidget(owner)
    editor = _DestinationEditor(owner, None)
    qtbot.addWidget(editor)
    editor.show()
    qtbot.waitUntil(editor.profile.hasFocus)
    choices = [editor.profile.itemText(row) for row in range(editor.profile.count())]
    assert choices == [
        "Select a player",
        "Victor Reader Stream 3 — SD card",
        "Victor Reader Stratus M — SD card",
        "Victor Reader Stratus M — USB flash drive",
        "NLS Digital Advanced Player 2 — USB flash drive",
        "SensePlayer — microSD card",
        "APH Joy Player — SD card",
        "APH Joy Player — USB flash drive",
        "Android phone or tablet — USB",
        "USB flash drive",
        "SD card",
    ]
    editor.profile.setCurrentIndex(choices.index("Victor Reader Stratus M — USB flash drive"))
    assert editor.profile.currentData().name == "STRATUS_USB"
    editor.profile.setCurrentIndex(choices.index("USB flash drive"))
    qtbot.keyClick(editor.profile, Qt.Key.Key_Tab)
    assert editor.devices.hasFocus()
    assert not editor.findChildren(QLineEdit)
    editor.devices.setCurrentIndex(1)
    assert editor.folder.text() == str(tmp_path)
    qtbot.keyClick(editor.devices, Qt.Key.Key_Tab)
    accept = next(button for button in editor.findChildren(QPushButton) if button.text() == "OK")
    assert accept.hasFocus()
    accept.click()
    assert editor.result() == QDialog.DialogCode.Accepted
    assert editor.destination.name == "CFD30gb"
    assert editor.destination.last_folder == tmp_path
