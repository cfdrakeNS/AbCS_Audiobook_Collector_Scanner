"""Remember the last mounted USB or SD destination used by Send."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from src.core.player_volumes import MountedVolume, volume_for_folder

SETTING = "send/last_volume_destination"
ANDROID_SETTING = "send/last_android_device_id"
KIND_SETTING = "send/last_destination_kind"


@dataclass(frozen=True)
class SavedVolumeDestination:
    serial: int
    filesystem: str
    relative_folder: Path


def save_volume_destination(settings, folder: Path, volume: MountedVolume) -> None:
    folder = folder.resolve(strict=True)
    root = volume.root.resolve(strict=True)
    if not folder.is_dir() or not folder.is_relative_to(root):
        raise ValueError("Choose a folder on the selected USB drive or SD card.")
    current = volume_for_folder(folder)
    if current.root != volume.root or current.serial != volume.serial:
        raise OSError("The selected USB drive or SD card changed. Select it again.")
    relative = folder.relative_to(root)
    settings.setValue(SETTING, json.dumps({
        "serial": volume.serial,
        "filesystem": volume.filesystem,
        "relative_folder": str(relative),
    }))


def resolve_saved_volume_destination(
    settings, volumes: tuple[MountedVolume, ...],
) -> tuple[Path, MountedVolume] | None:
    try:
        stored = json.loads(settings.value(SETTING, "{}", type=str))
        serial = stored["serial"]
        filesystem = stored["filesystem"]
        relative = Path(stored["relative_folder"])
        if (
            type(serial) is not int
            or not isinstance(filesystem, str)
            or relative.is_absolute()
            or ".." in relative.parts
        ):
            return None
    except (AttributeError, KeyError, TypeError, ValueError):
        return None

    matches = [
        volume for volume in volumes
        if not volume.read_only
        and volume.serial == serial
        and volume.filesystem.casefold() == filesystem.casefold()
    ]
    if len(matches) != 1:
        return None
    volume = matches[0]
    try:
        folder = (volume.root / relative).resolve(strict=True)
        if not folder.is_dir() or not folder.is_relative_to(volume.root.resolve(strict=True)):
            return None
        current = volume_for_folder(folder)
        if current.root != volume.root or current.serial != volume.serial:
            return None
    except OSError:
        return None
    return folder, volume


def save_android_destination(settings, device_id: str) -> None:
    if not device_id.strip():
        raise ValueError("Select an Android phone or tablet.")
    settings.setValue(ANDROID_SETTING, device_id)


def resolve_saved_android_destination(settings, devices):
    identifier = settings.value(ANDROID_SETTING, "", type=str).strip()
    if not identifier:
        return None
    matches = [
        device for device in devices
        if device.identifier.casefold() == identifier.casefold()
    ]
    return matches[0] if len(matches) == 1 else None
