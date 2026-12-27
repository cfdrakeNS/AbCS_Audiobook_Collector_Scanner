"""Prepare and copy a saved MP3 audiobook to a Windows folder."""

from __future__ import annotations

import os
import re
import shutil
import stat
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from src.core.audio_launcher import resolve_preview_playlist
from src.core.library_root import resolve_book_location
from src.core.player_volumes import volume_for_folder


class PlayerProfile(Enum):
    FOLDER = "Choose folder"
    STREAM_3_SD = "Victor Reader Stream 3 SD card"


class TransferCancelled(Exception):
    """The transfer was cancelled before publishing a book."""


class MissingStreamBookshelf(ValueError):
    """The selected card does not contain the Stream's Other Books folder."""


class DestinationUnavailable(OSError):
    """The selected drive or folder can no longer be used."""


class OverwriteRecoveryNeeded(OSError):
    """An interrupted replacement left the previous book in a recovery folder."""


class PublishedWithBackup(OSError):
    """The new book was published, but its old backup could not be removed."""

    def __init__(self, path: Path, backup: Path):
        self.path = path
        self.backup = backup
        super().__init__(f"Book copied to {path}. If the previous copy is still at {backup}, you can remove it.")


@dataclass(frozen=True)
class TransferTrack:
    source: Path
    name: str
    size: int


@dataclass(frozen=True)
class TransferPlan:
    destination: Path
    destination_identity: tuple[int, int, int | None]
    book_folder: Path
    tracks: tuple[TransferTrack, ...]
    staging_parent: Path
    staging_parent_identity: tuple[int, int, int | None]
    profile: PlayerProfile
    existing_book: os.stat_result | None

    @property
    def total_bytes(self) -> int:
        return sum(track.size for track in self.tracks)


def resolve_send_source(
    book_id: int | None,
    stored_path: str,
    collection_root: str = "",
    import_dir: str = "",
) -> Path:
    """Resolve a saved path using Listen's path remapping, without discovery."""
    if not book_id:
        raise ValueError("Save the book before sending it to a player.")
    resolved = resolve_book_location(stored_path, collection_root, import_dir)
    if not resolved or not Path(resolved).exists():
        raise ValueError("Open Listen to repair the book path and save it before sending.")
    return Path(resolved).resolve(strict=True)


def _safe_name(name: str, limit: int) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().rstrip(". ")
    name = name or "Book"
    if re.fullmatch(r"CON|PRN|AUX|NUL|(?:COM|LPT)[1-9¹²³]", name.split(".")[0].rstrip(), re.I):
        name = "_" + name
    return name[:limit].rstrip(". ")


def _folder_identity(folder: Path) -> tuple[int, int, int | None]:
    info = folder.stat()
    if not stat.S_ISDIR(info.st_mode):
        raise NotADirectoryError(str(folder))
    serial = None
    if os.name == "nt":
        volume = volume_for_folder(folder)
        if volume.read_only:
            raise PermissionError(f"The volume at {volume.root} is read-only.")
        serial = volume.serial
    return info.st_dev, info.st_ino, serial


def _check_book_path(folder: Path, source: Path) -> None:
    if folder == source or folder.is_relative_to(source) or source.is_relative_to(folder):
        raise ValueError("Choose a destination outside the source book.")


def _check_length(path: Path) -> None:
    if len(str(path).encode("utf-16-le")) // 2 >= 260:
        raise ValueError(f"Choose a shorter destination path. This path is too long: {path}")


