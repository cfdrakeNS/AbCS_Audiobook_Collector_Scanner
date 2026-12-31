import os
from pathlib import Path

import pytest

from src.core.player_transfer import (
    TransferCancelled,
    copy_book,
    prepare_transfer,
    prepare_tracks,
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
        with pytest.raises(ValueError, match="^Book not found\\.$"):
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


def test_prepare_tracks_supports_mp3_m4a_and_m4b_and_preserves_extensions(tmp_path):
    source = tmp_path / "book"
    source.mkdir()
    (source / "01 - opening.MP3").write_bytes(b"mp3")
    (source / "02 - middle.m4a").write_bytes(b"m4a")
    (source / "03 - ending.m4b").write_bytes(b"m4b")

    tracks = prepare_tracks(source)

    assert [track.name for track in tracks] == [
        "001 - 01 - opening.MP3",
        "002 - 02 - middle.m4a",
        "003 - 03 - ending.m4b",
    ]
    assert [track.source.read_bytes() for track in tracks] == [b"mp3", b"m4a", b"m4b"]


@requires_windows
@pytest.mark.parametrize("extension", [".mp3", ".m4a", ".m4b"])
def test_single_track_is_published_directly_and_replaced_safely(tmp_path, extension):
    source = tmp_path / f"source{extension}"
    source.write_bytes(b"new")
    destination = tmp_path / "player"
    destination.mkdir()

    plan = prepare_transfer(source, destination, "Book", single_file_direct=True)

    assert plan.single_file
    output = destination / f"Book{extension}"
    assert plan.book_folder == output
    assert copy_book(plan) == output
    assert [path.name for path in destination.iterdir()] == [output.name]
    assert output.read_bytes() == b"new"

    source.write_bytes(b"replacement")
    plan = prepare_transfer(source, destination, "Book", single_file_direct=True)
    with pytest.raises(FileExistsError, match="Confirm overwriting"):
        copy_book(plan)
    assert copy_book(plan, overwrite=True) == output
    assert output.read_bytes() == b"replacement"
    assert [path.name for path in destination.iterdir()] == [output.name]


@requires_windows
def test_single_file_overwrite_restores_previous_copy_when_publish_fails(tmp_path, monkeypatch):
    source = tmp_path / "source.mp3"
    source.write_bytes(b"replacement")
    destination = tmp_path / "player"
    destination.mkdir()
    existing = destination / "Book.mp3"
    existing.write_bytes(b"previous")
    plan = prepare_transfer(source, destination, "Book", single_file_direct=True)
    original_rename = Path.rename

    def fail_publish(path, target):
        if path.parent.name.startswith(".abcs-send-"):
            raise OSError("Simulated publish failure")
        return original_rename(path, target)

    monkeypatch.setattr(Path, "rename", fail_publish)
    with pytest.raises(OSError, match="Simulated publish failure"):
        copy_book(plan, overwrite=True)

    assert existing.read_bytes() == b"previous"
    assert [path.name for path in destination.iterdir()] == ["Book.mp3"]


@requires_windows
def test_copy_preserves_unicode_names(tmp_path):
    source = tmp_path / "Épisode 東京.mp3"
    source.write_bytes(b"audio")

    result = copy_book(prepare_transfer(source, tmp_path, "Une enquête 東京"))

    assert result == tmp_path / "Une enquête 東京"
    assert (result / "001 - Épisode 東京.mp3").read_bytes() == b"audio"


@requires_windows
def test_prepare_rejects_long_output_before_creating_staging(tmp_path):
    source = tmp_path / ("é" * 100 + ".mp3")
    source.write_bytes(b"audio")
    destination = tmp_path / ("d" * 45)
    destination.mkdir()

    with pytest.raises(ValueError, match="Choose a shorter destination path"):
        prepare_transfer(source, destination, "東" * 100)

    assert list(destination.iterdir()) == []


@requires_windows
@pytest.mark.parametrize("overwrite", [False, True], ids=["new book", "replacement"])
def test_concurrent_copies_publish_only_one_complete_book(tmp_path, overwrite):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    destination = tmp_path / "player"
    destination.mkdir()
    book = destination / "Book"
    if overwrite:
        book.mkdir()
        (book / "old.mp3").write_bytes(b"previous copy")
    sources = [tmp_path / "first.mp3", tmp_path / "second.mp3"]
    plans = []
    for source in sources:
        source.write_bytes(source.stem.encode())
        plans.append(prepare_transfer(source, destination, "Book"))
    both_staged = Barrier(2, timeout=10)

    def send(plan):
        try:
            return copy_book(plan, overwrite=overwrite, progress=lambda _count: both_staged.wait())
        except FileExistsError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(send, plans))

    assert results.count(book) == 1
    winner = sources[results.index(book)]
    assert list(destination.iterdir()) == [book]
    assert [(track.name, track.read_bytes()) for track in book.iterdir()] == [
        (f"001 - {winner.name}", winner.read_bytes()),
    ]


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
    plan = prepare_transfer(track, tmp_path, "Book")
    with pytest.raises(FileExistsError, match="Confirm overwriting"):
        copy_book(plan)
    assert protected.read_bytes() == b"existing"

    assert copy_book(plan, overwrite=True) == existing
    assert list(existing.iterdir()) == [existing / "001 - source.mp3"]
    assert (existing / "001 - source.mp3").read_bytes() == b"source"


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

    def folder_identity(folder, *, mounted=False):
        if disconnected:
            raise OSError(EINVAL, "Invalid argument")
        return original_identity(folder, mounted=mounted)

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


