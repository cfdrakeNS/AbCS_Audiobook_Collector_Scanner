"""Prepare and copy a saved audiobook to mounted media."""

from __future__ import annotations

import ctypes
import hashlib
import os
import re
import shutil
import stat
import tempfile
import time
import sys
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from threading import Lock

from src.core.audio_launcher import resolve_preview_playlist
from src.core.library_root import resolve_book_location
from src.core.player_volumes import SEND_SUPPORTED, volume_for_folder


_publish_lock = Lock()


class PlayerProfile(Enum):
    STREAM_3_SD = ("Victor Reader Stream 3 SD card", "Victor Reader Stream 3", "SD card")
    STRATUS_SD = ("Stratus M SD", "Victor Reader Stratus M", "SD card")
    STRATUS_USB = ("Stratus M USB", "Victor Reader Stratus M", "USB flash drive")
    NLS_DA2_USB = ("NLS Digital Advanced Player 2 USB drive", "NLS Digital Advanced Player 2", "USB flash drive")
    SENSEPLAYER_MICROSD = ("SensePlayer microSD card", "SensePlayer", "microSD card")
    JOY_SD = ("Joy Player SD", "APH Joy Player", "SD card")
    JOY_USB = ("Joy Player USB", "APH Joy Player", "USB flash drive")
    ANDROID_USB = ("Android phone or tablet USB", "Android phone or tablet", "USB")
    USB_STICK = ("USB flash drive", "USB flash drive", "USB flash drive")
    SD_CARD = ("SD card", "SD card", "SD card")
    # Keep previously saved destinations usable. New entries specify SD or USB.
    FOLDER = ("Choose folder", "Choose folder", "Windows folder")
    STRATUS_M = ("Victor Reader Stratus4 M or 12 M SD card or USB drive", "Victor Reader Stratus M", "Saved SD card or USB drive")
    JOY_PLAYER = ("APH Joy Player SD card or USB drive", "APH Joy Player", "Saved SD card or USB drive")

    def __new__(cls, value: str, player_name: str, method: str):
        profile = object.__new__(cls)
        profile._value_ = value
        profile.player_name = player_name
        profile.method = method
        return profile

    @property
    def named_player(self) -> bool:
        return self not in (PlayerProfile.USB_STICK, PlayerProfile.SD_CARD, PlayerProfile.FOLDER)

    @property
    def other_books(self) -> bool:
        return self in (
            PlayerProfile.STREAM_3_SD, PlayerProfile.STRATUS_SD,
            PlayerProfile.STRATUS_USB, PlayerProfile.STRATUS_M,
        )

    @classmethod
    def selectable(cls) -> tuple[PlayerProfile, ...]:
        legacy = (cls.FOLDER, cls.STRATUS_M, cls.JOY_PLAYER)
        return tuple(
            profile for profile in cls if profile not in legacy
            and (profile is not cls.ANDROID_USB or sys.platform == "win32")
        )


class TransferCancelled(Exception):
    """The transfer was cancelled before publishing a book."""


class MissingOtherBooksShelf(ValueError):
    """The selected media does not contain the player's Other Books folder."""


class DestinationUnavailable(OSError):
    """The selected drive or folder can no longer be used."""


class OverwriteRecoveryNeeded(OSError):
    """An interrupted replacement left the previous book in a recovery folder."""


class PublishedWithCleanupNeeded(OSError):
    """The new book was published, but temporary cleanup could not be completed."""

    def __init__(self, path: Path, cleanup_path: Path):
        self.path = path
        self.cleanup_path = cleanup_path
        super().__init__(f"Book copied to {path}. Cleanup could not be completed at {cleanup_path}.")


class PublishedWithBackup(PublishedWithCleanupNeeded):
    """The new book was published, but its old backup could not be removed."""

    def __init__(self, path: Path, backup: Path):
        self.backup = backup
        super().__init__(path, backup)


@dataclass(frozen=True)
class TransferTrack:
    source: Path
    name: str
    size: int


@dataclass(frozen=True)
class TransferPlan:
    destination: Path
    destination_identity: tuple[int, int, int | None] | None
    book_folder: Path
    tracks: tuple[TransferTrack, ...]
    staging_parent: Path
    staging_parent_identity: tuple[int, int, int | None]
    profile: PlayerProfile
    existing_book: os.stat_result | None
    single_file: bool = False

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
        raise ValueError("Book not found.")
    return Path(resolved).resolve(strict=True)


