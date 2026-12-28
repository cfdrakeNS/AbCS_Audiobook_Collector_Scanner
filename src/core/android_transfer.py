"""Prepare and send MP3 books to Android's shared Audiobooks folder over USB."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from uuid import uuid4

from src.core.player_transfer import (
    OverwriteRecoveryNeeded,
    PublishedWithBackup,
    TransferCancelled,
    TransferTrack,
    _safe_name,
    prepare_tracks,
)
from src.core.portable_devices import DeviceObject, PortableDevice, open_device


_publish_lock = Lock()


@dataclass(frozen=True)
class ExistingBook:
    folder: DeviceObject
    contents: tuple[tuple[str, str, bool, int | None], ...]


@dataclass(frozen=True)
class AndroidTransferPlan:
    device: PortableDevice
    title: str
    tracks: tuple[TransferTrack, ...]
    create_shelf: bool
    existing_book: ExistingBook | None = None

    @property
    def total_bytes(self) -> int:
        return sum(track.size for track in self.tracks)


def _find(storage, parent, name) -> DeviceObject | None:
    entries = [item for item in storage.children(parent) if item.name.casefold() == name.casefold()]
    if len(entries) > 1:
        raise OSError(f"More than one item on the phone is named {name}.")
    return entries[0] if entries else None


def _same_object(left: DeviceObject | None, right: DeviceObject) -> bool:
    if left is None:
        return False
    if left.persistent_id and right.persistent_id:
        return left.persistent_id == right.persistent_id
    return left.identifier == right.identifier


def _snapshot(storage, folder: DeviceObject) -> ExistingBook:
    contents = tuple(
        (item.name, item.persistent_id or item.identifier, item.folder, item.size)
        for item in sorted(storage.children(folder.identifier), key=lambda item: (item.name, item.identifier))
    )
    return ExistingBook(folder, contents)


def _destination(storage, size):
    root, free = storage.internal_storage()
    if free is not None and free < size:
        raise OSError("There is not enough free space on the phone for this book.")
    shelf = _find(storage, root, "Audiobooks")
    if shelf is not None and not shelf.folder:
        raise OSError("Audiobooks exists on the phone and is not a folder.")
    return root, shelf


def prepare_android_transfer(source: Path, title: str, device: PortableDevice) -> AndroidTransferPlan:
    title = _safe_name(title, 100)
    tracks = prepare_tracks(source)
    with open_device(device.identifier) as storage:
        _, shelf = _destination(storage, sum(track.size for track in tracks))
        folder = _find(storage, shelf.identifier, title) if shelf else None
        if folder is not None and not folder.folder:
            raise FileExistsError(f"{title} exists in Audiobooks and is not a book folder.")
        existing = _snapshot(storage, folder) if folder else None
    return AndroidTransferPlan(device, title, tracks, shelf is None, existing)


def _check_existing(storage, parent, plan: AndroidTransferPlan) -> DeviceObject | None:
    current = _find(storage, parent, plan.title)
    expected = plan.existing_book
    if expected is None and current is None:
        return None
    if expected and current and current.folder and _same_object(current, expected.folder):
        if _snapshot(storage, current).contents == expected.contents:
            return current
    raise FileExistsError("The destination book changed. Open Send again to review the destination.")


def _publish(storage, parent, staging, plan: AndroidTransferPlan) -> None:
    previous = _check_existing(storage, parent, plan)
    if previous is None:
        storage.rename(staging.identifier, plan.title)
        if not _same_object(_find(storage, parent, plan.title), staging):
            raise OSError("The phone did not confirm the final book folder.")
        return

    backup_name = f"AbCS previous {uuid4().hex[:12]}"
    try:
        storage.rename(previous.identifier, backup_name)
        backup = _find(storage, parent, backup_name)
        if not _same_object(backup, previous):
            raise OSError("The phone did not confirm the previous book folder.")
        if _find(storage, parent, plan.title) is not None:
            raise FileExistsError("The book name is already in use on the phone.")
        storage.rename(staging.identifier, plan.title)
        if not _same_object(_find(storage, parent, plan.title), staging):
            raise OSError("The phone did not confirm the replacement book folder.")
    except OSError:
        try:
            current = _find(storage, parent, plan.title)
            if not _same_object(current, previous):
                backup = _find(storage, parent, backup_name)
                if current is not None or not _same_object(backup, previous):
                    raise OSError("The previous book could not be restored automatically.")
                storage.rename(backup.identifier, previous.name)
                if not _same_object(_find(storage, parent, previous.name), previous):
                    raise OSError("The phone did not confirm restoration of the previous book.")
        except OSError as recovery_error:
            raise OverwriteRecoveryNeeded(
                f"The replacement stopped. Reconnect the phone. If the previous book is missing, "
                f"look for {backup_name} in Audiobooks."
            ) from recovery_error
        raise

    try:
        storage.delete_tree(backup.identifier)
    except OSError as error:
        raise PublishedWithBackup(Path("Audiobooks") / plan.title, Path("Audiobooks") / backup_name) from error


def copy_to_android(
    plan: AndroidTransferPlan, *, overwrite: bool = False,
    cancelled: Callable[[], bool], progress: Callable[[int], None],
) -> Path:
    if plan.existing_book is not None and not overwrite:
        raise FileExistsError("Confirm replacing the existing book on the phone.")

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
        root, shelf = _destination(storage, plan.total_bytes)
        if shelf is None and not plan.create_shelf:
            raise OSError("The Audiobooks folder changed. Open Send again to review the destination.")
        check_cancelled()
        parent = shelf.identifier if shelf else storage.create_folder(root, "Audiobooks")
        _check_existing(storage, parent, plan)
        staging_name = f"AbCS transfer {uuid4().hex[:12]}"
        staging_id = storage.create_folder(parent, staging_name)
        try:
            for track in plan.tracks:
                check_cancelled()
                storage.write_track(staging_id, track, check_cancelled, update)
            items = storage.children(staging_id)
            expected = {track.name: track.size for track in plan.tracks}
            if len(items) != len(expected) or {item.name: item.size for item in items} != expected:
                raise OSError("The files on the phone did not match the expected names and sizes.")
            with _publish_lock:
                check_cancelled()
                staging = _find(storage, parent, staging_name)
                if staging is None or staging.identifier != staging_id:
                    raise OSError("The temporary transfer folder changed.")
                _publish(storage, parent, staging, plan)
        except (PublishedWithBackup, OverwriteRecoveryNeeded):
            raise
        except (OSError, TransferCancelled) as error:
            try:
                owned = _find(storage, parent, staging_name)
                if owned is not None and owned.identifier == staging_id:
                    storage.delete_tree(staging_id)
            except OSError as cleanup_error:
                raise OSError(f"{error} Check Audiobooks on the phone for {staging_name}.") from cleanup_error
            raise
    return Path("Audiobooks") / plan.title