@requires_windows
def test_stream_card_publishes_ordered_tracks_to_bookshelf(tmp_path):
    from src.core.player_transfer import PlayerProfile

    card = tmp_path / "card"
    shelf = card / "$VROtherBooks"
    shelf.mkdir(parents=True)
    source = tmp_path / "source"
    for number in (1, 2):
        disc = source / f"Disc {number}"
        disc.mkdir(parents=True)
        (disc / "01.mp3").write_bytes(bytes([number]))

    plan = prepare_transfer(source, card, "Test book", profile=PlayerProfile.STREAM_3_SD)
    staging_paths = []

    def check_staging(_copied):
        assert list(shelf.iterdir()) == []
        staging_paths.extend(card.glob(".abcs-send-*"))

    result = copy_book(plan, progress=check_staging)
    assert staging_paths
    assert result == shelf / "Test book"
    assert [(p.name, p.read_bytes()) for p in sorted(result.iterdir())] == [
        ("001 - 01.mp3", b""),
        ("002 - 01.mp3", b""),
    ]
    assert list(card.iterdir()) == [shelf]


def test_stream_card_creates_missing_bookshelf_and_copies_single_track_directly(tmp_path):
    from src.core.player_transfer import PlayerProfile

    source = tmp_path / "book.mp3"
    source.write_bytes(b"source")
    card = tmp_path / "card"
    card.mkdir()

    plan = prepare_transfer(source, card, "Test book", profile=PlayerProfile.STREAM_3_SD)
    assert plan.single_file
    assert copy_book(plan) == card / "$VROtherBooks" / "Test book.mp3"
    assert (card / "$VROtherBooks" / "Test book.mp3").read_bytes() == b"source"


@requires_windows
def test_overwrite_restores_previous_book_when_publish_fails(tmp_path, monkeypatch):
    track = tmp_path / "source.mp3"
    track.write_bytes(b"new")
    existing = tmp_path / "Book"
    existing.mkdir()
    old = existing / "old.mp3"
    old.write_bytes(b"old")
    plan = prepare_transfer(track, tmp_path, "Book")
    original_rename = Path.rename

    def fail_publish(path, target):
        if path.name.startswith(".abcs-send-"):
            raise OSError("Simulated publish failure")
        return original_rename(path, target)

    monkeypatch.setattr(Path, "rename", fail_publish)
    with pytest.raises(OSError, match="Simulated publish failure"):
        copy_book(plan, overwrite=True)
    assert old.read_bytes() == b"old"
    assert sorted(tmp_path.iterdir()) == [existing, track]


@requires_windows
def test_overwrite_rejects_a_replaced_book_after_confirmation(tmp_path):
    track = tmp_path / "source.mp3"
    track.write_bytes(b"new")
    existing = tmp_path / "Book"
    existing.mkdir()
    plan = prepare_transfer(track, tmp_path, "Book")
    existing.rename(tmp_path / "previous")
    existing.mkdir()
    replacement = existing / "replacement.mp3"
    replacement.write_bytes(b"other")

    with pytest.raises(FileExistsError, match="existing book folder changed"):
        copy_book(plan, overwrite=True)
    assert replacement.read_bytes() == b"other"


@requires_windows
def test_overwrite_retries_removing_empty_backup_folder(tmp_path, monkeypatch):
    track = tmp_path / "source.mp3"
    track.write_bytes(b"new")
    existing = tmp_path / "Book"
    existing.mkdir()
    (existing / "old.mp3").write_bytes(b"old")
    plan = prepare_transfer(track, tmp_path, "Book")
    original_rmdir = Path.rmdir
    attempts = []

    def busy_once(path):
        if path.name.startswith(".abcs-previous-"):
            assert list(path.iterdir()) == []
            attempts.append(path)
            if len(attempts) == 1:
                raise OSError(0, "Temporary sharing violation", str(path), 32)
        return original_rmdir(path)

    monkeypatch.setattr(Path, "rmdir", busy_once)
    assert copy_book(plan, overwrite=True) == existing
    assert len(attempts) == 2
    assert (existing / "001 - source.mp3").read_bytes() == b"new"
    assert sorted(tmp_path.iterdir()) == [existing, track]


@requires_windows
def test_overwrite_allows_backup_metadata_to_change_on_removable_media(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from src.core import player_transfer

    track = tmp_path / "source.mp3"
    track.write_bytes(b"new")
    existing = tmp_path / "Book"
    existing.mkdir()
    (existing / "old.mp3").write_bytes(b"old")
    plan = prepare_transfer(track, tmp_path, "Book")
    original_stat = player_transfer._book_folder_stat

    def removable_stat(path):
        info = original_stat(path)
        if path.parent.name.startswith(".abcs-previous-"):
            return SimpleNamespace(
                st_dev=info.st_dev, st_ino=info.st_ino + 1,
                st_mtime_ns=info.st_mtime_ns + 2_000_000_000,
            )
        return info

    monkeypatch.setattr(player_transfer, "_book_folder_stat", removable_stat)
    assert copy_book(plan, overwrite=True) == existing
    assert (existing / "001 - source.mp3").read_bytes() == b"new"
    assert sorted(tmp_path.iterdir()) == [existing, track]