def _safe_name(name: str, limit: int) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().rstrip(". ")
    name = name or "Book"
    if re.fullmatch(r"CON|PRN|AUX|NUL|(?:COM|LPT)[1-9¹²³]", name.split(".")[0].rstrip(), re.I):
        name = "_" + name
    return name[:limit].rstrip(". ")


def _folder_identity(folder: Path, *, mounted: bool = False) -> tuple[int, int, int | None]:
    info = folder.stat()
    if not stat.S_ISDIR(info.st_mode):
        raise NotADirectoryError(str(folder))
    serial = None
    if os.name == "nt" or mounted:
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


def prepare_tracks(source: Path) -> tuple[TransferTrack, ...]:
    playlist = resolve_preview_playlist(str(source))
    if playlist.error:
        raise ValueError(playlist.error)
    for path in playlist.files:
        if path.suffix.lower() not in {".mp3", ".m4a", ".m4b"}:
            raise ValueError(f"Only MP3, M4A, and M4B books can be sent. Unsupported track: {path.name}")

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
        name = f"{index:0{width}d} - {_safe_name(path.stem, 100)}{path.suffix}"
        tracks.append(TransferTrack(path, name, info.st_size))
    return tuple(tracks)


def prepare_transfer(
    source: Path,
    destination: Path,
    title: str,
    *,
    expected_volume_serial: int | None = None,
    profile: PlayerProfile = PlayerProfile.FOLDER,
    single_file_direct: bool = False,
) -> TransferPlan:
    """Snapshot the copy layout and check the source and destination."""
    source = source.resolve(strict=True)
    try:
        destination = destination.resolve(strict=True)
        identity = _folder_identity(destination, mounted=expected_volume_serial is not None)
    except OSError as error:
        raise _destination_unavailable(destination) from error
    if expected_volume_serial is not None and identity[2] != expected_volume_serial:
        raise OSError("The destination changed. Select it again before sending.")
    if destination.is_relative_to(source):
        raise ValueError("Choose a destination outside the source book.")

    tracks = prepare_tracks(source)
    single_file = len(tracks) == 1 and (
        single_file_direct or profile is PlayerProfile.STREAM_3_SD
    )
    staging_parent = destination
    staging_parent_identity = identity
    if profile.other_books:
        shelf = staging_parent / "$VROtherBooks"
        if profile in (PlayerProfile.STRATUS_USB, PlayerProfile.STREAM_3_SD) and not os.path.lexists(shelf):
            # Creating the bookshelf belongs to the confirmed transfer.
            destination, identity = shelf, None
        else:
            try:
                resolved_shelf = shelf.resolve(strict=True)
                identity = _folder_identity(resolved_shelf, mounted=staging_parent_identity[2] is not None)
            except (FileNotFoundError, NotADirectoryError) as error:
                if profile is PlayerProfile.STRATUS_M:
                    instructions = (
                        "Initialize SD media in the Stratus M. "
                        "For a USB drive, edit this destination and select USB flash drive."
                    )
                elif profile is PlayerProfile.STRATUS_USB:
                    instructions = "Choose a USB drive whose Other Books location is a folder."
                else:
                    instructions = f"Initialize the SD card in the {profile.player_name}."
                raise MissingOtherBooksShelf(
                    f"The selected location has no $VROtherBooks folder.\n\n{instructions}\n\n"
                    "Reinsert the media and select its root in AbCS."
                ) from error
            if resolved_shelf != shelf or (identity[0], identity[2]) != (
                staging_parent_identity[0], staging_parent_identity[2]
            ):
                raise ValueError("Select media with a local $VROtherBooks bookshelf.")
            destination = resolved_shelf

    name = _safe_name(title, 100)
    output_name = f"{name}{tracks[0].source.suffix}" if single_file else name
    existing = _matching_book_folder(destination, output_name) if identity is not None else None
    book_folder = existing or destination / output_name
    existing_book = _target_stat(existing, single_file=single_file) if existing is not None else None
    _check_book_path(book_folder, source)
    for track in tracks:
        _check_length(book_folder if single_file else book_folder / track.name)
        _check_length(staging_parent / (".abcs-send-" + "0" * 8) / track.name)

    plan = TransferPlan(
        destination, identity, book_folder, tracks,
        staging_parent, staging_parent_identity, profile, existing_book, single_file,
    )
    _check_space_and_destination(plan)
    # Verify directory permissions before presenting a transfer for confirmation.
    with tempfile.TemporaryDirectory(prefix=".abcs-check-", dir=staging_parent) as probe:
        with (Path(probe) / "write-test").open("xb") as handle:
            handle.write(b"\0")
    if identity is not None and destination != staging_parent:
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
        mounted = plan.staging_parent_identity[2] is not None
        staging_identity = _folder_identity(plan.staging_parent, mounted=mounted)
        identity = (
            _folder_identity(plan.destination, mounted=mounted)
            if plan.destination_identity is not None and plan.destination != plan.staging_parent
            else staging_identity
        )
    except OSError as error:
        raise _destination_unavailable(plan.staging_parent) from error
    if staging_identity != plan.staging_parent_identity or (
        plan.destination_identity is not None and identity != plan.destination_identity
    ):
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


