"""Prepare and send MP3 books to Android's shared Audiobooks folder over USB."""

from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from src.core.player_transfer import TransferCancelled, TransferTrack, _safe_name, prepare_tracks
from src.core.portable_devices import PortableDevice, open_device


@dataclass(frozen=True)
class AndroidTransferPlan:
    device: PortableDevice
    title: str
    tracks: tuple[TransferTrack, ...]
    create_shelf: bool
    existing_book = None

    @property
    def total_bytes(self):
        return sum(track.size for track in self.tracks)


def _find(storage, parent, name):
    entries = [item for item in storage.children(parent) if item.name.casefold() == name.casefold()]
    if len(entries) > 1:
        raise OSError(f"More than one item on the phone is named {name}.")
    return entries[0] if entries else None


def _destination(storage, title, size):
    root, free = storage.internal_storage()
    if free is not None and free < size:
        raise OSError("There is not enough free space on the phone for this book.")
    shelf = _find(storage, root, "Audiobooks")
    if shelf is not None:
        if not shelf.folder:
            raise OSError("Audiobooks exists on the phone and is not a folder.")
        if _find(storage, shelf.identifier, title) is not None:
            raise FileExistsError(f"{title} already exists in Audiobooks. This test build keeps the existing copy.")
    return root, shelf


def prepare_android_transfer(source, title, device):
    title = _safe_name(title, 100)
    tracks = prepare_tracks(source)
    with open_device(device.identifier) as storage:
        _, shelf = _destination(storage, title, sum(track.size for track in tracks))
    return AndroidTransferPlan(device, title, tracks, shelf is None)


def copy_to_android(plan, *, cancelled, progress):
    def check_cancelled():
        if cancelled():
            raise TransferCancelled("The book transfer was cancelled.")

    transferred = 0

    def update(count):
        nonlocal transferred
        transferred += count
        progress(transferred)

    check_cancelled()
    with open_device(plan.device.identifier, write=True) as storage:
        root, shelf = _destination(storage, plan.title, plan.total_bytes)
        if shelf is None and not plan.create_shelf:
            raise OSError("The Audiobooks folder changed. Open Send again to review the destination.")
        check_cancelled()
        parent = shelf.identifier if shelf else storage.create_folder(root, "Audiobooks")
        staging_name = f"AbCS transfer {uuid4().hex[:12]}"
        staging = storage.create_folder(parent, staging_name)
        try:
            for track in plan.tracks:
                check_cancelled()
                storage.write_track(staging, track, check_cancelled, update)
            expected = sorted((track.name, track.size) for track in plan.tracks)
            actual = sorted((item.name, item.size) for item in storage.children(staging))
            if actual != expected:
                raise OSError("The files on the phone did not match the expected names and sizes.")
            check_cancelled()
            if _find(storage, parent, plan.title) is not None:
                raise FileExistsError("A book with this name appeared on the phone. The existing copy was kept.")
            storage.rename(staging, plan.title)
            published = _find(storage, parent, plan.title)
            if published is None or published.identifier != staging:
                raise OSError("The phone did not confirm the final book folder.")
        except (OSError, TransferCancelled) as error:
            try:
                owned = _find(storage, parent, staging_name)
                if owned is not None and owned.identifier == staging:
                    storage.delete_tree(staging)
            except OSError as cleanup_error:
                raise OSError(f"{error} Check Audiobooks on the phone for {staging_name}.") from cleanup_error
            raise
    return Path("Audiobooks") / plan.title
