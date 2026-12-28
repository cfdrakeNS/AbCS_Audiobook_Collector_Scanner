"""Mounted-volume discovery and identity for audiobook transfers."""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class MountedVolume:
    root: Path
    label: str
    serial: int
    filesystem: str
    read_only: bool

    @property
    def display_name(self) -> str:
        return f"{self.label or 'Unlabelled drive'} ({self.root})"


WindowsVolume = MountedVolume
SEND_SUPPORTED = sys.platform in ("win32", "linux")


def _linux_block_devices() -> list[dict]:
    try:
        result = subprocess.run(
            ["lsblk", "--json", "--output", "NAME,LABEL,UUID,FSTYPE,MOUNTPOINT,RM,HOTPLUG,RO,TRAN,MAJ:MIN"],
            capture_output=True, check=True, timeout=5,
        )
        return json.loads(result.stdout)["blockdevices"]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
        raise OSError("Could not read Linux drive information using lsblk.") from error


def _linux_volumes(*, removable_only: bool) -> tuple[MountedVolume, ...]:
    volumes = []

    def collect(devices, parent_removable=False):
        for device in devices:
            removable = parent_removable or device["tran"] in ("usb", "mmc") or any(
                device.get(key) in (True, 1, "1") for key in ("rm", "hotplug")
            )
            mount, uuid = device["mountpoint"], device["uuid"]
            if mount and uuid and (removable or not removable_only):
                root = Path(mount)
                try:
                    mounted_device = root.stat().st_dev
                    flags = os.statvfs(root).f_flag
                    is_mounted = (
                        f"{os.major(mounted_device)}:{os.minor(mounted_device)}" == device["maj:min"]
                        or os.path.ismount(root)
                    )
                except OSError:
                    is_mounted = False
                if is_mounted:
                    # Scope the filesystem identifier to Linux and retain the full UUID.
                    serial = int.from_bytes(f"linux:{uuid.casefold()}".encode(), "big")
                    read_only = bool(flags & os.ST_RDONLY) or device["ro"] in (True, 1, "1")
                    volumes.append(MountedVolume(root, device["label"] or "", serial, device["fstype"] or "", read_only))
            collect(device.get("children", ()), removable)

    collect(_linux_block_devices())
    return tuple(sorted(volumes, key=lambda volume: str(volume.root)))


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


def volume_for_folder(folder: Path) -> MountedVolume:
    """Find the underlying volume, including volumes mounted in a folder."""
    if sys.platform == "linux":
        folder_device = folder.stat().st_dev
        candidates = (
            volume for volume in _linux_volumes(removable_only=False)
            if folder.is_relative_to(volume.root) and volume.root.stat().st_dev == folder_device
        )
        match = max(candidates, key=lambda volume: len(volume.root.parts), default=None)
        if match is None:
            raise OSError(f"Cannot locate a mounted drive for {folder}.")
        return match
    root = ctypes.create_unicode_buffer(32768)
    if not _kernel32().GetVolumePathNameW(ctypes.c_wchar_p(str(folder)), root, len(root)):
        raise ctypes.WinError(ctypes.get_last_error(), f"Cannot locate volume for {folder}")
    return _volume_at_root(Path(root.value))


def discover_removable_volumes() -> tuple[MountedVolume, ...]:
    """List mounted writable removable volumes."""
    if sys.platform == "linux":
        return tuple(volume for volume in _linux_volumes(removable_only=True) if not volume.read_only)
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