def _target_stat(path: Path, *, single_file: bool) -> os.stat_result:
    if not single_file:
        return _book_folder_stat(path)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise FileExistsError(f"The destination {path} exists and cannot be overwritten as a book file.")
    return info


def _same_book_folder(info: os.stat_result, expected: os.stat_result) -> bool:
    return os.path.samestat(info, expected) and info.st_mtime_ns == expected.st_mtime_ns


def _check_destination(plan: TransferPlan) -> None:
    _check_destination_identity(plan)
    if plan.destination_identity is None:
        if os.path.lexists(plan.destination):
            raise FileExistsError("The Other Books folder appeared. Review the transfer again.")
        return
    existing = _matching_book_folder(plan.destination, plan.book_folder.name)
    if plan.existing_book is None:
        if existing is not None:
            raise FileExistsError(f"A destination named {plan.book_folder.name} already exists. Review the transfer again.")
        return
    if existing is None or not _same_book_folder(
        _target_stat(existing, single_file=plan.single_file), plan.existing_book
    ):
        kind = "book file" if plan.single_file else "book folder"
        raise FileExistsError(f"The existing {kind} changed. Review the transfer again: {plan.book_folder}")


def _publish_book(plan: TransferPlan, staged: Path) -> tuple[Path, os.stat_result] | None:
    """Publish the staged book, retaining a recoverable old copy until success."""
    if plan.single_file:
        staged_file = staged / plan.tracks[0].name
        if plan.existing_book is None:
            _check_destination(plan)
            _rename_without_replacing(staged_file, plan.book_folder)
            return None

        backup_root = Path(tempfile.mkdtemp(prefix=".abcs-previous-", dir=plan.staging_parent))
        backup = backup_root / "book"
        moved = False
        try:
            _check_destination(plan)
            plan.book_folder.rename(backup)
            moved = True
            backup_info = _target_stat(backup, single_file=True)
            _check_destination_identity(plan)
            _rename_without_replacing(staged_file, plan.book_folder)
        except OSError:
            try:
                _check_destination_identity(plan)
                if moved:
                    _rename_without_replacing(backup, plan.book_folder)
            except OSError as rollback_error:
                if moved:
                    raise OverwriteRecoveryNeeded(
                        f"The replacement stopped. Reconnect the original drive if needed. "
                        f"The previous file may still be at {backup}. Use it to recover the previous copy. "
                        f"Partial new copy: {staged_file}."
                    ) from rollback_error
            else:
                try:
                    backup_root.rmdir()
                except OSError:
                    pass
            raise
        return backup_root, backup_info

    if plan.existing_book is None:
        _check_destination(plan)
        _rename_without_replacing(staged, plan.book_folder)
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
        _rename_without_replacing(staged, plan.book_folder)
    except OSError:
        try:
            _check_destination_identity(plan)
            if moved:
                _rename_without_replacing(backup, plan.book_folder)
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


def _rename_without_replacing(source: Path, destination: Path) -> None:
    if sys.platform != "linux":
        source.rename(destination)
        return
    # POSIX rename can silently replace an empty directory created by another program.
    # Linux renameat2 lets publication and rollback fail safely instead.
    rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if rename is None:
        raise OSError("This Linux system does not support safe transfer publication.")
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    at_fdcwd, rename_noreplace = -100, 1
    if rename(at_fdcwd, os.fsencode(source), at_fdcwd, os.fsencode(destination), rename_noreplace):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(destination))


def _check_space_and_destination(plan: TransferPlan) -> None:
    _check_destination(plan)
    if shutil.disk_usage(plan.staging_parent).free < plan.total_bytes:
        raise OSError("There is not enough free space for this book.")


