import json

from src.core import send_destination
from src.core.player_volumes import MountedVolume
from src.utils.settings_helpers import app_settings


def test_last_send_destination_tracks_volume_identity_and_relative_folder(
    tmp_path, isolated_qsettings, monkeypatch,
):
    old_root = tmp_path / "old-volume"
    old_folder = old_root / "Audiobooks"
    old_folder.mkdir(parents=True)
    old_volume = MountedVolume(old_root, "USB", 123, "exFAT", False)
    monkeypatch.setattr(send_destination, "volume_for_folder", lambda _folder: old_volume)
    settings = app_settings()

    send_destination.save_volume_destination(settings, old_folder, old_volume)

    new_root = tmp_path / "new-volume"
    new_folder = new_root / "Audiobooks"
    new_folder.mkdir(parents=True)
    new_volume = MountedVolume(new_root, "USB", 123, "exFAT", False)
    monkeypatch.setattr(send_destination, "volume_for_folder", lambda _folder: new_volume)
    assert send_destination.resolve_saved_volume_destination(settings, (new_volume,)) == (
        new_folder, new_volume,
    )

    replacement = MountedVolume(new_root, "USB", 456, "exFAT", False)
    assert send_destination.resolve_saved_volume_destination(settings, (replacement,)) is None


def test_last_send_destination_rejects_ambiguous_volume_identity_and_escaping_folder(
    tmp_path, isolated_qsettings, monkeypatch,
):
    root = tmp_path / "volume"
    folder = root / "Books"
    folder.mkdir(parents=True)
    volume = MountedVolume(root, "USB", 123, "exFAT", False)
    monkeypatch.setattr(send_destination, "volume_for_folder", lambda _folder: volume)
    settings = app_settings()
    send_destination.save_volume_destination(settings, folder, volume)

    other_root = tmp_path / "other-volume"
    other_root.mkdir()
    duplicate = MountedVolume(other_root, "Other USB", 123, "exFAT", False)
    assert send_destination.resolve_saved_volume_destination(settings, (volume, duplicate)) is None

    settings.setValue(send_destination.SETTING, json.dumps({
        "serial": 123,
        "filesystem": "exFAT",
        "relative_folder": "../outside",
    }))
    assert send_destination.resolve_saved_volume_destination(settings, (volume,)) is None


def test_last_send_destination_does_not_restore_missing_folder(
    tmp_path, isolated_qsettings, monkeypatch,
):
    root = tmp_path / "volume"
    folder = root / "Books"
    folder.mkdir(parents=True)
    volume = MountedVolume(root, "USB", 123, "exFAT", False)
    monkeypatch.setattr(send_destination, "volume_for_folder", lambda _folder: volume)
    settings = app_settings()
    send_destination.save_volume_destination(settings, folder, volume)
    folder.rmdir()

    assert send_destination.resolve_saved_volume_destination(settings, (volume,)) is None