def prepare_transfer(
    source: Path,
    destination: Path,
    title: str,
    *,
    expected_volume_serial: int | None = None,
    profile: PlayerProfile = PlayerProfile.FOLDER,
) -> TransferPlan:
    """Snapshot the copy layout and check the source and destination."""
    source = source.resolve(strict=True)
    try:
        destination = destination.resolve(strict=True)
        identity = _folder_identity(destination)
    except OSError as error:
        raise _destination_unavailable(destination) from error
    if expected_volume_serial is not None and identity[2] != expected_volume_serial:
        raise OSError("The destination changed. Select it again before sending.")
    if destination.is_relative_to(source):
        raise ValueError("Choose a destination outside the source book.")

    staging_parent = destination
    staging_parent_identity = identity
    if profile is PlayerProfile.STREAM_3_SD:
        shelf = staging_parent / "$VROtherBooks"
        try:
            resolved_shelf = shelf.resolve(strict=True)
            identity = _folder_identity(resolved_shelf)
        except (FileNotFoundError, NotADirectoryError) as error:
            raise MissingStreamBookshelf(
                "The selected location has no $VROtherBooks folder.\n\n"
                "Initialize the SD card in the Victor Reader Stream 3.\n\n"
                "Reinsert the card in the PC's card reader and select the card's root folder."
            ) from error
        if resolved_shelf != shelf or (identity[0], identity[2]) != (
            staging_parent_identity[0], staging_parent_identity[2]
        ):
            raise ValueError("Select an SD card with a local $VROtherBooks bookshelf.")
        destination = resolved_shelf

    playlist = resolve_preview_playlist(str(source))
    if playlist.error:
        raise ValueError(playlist.error)
    for path in playlist.files:
        if path.suffix.lower() != ".mp3":
            raise ValueError(f"Only MP3 books can be sent. Unsupported track: {path.name}")

    name = _safe_name(title, 100)
    existing = _matching_book_folder(destination, name)
    book_folder = existing or destination / name
    existing_book = _book_folder_stat(existing) if existing is not None else None
    _check_book_path(book_folder, source)
    width = max(3, len(str(len(playlist.files))))
    tracks = []
    for index, path in enumerate(playlist.files, 1):
        with path.open("rb") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise ValueError(f"This track is not a regular file: {path}")
        # 4 GiB minus one byte is the FAT32 limit for removable media.
        if info.st_size >= 2**32:
            raise ValueError(f"This track exceeds the removable-media size limit: {path.name}")
        name = f"{index:0{width}d} - {_safe_name(path.stem, 100)}.mp3"
        _check_length(book_folder / name)
        _check_length(staging_parent / (".abcs-send-" + "0" * 8) / name)
        tracks.append(TransferTrack(path, name, info.st_size))

    plan = TransferPlan(
        destination, identity, book_folder, tuple(tracks),
        staging_parent, staging_parent_identity, profile, existing_book,
    )
    _check_space_and_destination(plan)
    # Verify directory permissions before presenting a transfer for confirmation.
    with tempfile.TemporaryDirectory(prefix=".abcs-check-", dir=staging_parent) as probe:
        with (Path(probe) / "write-test").open("xb") as handle:
            handle.write(b"\0")
    if destination != staging_parent:
        with tempfile.NamedTemporaryFile(prefix=".abcs-check-", suffix=".tmp", dir=destination) as probe:
            probe.write(b"\0")
    _check_destination(plan)
    return plan


def _destination_unavailable(destination: Path) -> DestinationUnavailable:
    return DestinationUnavailable(
        "The destination folder is unavailable. If you removed the drive, reconnect it. "
        f"Select the destination again and retry. Folder: {destination}"
    )


def _interrupted_destination(staging: Path) -> DestinationUnavailable:
    return DestinationUnavailable(
        "The copy stopped because the destination drive was disconnected or the folder became unavailable. "
        "Reconnect the original drive, select the destination again, and retry. "
        f"If the partial folder {staging.name} is still in {staging.parent}, you can delete it."
    )


def _check_destination_identity(plan: TransferPlan) -> None:
    try:
        identity = _folder_identity(plan.destination)
        staging_identity = (
            identity if plan.staging_parent == plan.destination else _folder_identity(plan.staging_parent)
        )
    except OSError as error:
        raise _destination_unavailable(plan.destination) from error
    if identity != plan.destination_identity or staging_identity != plan.staging_parent_identity:
        raise DestinationUnavailable(
            "The destination changed. Select the original drive or choose another destination and retry."
        )


def _matching_book_folder(destination: Path, name: str) -> Path | None:
    matches = [child for child in destination.iterdir() if child.name.casefold() == name.casefold()]
    if len(matches) > 1:
        raise FileExistsError(f"More than one destination matches {name}. Rename one before sending.")
    return matches[0] if matches else None


def _book_folder_stat(path: Path) -> os.stat_result:
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise FileExistsError(f"The destination {path} exists and cannot be overwritten as a book folder.")
    return info


def _same_book_folder(info: os.stat_result, expected: os.stat_result) -> bool:
    return os.path.samestat(info, expected) and info.st_mtime_ns == expected.st_mtime_ns


def _check_destination(plan: TransferPlan) -> None:
    _check_destination_identity(plan)
    existing = _matching_book_folder(plan.destination, plan.book_folder.name)
    if plan.existing_book is None:
        if existing is not None:
            raise FileExistsError(f"A destination named {plan.book_folder.name} already exists. Review the transfer again.")
        return
    if existing is None or not _same_book_folder(_book_folder_stat(existing), plan.existing_book):
        raise FileExistsError(f"The existing book folder changed. Review the transfer again: {plan.book_folder}")