def _remove_empty_backup_folder(plan: TransferPlan, folder: Path) -> None:
    """Allow Windows to release temporary handles after deleting the old book."""
    identity = _book_folder_stat(folder)
    for delay in (0, 0.05, 0.15, 0.3):
        if delay:
            time.sleep(delay)
        _check_destination_identity(plan)
        try:
            if not os.path.samestat(_book_folder_stat(folder), identity):
                raise OSError("The cleanup folder changed.")
            folder.rmdir()
            return
        except FileNotFoundError:
            return
        except OSError as error:
            # Access denied, sharing violation or a directory still marked as nonempty.
            if getattr(error, "winerror", None) not in (5, 32, 145) or delay == 0.3:
                raise


def copy_book(
    plan: TransferPlan,
    *,
    overwrite: bool = False,
    cancelled: Callable[[], bool] = lambda: False,
    progress: Callable[[int], None] = lambda _bytes: None,
) -> Path:
    """Stage a book, then publish it, replacing an existing folder only if confirmed."""
    if not SEND_SUPPORTED:
        raise OSError("Sending a book is supported on Windows and Linux.")

    if plan.existing_book is not None and not overwrite:
        kind = "file" if plan.single_file else "folder"
        raise FileExistsError(f"Confirm overwriting the existing book {kind}: {plan.book_folder}")

    def check_cancelled() -> None:
        if cancelled():
            raise TransferCancelled("The book transfer was cancelled.")

    check_cancelled()
    _check_space_and_destination(plan)
    if plan.destination_identity is None:
        check_cancelled()
        _check_destination(plan)
        plan.destination.mkdir()
        identity = _folder_identity(plan.destination, mounted=plan.staging_parent_identity[2] is not None)
        if plan.destination.resolve(strict=True) != plan.destination or identity[::2] != plan.staging_parent_identity[::2]:
            raise DestinationUnavailable("The Other Books folder is no longer on the selected drive.")
        plan = replace(plan, destination_identity=identity)
        _check_destination(plan)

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

    staging_cleanup_error: OSError | None = None
    try:
        copied = 0
        for track in plan.tracks:
            check_cancelled()
            _check_destination(plan)
            source_digest = hashlib.sha256()
            track_bytes = 0
            with track.source.open("rb") as source, (staging / track.name).open("xb") as target:
                while chunk := source.read(1024 * 1024):
                    check_cancelled()
                    target.write(chunk)
                    source_digest.update(chunk)
                    copied += len(chunk)
                    track_bytes += len(chunk)
                    progress(copied)
            if track_bytes != track.size:
                raise OSError(f"The source changed during transfer: {track.source.name}")
            staged_digest = hashlib.sha256()
            with (staging / track.name).open("rb") as staged_track:
                while chunk := staged_track.read(1024 * 1024):
                    staged_digest.update(chunk)
            if staged_digest.digest() != source_digest.digest():
                raise OSError(f"The copied bytes did not match the source: {track.name}")
        actual = {path.name: path.stat().st_size for path in staging.iterdir()}
        if actual != {track.name: track.size for track in plan.tracks}:
            raise OSError("The copied files did not match the expected names and sizes.")
        # Keep the final destination check and rename together across Send workers.
        # Copying and verifying the tracks can still run concurrently.
        with _publish_lock:
            check_cancelled()
            backup_result = _publish_book(plan, staging)
        if plan.single_file:
            try:
                _check_destination_identity(plan)
                if not os.path.samestat(staging.stat(), staging_identity):
                    raise OSError("The temporary transfer folder changed.")
                staging.rmdir()
            except OSError as error:
                staging_cleanup_error = error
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
            if plan.single_file:
                if not _same_book_folder(_target_stat(backup, single_file=True), backup_info):
                    raise OSError("The previous book backup changed.")
                backup.unlink()
                backup_root.rmdir()
            else:
                if not _same_book_folder(_book_folder_stat(backup), backup_info):
                    raise OSError("The previous book backup changed.")
                shutil.rmtree(backup)
                _remove_empty_backup_folder(plan, backup_root)
        except OSError as error:
            raise PublishedWithBackup(plan.book_folder, backup) from error
    if staging_cleanup_error is not None:
        raise PublishedWithCleanupNeeded(plan.book_folder, staging) from staging_cleanup_error
    return plan.book_folder
