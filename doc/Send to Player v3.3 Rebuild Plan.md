# Send to Player v3.3 Rebuild Plan

This is the active plan for rebuilding Send to Player. It supersedes the removable-media requirements and implementation notes in [Audio Players Plan](<./Audio Players Plan.md>).

## Goal and scope

Send a complete audiobook to a user-selected writable USB or SD volume. On Windows, both use the same mounted-volume copy process; AbCS does not need separate player models or special bookshelf paths when Windows exposes the destination as a drive.

- Support mounted USB devices and SD cards as destination volumes. The user may select the volume root or a folder on that volume.
- Use one destination-volume list and one copy path for both USB and SD; do not make users choose a player model or a USB-versus-SD transfer profile. If Windows exposes a player's in-device SD card while the player is connected, use it without requiring card removal.
- Make a separate folder for each book. If the user does not choose a subfolder, place the book folder at the USB/SD volume root.
- The first hardware check is the HumanWare Victor Reader Stream 3 on a friend's Windows 11 PC. If its `Stream (Z:)` entry is a mounted volume belonging to the player, use the common volume workflow. Do not assume that from the drive letter alone.
- Support MP3, M4A, and M4B tracks, preserving the playlist order and each file's extension. Reject other formats before copying the book.
- Keep the working Android USB transfer from regressing while the new destination flow is built. Windows displayed “Galaxy S23” for the user's reported Galaxy S22; treat that as a Windows-provided name, not verified model identity.
- **Out of scope:** Wi-Fi, model-specific bookshelf conventions such as `$VROtherBooks`, and non-volume WPD/MTP targets in the first mounted-volume implementation. If a target is not exposed as a Windows volume, record it as a separate future transport rather than silently treating it as a folder.
- Do not offer arbitrary computer folders or infer the destination from a drive letter alone.

## Current state to account for

The existing Send code contains mounted-volume copying, player-specific profiles, a Windows Portable Devices (WPD/MTP) Android route, and an Audio Players Preferences setup. The mounted-volume copy machinery is relevant, but the per-player bookshelf rules and separate USB/SD profiles are not needed for Windows-mounted volumes.

Before removing code, identify each caller and test. Preserve shared source eligibility, Listen playlist ordering, accessible confirmation/progress/cancel behavior, and the working Android USB route. Reuse mounted-volume identity, safe copy/replacement, and recovery helpers where they fit. Do not use a broad revert that could discard shared fixes.

## Phase 1 — Implement the Send dialog and process

For USB/SD volume transfers, remove the requirement to choose a player in Preferences before sending. In **Send Book to Player**, let the user choose a detected writable volume and optionally choose a folder on it. Selecting only a volume means its root. When a folder is selected, create the book folder under that folder.

The dialog must:

- List mounted writable USB and SD volumes together; treat their copy behavior identically. Do not require the user to classify the volume as USB versus SD. Show enough Windows volume label, letter, capacity/free-space, and media identity information to distinguish connected destinations.
- Allow the user to select a folder on the selected volume. Do not allow arbitrary non-USB/SD paths. If no folder is selected, use the volume root.
- Create one sanitized folder per book and put the ordered tracks inside it. Do not create `$VROtherBooks` or another player-specific shelf.
- Persist the last selected volume identity and relative folder in application settings. Preselect it only when that same volume is present; never silently switch to another drive. Let the user change the destination for each send.
- Support MP3, M4A, and M4B. Preserve extensions and playlist order; fail the whole book if any track is unsupported or unreadable.
- Keep the accessible confirmation, overwrite No/Yes, progress, Escape/cancel, retry, and recovery behavior. Stage and verify the copy before publishing; never merge tracks from an existing book.

Preserve the current Android USB route and its tests during this phase. Do not block the common mounted-volume work on a WPD-only device. As a transition, Android may continue using its existing saved selection until Phase 2 moves its device selection into Send without changing its transfer behavior.

### Stream 3 hardware reconnaissance

Before claiming Stream 3 compatibility, inspect it with the friend's Windows 11 PC. Record exact model, firmware, Windows version, connection prompts, where `Stream (Z:)` appears, its X overlay, whether `Z:\` opens, visible top-level folders, and Properties filesystem/capacity/free space if available. Determine whether it is a mounted volume belonging to the player and whether internal storage or the in-player SD card is exposed. Keep the inspection read-only; the X overlay alone does not establish that the device is disconnected or read-only.

If Windows exposes it as a volume, validate discovery, identity across reconnects, and writable behavior, then use the common volume path. If it is only WPD/MTP or the type is unclear, stop before writing; record a separate transport requirement. Do not guess a write path from the name or drive letter.

## Phase 2 — Update Preferences after Send works

After the Send dialog and process work, remove the **Audio Players** player/profile setup from Preferences. Move Android's WPD device selection into Send while retaining its existing transfer adapter. Keep destination memory as a normal saved application setting owned by Send: last volume identity plus relative folder for mounted volumes, or the Android device identity for WPD. The user still chooses or confirms the destination in Send; the remembered location is only a convenient preselection, never an implicit fallback.

Migrate old settings without reinterpreting a saved player profile as a USB/SD volume. Do not delete user files. Update Help, shortcut lists, status messages, and tests. Remove obsolete player-profile code only after checking all callers; retain shared volume identity and copy/recovery helpers still used elsewhere. Keep Android USB available through Send and verify that moving its selection out of Preferences does not change its transfer behavior.

## Verification and release gate

Use focused tests with temporary mounted-volume fixtures and a fake Android/WPD device for:

- USB and SD volume discovery, selecting volume root or a nested folder, and stale/replaced volume identity;
- single-track and multi-track MP3/M4A/M4B ordering, preserved extensions, byte verification, and unsupported-format rejection;
- confirmation, overwrite No/Yes, cancellation, disconnect during copy, cleanup, retry, and recovery;
- remembered destination behavior, no silent fallback, legacy preference migration, and no Audio Players profile requirement;
- accessible setup, progress, status, focus, and Escape behavior.

Then verify with USB and SD destinations, followed by the friend's Stream 3 where available:

1. Send a disposable single-track book to the volume root and confirm one book folder is created.
2. Select a nested destination folder and send a multi-track book; confirm its own folder, track order, and playback.
3. Test MP3, M4A, and M4B files supported by the test player. Record any model-specific playback limitation without adding a player-specific folder rule to the generic copy path.
4. Test overwrite No/Yes and disconnect/reconnect recovery. Record volume label/letter, filesystem, Windows version, and playback results. For the Stream 3, also record firmware and whether Windows exposed it as a player-backed volume.

Do not advertise Stream 3 compatibility until physical playback and recovery pass. Existing removable-media tests establish the generic copy mechanics only where their destination behavior matches this plan; they do not establish player recognition or playback.

## References

- [Victor Reader Stream 3 user guide](https://www.humanware.com/wp-content/uploads/2024/11/Victor-Reader-Stream-User-Guide.html)
- [Windows Portable Devices device enumeration](https://learn.microsoft.com/en-us/windows/win32/api/portabledeviceapi/nf-portabledeviceapi-iportabledevicemanager-getdevices)
- [Windows Portable Devices storage-object enumeration](https://learn.microsoft.com/en-us/windows/win32/api/portabledeviceapi/nf-portabledeviceapi-iportabledevicecontent-enumobjects)
