"""Remember player destinations by volume identity and volume-relative path."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from src.core.player_transfer import PlayerProfile
from src.core.player_volumes import WindowsVolume, volume_for_folder
from src.core.portable_devices import PortableDevice

SETTING = "audio_players/destinations"


@dataclass(frozen=True)
class SavedDestination:
    name: str
    profile: PlayerProfile
    volume_root: Path
    volume_serial: int
    filesystem: str
    relative_folder: Path
    device_id: str = ""

    @property
    def last_folder(self) -> Path:
        return self.volume_root / self.relative_folder


@dataclass(frozen=True)
class PlayerPreferences:
    destinations: tuple[SavedDestination, ...] = ()
    default_index: int | None = None

    @property
    def default(self) -> SavedDestination | None:
        if self.default_index is None:
            return None
        return self.destinations[self.default_index]


def load_player_preferences(settings) -> PlayerPreferences:
    try:
        stored = json.loads(settings.value(SETTING, "{}", type=str))
        destinations = []
        for item in stored.get("destinations", ()):
            profile = PlayerProfile[item["profile"]]
            if profile is PlayerProfile.ANDROID_USB:
                device_id = item["device_id"]
                if not isinstance(device_id, str) or not device_id:
                    return PlayerPreferences()
                destinations.append(remember_android(PortableDevice(item["name"], device_id)))
                continue
            root = Path(item["volume_root"])
            relative = Path(item["relative_folder"])
            if not root.is_absolute() or relative.anchor or ".." in relative.parts:
                return PlayerPreferences()
            destinations.append(SavedDestination(
                item["name"], profile, root,
                int(item["volume_serial"]), item["filesystem"], relative,
            ))
        default = stored.get("default_index")
        if type(default) is not int or not 0 <= default < len(destinations):
            default = None
        return PlayerPreferences(tuple(destinations), default)
    except (AttributeError, KeyError, TypeError, ValueError):
        return PlayerPreferences()


def save_player_preferences(settings, preferences: PlayerPreferences) -> None:
    if not preferences.destinations:
        settings.remove(SETTING)
        return
    settings.setValue(SETTING, json.dumps({
        "default_index": preferences.default_index,
        "destinations": [
            {
                "name": item.name,
                "profile": item.profile.name,
                "volume_root": str(item.volume_root),
                "volume_serial": item.volume_serial,
                "filesystem": item.filesystem,
                "relative_folder": str(item.relative_folder),
                "device_id": item.device_id,
            }
            for item in preferences.destinations
        ],
    }))


def remember_android(device: PortableDevice) -> SavedDestination:
    return SavedDestination(
        device.name, PlayerProfile.ANDROID_USB, Path(), 0, "MTP", Path("Audiobooks"), device.identifier,
    )


def remember_destination(name: str, profile: PlayerProfile, folder: Path) -> SavedDestination:
    folder = folder.resolve(strict=True)
    volume = volume_for_folder(folder)
    if not folder.is_dir() or volume.read_only:
        raise ValueError("Choose a writable destination folder.")
    default_name = profile.player_name if profile.named_player else volume.label.strip() or volume.root.drive or str(volume.root)
    name = name.strip() or default_name
    return SavedDestination(
        name, profile, volume.root, volume.serial, volume.filesystem,
        folder.relative_to(volume.root),
    )


def resolve_saved_destination(
    saved: SavedDestination, removable_volumes: tuple[WindowsVolume, ...]
) -> tuple[Path, WindowsVolume] | None:
    """Resolve the current path only when one writable volume matches."""
    if not saved.volume_serial:
        return None
    volumes = {volume.root: volume for volume in removable_volumes}
    if saved.volume_root not in volumes:
        try:
            volume = volume_for_folder(saved.volume_root)
            if volume.root == saved.volume_root:
                volumes[volume.root] = volume
        except OSError:
            pass

    matches = [
        volume for volume in volumes.values()
        if not volume.read_only and volume.serial == saved.volume_serial
        and volume.filesystem.casefold() == saved.filesystem.casefold()
    ]
    if len(matches) != 1:
        return None
    volume = matches[0]
    folder = volume.root / saved.relative_folder
    try:
        resolved = folder.resolve(strict=True)
        current = volume_for_folder(resolved)
        if current == volume and resolved.is_dir() and resolved.is_relative_to(volume.root):
            return resolved, volume
    except OSError:
        pass
    return None
