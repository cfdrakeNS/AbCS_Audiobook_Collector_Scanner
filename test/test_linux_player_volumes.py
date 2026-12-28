"""Linux removable-media discovery and transfer checks."""

import sys
from types import SimpleNamespace

import pytest

from src.core import player_volumes
from src.core.player_preferences import remember_destination, resolve_saved_destination
from src.core.player_transfer import DestinationUnavailable, PlayerProfile, copy_book, prepare_transfer


def _block(**properties):
    return {
        "name": "disk", "label": None, "uuid": None, "fstype": None, "mountpoint": None,
        "rm": False, "hotplug": False, "ro": False, "tran": None, "maj:min": "8:1",
        **properties,
    }


@pytest.fixture
def linux_mounts(monkeypatch):
    devices = []
    monkeypatch.setattr(player_volumes, "_linux_block_devices", lambda: devices)
    monkeypatch.setattr(player_volumes, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(player_volumes, "os", SimpleNamespace(
        major=lambda _device: 8,
        minor=lambda _device: 1,
        statvfs=lambda _path: SimpleNamespace(f_flag=0),
        ST_RDONLY=1,
        path=SimpleNamespace(ismount=lambda _path: False),
    ))
    return devices


def test_linux_usb_and_sd_discovery_filters_fixed_read_only_and_absent_mounts(tmp_path, linux_mounts):
    usb, card, fixed, readonly = [tmp_path / name for name in ("USB", "SD", "fixed", "read-only")]
    for root in (usb, card, fixed, readonly):
        root.mkdir()
    usb_partition = _block(label="USB stick", uuid="1234-ABCD", fstype="vfat", mountpoint=str(usb))
    linux_mounts.extend([
        _block(tran="usb", children=[usb_partition]),
        _block(hotplug=True, label="SD card", uuid="5678-ABCD", fstype="exfat", mountpoint=str(card)),
        _block(uuid="fixed-id", fstype="ext4", mountpoint=str(fixed)),
        _block(rm=True, ro=True, uuid="locked", mountpoint=str(readonly)),
        _block(rm=True, uuid="missing", mountpoint=str(tmp_path / "missing")),
        _block(rm=True, uuid="not-mounted", mountpoint=str(fixed), **{"maj:min": "8:9"}),
    ])
    assert {volume.root for volume in player_volumes.discover_removable_volumes()} == {usb, card}

    saved = remember_destination("", PlayerProfile.USB_STICK, usb)
    new = tmp_path / "reconnected"
    usb.rename(new)
    usb_partition["mountpoint"] = str(new)
    assert resolve_saved_destination(saved, player_volumes.discover_removable_volumes())[0] == new
    usb_partition["uuid"] = "OTHER"
    assert resolve_saved_destination(saved, player_volumes.discover_removable_volumes()) is None


def test_linux_mount_copies_and_refuses_to_use_mountpoint_after_device_is_removed(tmp_path, linux_mounts):
    drive = tmp_path / "mounted"
    drive.mkdir()
    device = _block(tran="usb", uuid="1234-ABCD", fstype="vfat", mountpoint=str(drive))
    linux_mounts.append(device)
    source = tmp_path / "01.mp3"
    source.write_bytes(b"track")
    saved = remember_destination("", PlayerProfile.USB_STICK, drive)
    plan = prepare_transfer(source, drive, "Book", expected_volume_serial=saved.volume_serial)
    assert copy_book(plan) == drive / "Book"
    assert (drive / "Book" / "001 - 01.mp3").read_bytes() == b"track"

    plan = prepare_transfer(source, drive, "Another book", expected_volume_serial=saved.volume_serial)
    linux_mounts.clear()
    with pytest.raises(DestinationUnavailable):
        copy_book(plan)
    assert list(drive.iterdir()) == [drive / "Book"]


@pytest.mark.skipif(sys.platform != "linux", reason="Native Linux rename behavior")
def test_linux_publication_cannot_replace_an_existing_empty_folder(tmp_path):
    from src.core.player_transfer import _rename_without_replacing

    source, destination = [tmp_path / name for name in ("staged", "destination")]
    source.mkdir()
    destination.mkdir()
    with pytest.raises(FileExistsError):
        _rename_without_replacing(source, destination)
    assert source.is_dir() and destination.is_dir()