def _publish_book(plan: TransferPlan, staged: Path) -> tuple[Path, os.stat_result] | None:
    """Publish the staged book, retaining a recoverable old copy until success."""
    if plan.existing_book is None:
        _check_destination(plan)
        staged.rename(plan.book_folder)
        return None

    backup_root = Path(tempfile.mkdtemp(prefix=".abcs-previous-", dir=plan.staging_parent))
    backup = backup_root / "book"
    moved = False
    try:
        _check_destination(plan)
        plan.book_folder.rename(backup)
        moved = True
        # Removable filesystems can assign a different identity or timestamp when
        # a directory is moved. Check the original in place, then track the backup
        # using its metadata at the new path.
        backup_info = _book_folder_stat(backup)
        _check_destination_identity(plan)
        staged.rename(plan.book_folder)
    except OSError:
        try:
            _check_destination_identity(plan)
            if moved:
                backup.rename(plan.book_folder)
        except OSError as rollback_error:
            if moved:
                raise OverwriteRecoveryNeeded(
                    f"The replacement stopped. Reconnect the original drive if needed. "
                    f"The previous book may still be at {backup}. Use that folder to recover "
                    f"the previous copy before retrying. Partial new copy: {staged}."
                ) from rollback_error
        else:
            try:
                backup_root.rmdir()
            except OSError:
                pass
        raise
    return backup_root, backup_info


def _check_space_and_destination(plan: TransferPlan) -> None:
    _check_destination(plan)
    if shutil.disk_usage(plan.destination).free < plan.total_bytes:
        raise OSError("There is not enough free space for this book.")


def copy_book(
    plan: TransferPlan,
    *,
    overwrite: bool = False,
    cancelled: Callable[[], bool] = lambda: False,
    progress: Callable[[int], None] = lambda _bytes: None,
) -> Path:
    """Stage a book, then publish it, replacing an existing folder only if confirmed."""
    if os.name != "nt":
        raise OSError("Sending a book is currently supported on Windows.")

    if plan.existing_book is not None and not overwrite:
        raise FileExistsError(f"Confirm overwriting the existing book folder: {plan.book_folder}")

    def check_cancelled() -> None:
        if cancelled():
            raise TransferCancelled("The book transfer was cancelled.")

    check_cancelled()
    _check_space_and_destination(plan)

    try:
        staging = Path(tempfile.mkdtemp(prefix=".abcs-send-", dir=plan.staging_parent))
    except OSError:
        _check_destination_identity(plan)
        raise

    try:
        staging_identity = staging.stat()
    except OSError:
        try:
            _check_destination_identity(plan)
        except DestinationUnavailable as unavailable:
            raise _interrupted_destination(staging) from unavailable
        raise

    try:
        copied = 0
        for track in plan.tracks:
            check_cancelled()
            _check_destination(plan)
            with track.source.open("rb") as source, (staging / track.name).open("xb") as target:
                while chunk := source.read(1024 * 1024):
                    check_cancelled()
                    target.write(chunk)
                    copied += len(chunk)
                    progress(copied)
        actual = {path.name: path.stat().st_size for path in staging.iterdir()}
        if actual != {track.name: track.size for track in plan.tracks}:
            raise OSError("The copied files did not match the expected names and sizes.")
        check_cancelled()
        backup_result = _publish_book(plan, staging)
    except OverwriteRecoveryNeeded:
        # A disconnected drive may still contain both copies. Keep them for recovery.
        raise
    except BaseException as error:
        try:
            _check_destination_identity(plan)
            if not os.path.samestat(staging.stat(), staging_identity):
                raise OSError("The partial folder could not be identified.")
            shutil.rmtree(staging)
        except DestinationUnavailable as unavailable:
            raise _interrupted_destination(staging) from unavailable
        except OSError as cleanup_error:
            # A drive can be removed after the identity check or during cleanup.
            try:
                _check_destination_identity(plan)
            except DestinationUnavailable as unavailable:
                raise _interrupted_destination(staging) from unavailable
            reason = getattr(error, "strerror", None) or str(error)
            raise OSError(
                f"{reason} If the partial folder {staging.name} is still in "
                f"{staging.parent}, delete it before retrying."
            ) from cleanup_error
        raise
    if backup_result is not None:
        backup_root, backup_info = backup_result
        backup = backup_root / "book"
        try:
            _check_destination_identity(plan)
            if not _same_book_folder(_book_folder_stat(backup), backup_info):
                raise OSError("The previous book backup changed.")
            shutil.rmtree(backup)
            backup_root.rmdir()
        except OSError as error:
            raise PublishedWithBackup(plan.book_folder, backup) from error
    return plan.book_folder
