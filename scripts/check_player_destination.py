"""Manually check Windows destinations before the Send dialog is available.

Run from the AbCS checkout with python -m scripts.check_player_destination.
Pass --source with a test MP3 or book folder to also exercise copying.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from src.core.player_transfer import copy_book, prepare_transfer
from src.core.player_volumes import discover_removable_volumes, volume_for_folder


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Optional MP3 or MP3 book folder to copy")
    args = parser.parse_args()
    app = None
    while True:
        try:
            volumes = discover_removable_volumes()
        except OSError as error:
            print(f"Could not list removable drives. {error}")
            volumes = ()
        if not volumes:
            print("No writable removable drives were found.")
        for index, volume in enumerate(volumes, 1):
            print(f"{index}. {volume.display_name} {volume.filesystem}")
        choice = input("Enter a drive number, B to browse, R to refresh, or Q to quit. ").strip().lower()
        if choice == "q":
            return
        if choice == "r":
            continue
        volume = None
        if choice == "b":
            from PySide6.QtWidgets import QApplication, QFileDialog

            app = app or QApplication([])
            selected = QFileDialog.getExistingDirectory(None, "Choose a test destination folder")
            if not selected:
                continue
            folder = Path(selected)
        elif choice.isdecimal() and 1 <= int(choice) <= len(volumes):
            volume = volumes[int(choice) - 1]
            folder = volume.root
        else:
            print("Choose one of the listed options.")
            continue

        try:
            current = volume_for_folder(folder)
            if volume and current.serial != volume.serial:
                raise OSError("The selected drive changed. Select it again.")
            print(f"Selected {current.display_name}. Folder {folder}.")
            if args.source is None:
                continue
            plan = prepare_transfer(args.source, folder, "AbCS transfer test")
            if plan.destination_identity[2] != current.serial:
                raise OSError("The selected volume changed. Select it again.")
            print(f"Copy {len(plan.tracks)} track(s), {plan.total_bytes} bytes, to {plan.book_folder}.")
            if input("Type COPY to confirm. ").strip() == "COPY":
                print(f"Copied to {copy_book(plan)}.")
        except (OSError, ValueError) as error:
            print(f"Transfer check failed. {error}")


if __name__ == "__main__":
    main()
