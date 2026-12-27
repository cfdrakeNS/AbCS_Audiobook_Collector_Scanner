import os
from pathlib import Path

import pytest

from src.core.player_transfer import (
    TransferCancelled,
    copy_book,
    prepare_transfer,
    resolve_send_source,
)


requires_windows = pytest.mark.skipif(os.name != "nt", reason="Windows transfer support")


def test_send_requires_saved_usable_path(tmp_path):
    collection = tmp_path / "collection"
    collection.mkdir()
    track = collection / "book.mp3"
    track.write_bytes(b"audio")

    assert resolve_send_source(1, str(track)) == track
    assert resolve_send_source(1, "book.mp3", str(collection)) == track
    assert resolve_send_source(1, "book.mp3", import_dir=str(collection)) == track
    with pytest.raises(ValueError, match="Save the book"):
        resolve_send_source(None, str(track))
    for path in ("", "missing.mp3"):
        with pytest.raises(ValueError, match="repair the book path"):
            resolve_send_source(1, path, str(collection))


@requires_windows
def test_copy_flattens_discs_in_playlist_order(tmp_path):
    source = tmp_path / "source"
    destination = tmp_path / "player"
    destination.mkdir()
    for number in (2, 1):
        disc = source / f"Disc {number}"
        disc.mkdir(parents=True)
        (disc / "01.mp3").write_bytes(bytes([number]))

    plan = prepare_transfer(source, destination, "Book")
    result = copy_book(plan)

    assert result == destination / "Book"
    assert [(path.name, path.read_bytes()) for path in sorted(result.iterdir())] == [
        ("001 - 01.mp3", b"\x01"),
        ("002 - 01.mp3", b"\x02"),
    ]
    assert list(destination.iterdir()) == [result]


def test_prepare_rejects_mixed_formats_and_source_overlap(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "01.mp3").write_bytes(b"audio")
    (source / "02.flac").write_bytes(b"audio")

    with pytest.raises(ValueError, match="Unsupported track: 02.flac"):
        prepare_transfer(source, tmp_path, "Book")
    with pytest.raises(ValueError, match="outside the source"):
        prepare_transfer(source, source, "Book")


@requires_windows
def test_collision_preserves_existing_book(tmp_path):
    track = tmp_path / "source.mp3"
    track.write_bytes(b"source")
    initial = prepare_transfer(track, tmp_path, "Book")
    existing = tmp_path / "BOOK"
    existing.mkdir()
    protected = existing / "unrelated.mp3"
    protected.write_bytes(b"existing")

    with pytest.raises(FileExistsError):
        copy_book(initial)
    with pytest.raises(FileExistsError):
        prepare_transfer(track, tmp_path, "Book")

    plan = prepare_transfer(track, tmp_path, "Book", allow_suffix=True)
    assert copy_book(plan) == tmp_path / "Book (2)"
    assert protected.read_bytes() == b"existing"


@requires_windows
@pytest.mark.parametrize("interrupt", ["cancel", "write failure"])
def test_interrupted_copy_cleans_up_owned_staging(tmp_path, monkeypatch, interrupt):
    track = tmp_path / "source.mp3"
    track.write_bytes(b"source")
    plan = prepare_transfer(track, tmp_path, "Book")
    started = False

    def progress(_copied):
        nonlocal started
        started = True

    if interrupt == "write failure":
        original_open = Path.open

        def fail_write(path, mode="r", *args, **kwargs):
            if mode == "xb":
                raise OSError("Simulated write failure")
            return original_open(path, mode, *args, **kwargs)

        monkeypatch.setattr(Path, "open", fail_write)

    expected = TransferCancelled if interrupt == "cancel" else OSError
    with pytest.raises(expected):
        copy_book(plan, cancelled=lambda: started, progress=progress)

    assert list(tmp_path.iterdir()) == [track]
    assert track.read_bytes() == b"source"


@requires_windows
def test_discovery_filters_empty_fixed_and_read_only_drives(monkeypatch):
    from types import SimpleNamespace

    from src.core import player_volumes

    kernel = SimpleNamespace(
        GetLogicalDrives=lambda: sum(1 << n for n in range(2, 6)),
        GetDriveTypeW=lambda root: 3 if root.value.startswith("C") else 2,
    )

    def read_volume(root):
        if root.drive == "D:":
            raise OSError("Empty reader")
        return player_volumes.WindowsVolume(root, "Test", 42, "FAT32", root.drive == "E:")

    monkeypatch.setattr(player_volumes, "_kernel32", lambda: kernel)
    monkeypatch.setattr(player_volumes, "_volume_at_root", read_volume)
    assert [item.root for item in player_volumes.discover_removable_volumes()] == [Path("F:/")]


@requires_windows
def test_copy_rejects_replacement_volume(tmp_path, monkeypatch):
    from dataclasses import replace

    from src.core import player_transfer

    track = tmp_path / "source.mp3"
    track.write_bytes(b"source")
    plan = prepare_transfer(track, tmp_path, "Book")
    original = player_transfer.volume_for_folder
    monkeypatch.setattr(
        player_transfer, "volume_for_folder",
        lambda folder: replace(original(folder), serial=plan.destination_identity[2] ^ 1),
    )

    with pytest.raises(OSError, match="destination changed"):
        copy_book(plan)
    assert list(tmp_path.iterdir()) == [track]


@requires_windows
def test_prepare_reports_insufficient_space(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from src.core import player_transfer

    track = tmp_path / "source.mp3"
    track.write_bytes(b"source")
    monkeypatch.setattr(player_transfer.shutil, "disk_usage", lambda folder: SimpleNamespace(free=0))

    with pytest.raises(OSError, match="not enough free space"):
        prepare_transfer(track, tmp_path, "Book")
    assert list(tmp_path.iterdir()) == [track]


@requires_windows
def test_unplug_during_copy_reports_recovery_instead_of_windows_error(tmp_path, monkeypatch):
    from errno import EINVAL

    from src.core import player_transfer

    track = tmp_path / "source.mp3"
    track.write_bytes(b"source")
    destination = tmp_path / "player"
    destination.mkdir()
    plan = prepare_transfer(track, destination, "Book")
    original_identity = player_transfer._folder_identity
    disconnected = False

    def folder_identity(folder):
        if disconnected:
            raise OSError(EINVAL, "Invalid argument")
        return original_identity(folder)

    def unplug(_copied):
        nonlocal disconnected
        disconnected = True
        raise OSError(EINVAL, "Invalid argument")

    monkeypatch.setattr(player_transfer, "_folder_identity", folder_identity)
    with pytest.raises(player_transfer.DestinationUnavailable) as result:
        copy_book(plan, progress=unplug)

    message = str(result.value)
    partial, = destination.iterdir()
    assert partial.name.startswith(".abcs-send-")
    assert partial.name in message
    assert str(destination) in message
    assert "Reconnect the original drive" in message
    assert "Invalid argument" not in message
    assert not plan.book_folder.exists()
