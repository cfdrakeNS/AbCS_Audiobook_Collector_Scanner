"""Windows volume discovery and identity for audiobook transfers."""

from __future__ import annotations

import ctypes
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WindowsVolume:
    root: Path
    label: str
    serial: int
    filesystem: str
    read_only: bool

    @property
    def display_name(self) -> str:
        return f"{self.label or 'Unlabelled drive'} ({self.root})"


def _kernel32():
    return ctypes.WinDLL("kernel32", use_last_error=True)


def _volume_at_root(root: Path) -> WindowsVolume:
    label = ctypes.create_unicode_buffer(261)
    filesystem = ctypes.create_unicode_buffer(261)
    serial = ctypes.c_uint32()
    flags = ctypes.c_uint32()
    root_name = str(root).rstrip("\\") + "\\"
    if not _kernel32().GetVolumeInformationW(
        ctypes.c_wchar_p(root_name), label, len(label), ctypes.byref(serial),
        None, ctypes.byref(flags), filesystem, len(filesystem),
    ):
        raise ctypes.WinError(ctypes.get_last_error(), f"Cannot read volume at {root}")
    return WindowsVolume(root, label.value, serial.value, filesystem.value, bool(flags.value & 0x80000))


def volume_for_folder(folder: Path) -> WindowsVolume:
    """Find the underlying volume, including volumes mounted in a folder."""
    root = ctypes.create_unicode_buffer(32768)
    if not _kernel32().GetVolumePathNameW(ctypes.c_wchar_p(str(folder)), root, len(root)):
        raise ctypes.WinError(ctypes.get_last_error(), f"Cannot locate volume for {folder}")
    return _volume_at_root(Path(root.value))


def discover_removable_volumes() -> tuple[WindowsVolume, ...]:
    """List online writable drive-letter volumes Windows marks as removable."""
    if os.name != "nt":
        return ()
    kernel32 = _kernel32()
    mask = kernel32.GetLogicalDrives()
    if not mask:
        raise ctypes.WinError(ctypes.get_last_error())

    volumes = []
    for index, letter in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
        if not mask & (1 << index):
            continue
        root = Path(f"{letter}:\\")
        if kernel32.GetDriveTypeW(ctypes.c_wchar_p(str(root))) != 2:
            continue
        try:
            volume = _volume_at_root(root)
        except OSError:
            # Empty readers and media removed during discovery have no volume.
            continue
        if not volume.read_only:
            volumes.append(volume)
    return tuple(volumes)
