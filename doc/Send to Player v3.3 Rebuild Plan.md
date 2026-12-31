# Send to Player v3.3 Rebuild Plan

This is the active plan for rebuilding Send to Player. It supersedes the removable-media requirements and implementation notes in [Audio Players Plan](<./Audio Players Plan.md>).

## Goal and scope

Send a complete audiobook to a user-selected destination. Keep ordinary USB sticks and SD cards as first-class destinations, and retain the working Windows Android USB transfer as a separate WPD route. Add dedicated-player behavior only where the device requires a verified layout or a non-volume transport.

- Support writable USB sticks and SD cards as normal volume destinations on Windows and Linux. Use the same volume-copy workflow for both, independent of any particular player. The user may select the volume root or a folder on it. Copy a single-file book directly into the selected location using the sanitized book title and the source extension; for a book with multiple files, create a book folder there and put the files inside it.
- For any supported player that exposes both internal memory and an SD card, offer them as separate destination choices. Verify each storage path and transport independently; do not assume the generic removable-volume layout applies to a player's internal memory.
- Retain Android phone/tablet transfer on Windows through its existing WPD adapter. It writes to `Internal storage/Audiobooks`; do not route it through mounted-volume discovery or make it depend on USB/SD support.
- Investigate direct USB support for the HumanWare Victor Reader Stream 3. The 16 GB internal memory and in-player SD card both store books under `$VROtherBooks`. The internal memory should already contain that folder; create it on the SD card if it is missing. Verify how Windows exposes each destination and that it is writable.
- Support MP3, M4A, and M4B tracks, preserving the playlist order and each file's extension. Reject other formats before copying the book.
- A Galaxy S22 transfer was confirmed by the user's brother using the prior Android setup. Windows/WPD reported the name “Galaxy S23”; this is a display-name mismatch, not evidence that AbCS identified or selected the wrong phone. Do not claim to verify a phone model from the WPD name.
- **Out of scope for this release:** Wi-Fi, discontinued APH Book Port models, and direct WPD/MTP integrations for players other than Android and the Stream 3 unless hardware access and demand justify them. Do not treat an Explorer entry as a filesystem volume without verifying its interface.
- Do not offer arbitrary computer folders or infer the destination from a drive letter alone.

## Device and media coverage

The generic USB-stick and SD-card routes are supported destinations in their own right; the user must not need to select a player model to use them. The following player checks are optional compatibility validation on top of those routes, not promises of device support:

| Device or destination | Plan and evidence |
| --- | --- |
| USB flash drive | Keep as a supported generic volume destination. Existing Windows FAT32 copy tests passed; preserve the reported Linux Mint workflow. |
| SD card | Keep as a supported generic volume destination, including exFAT where supported by the host. Existing Windows exFAT copying passed. Player playback remains a separate check. |
| Android phone or tablet | Keep the existing Windows WPD transfer to internal `Audiobooks`; require the device to be unlocked and in USB File Transfer mode. A real Galaxy S22 transfer was confirmed by the user's brother. The WPD-reported “Galaxy S23” name is not a verified model; use a clear generic Android label and, if shown, present the Windows-provided name only as such. |
| HumanWare Victor Reader Stream 3 internal memory | First dedicated-player target. Confirmed book location is `$VROtherBooks`; the folder should already exist in internal memory. Verify the Windows interface and writable path, then send a disposable single-file book directly into that folder or a multi-file book into its own folder inside it, and verify playback. |
| HumanWare Victor Reader Stream 3 SD card | Separate destination using the same confirmed `$VROtherBooks` book location. Verify that Windows exposes the card and it is writable; create `$VROtherBooks` on the card if it is missing. Verify playback before claiming compatibility. |
| Victor Reader Stratus4 M / Stratus12 M | Keep as a removable-media playback candidate. The historical plan reports copy-layout tests; physical playback is pending. Validate the `$VROtherBooks` layout on SD and USB independently before claiming compatibility. |
| SensePlayer | Keep as a microSD/removable-media playback candidate. Verify one book folder and sequential playback through File Manager; direct player USB/MTP is not part of the generic volume route. |
| APH Joy Player | Keep as a lower-priority SD/USB playback candidate; verify folder recognition and track order on hardware before claiming compatibility. |
| NLS Digital Advanced Player 2 | Keep as a USB-drive playback candidate; verify bookshelf recognition and ordered playback on hardware before claiming compatibility. |
| APH original Book Port, Book Port Plus, and Book Port DT | Historical/discontinued candidates only. Do not include in the current release target without a specific user with hardware and a validated transfer workflow. |

## Current state to account for

The existing Send code contains mounted-volume copying, player-specific profiles, and a Windows Portable Devices (WPD/MTP) Android route. Preferences has been restored from `main`; do not require or add an Audio Players setup there. Android is implemented as a Windows WPD transfer to internal `Audiobooks`; it is not Samsung-model-specific. Existing Android transfer tests use a simulated WPD device, while the user's brother has now confirmed a real Galaxy S22 transfer. Preserve the route and add/retain a focused physical-device check during rollout.

The common mounted-volume path is appropriate for USB sticks and SD cards. Do not apply its root-folder layout to Stream 3 internal memory: the user reports that the Stream 3 bookshelf is `$VROtherBooks`. Before removing code, identify each caller and test. Preserve shared source eligibility, Listen playlist ordering, accessible confirmation/progress/cancel behavior, and Android USB behavior. Reuse mounted-volume identity, safe copy/replacement, and recovery helpers where they fit. Do not use a broad revert that could discard shared fixes.

## Current implementation status

The Send dialog now offers generic writable USB/SD volumes and Windows Android devices together. It remembers the last volume identity and relative folder or Android device identity, and does not silently select a different destination when the remembered one is missing. For mounted-volume sends, a one-file book is written directly using its sanitized title and source extension; multiple files go in a sanitized book folder. Android retains its `Internal storage/Audiobooks` transfer behavior. Preferences is restored from `main`; an old saved Android identity is only used to preselect that device until the user chooses a new Send destination. Players with internal memory and SD remain a hardware/interface discovery item and must present each verified target separately.

Victor Reader Stream 3 support is not ready for player testing. The specific internal-memory and SD-card transport/discovery and `$VROtherBooks` routing remain behind the hardware reconnaissance and verification below. Generic SD sending does not claim Victor-specific layout or playback support.

## Phase 1 — Implement the Send dialog and process

For generic USB/SD volume transfers, remove the requirement to choose a player in Preferences before sending. In **Send Book to Player**, let the user choose a detected writable volume and optionally choose a folder on it. Selecting only a volume means its root. When a folder is selected, create the book folder under that folder.

The dialog must:

- List mounted writable USB and SD volumes together; treat their copy behavior identically. Do not require the user to classify the volume as USB versus SD. Show enough Windows volume label, letter, capacity/free-space, and media identity information to distinguish connected destinations.
- Allow the user to select a folder on the selected volume. Do not allow arbitrary non-USB/SD paths. If no folder is selected, use the volume root.
- Copy a single-file book directly into the selected location using the sanitized book title and source extension. For a multi-file book, create one sanitized folder per book there and put the ordered tracks inside it. Do not create `$VROtherBooks` or another player-specific shelf for generic USB/SD destinations.
- Persist the last selected volume identity and relative folder in application settings. Preselect it only when that same volume is present; never silently switch to another drive. Let the user change the destination for each send.
- Support MP3, M4A, and M4B. Preserve extensions and playlist order; fail the whole book if any track is unsupported or unreadable.
- Keep the accessible confirmation, overwrite No/Yes, progress, Escape/cancel, retry, and recovery behavior. Stage and verify the copy before publishing; never merge tracks from an existing book.

Preserve the current Android USB route and its tests during this phase. Do not block the common mounted-volume work on a WPD-only device. Android remains an available Send destination throughout the rebuild; moving its device selection into Send must not change its WPD transfer behavior or make it dependent on mounted-volume discovery.

### Stream 3 hardware reconnaissance

The user confirmed that audiobook files belong under `$VROtherBooks` in both the Stream 3's 16 GB internal memory and its SD card. The internal-memory folder should always exist; if the SD card is selected and lacks the folder, create it. Before AbCS writes, inspect the device with the friend's Windows 11 PC. Record exact model, firmware, Windows version, connection prompts, where `Stream (Z:)` appears, its X overlay, whether `Z:\` opens, visible top-level folders, and Properties filesystem/capacity/free space if available. Determine how internal memory and the SD card are exposed to Windows (mounted volumes, WPD/MTP storage objects, or another device view). Keep the initial inspection read-only; the X overlay alone does not establish that the device is disconnected or read-only.

Implement internal memory first, using the existing `$VROtherBooks` shelf. Copy a single-file book directly into the shelf; put a multi-file book in its own folder there. If the expected internal-memory folder is missing, stop and report the unexpected layout rather than silently creating it. If the destination is a normal writable mounted volume, expose it as an explicit Stream 3 destination and verify discovery and identity across reconnects; do not broaden discovery to all fixed computer drives. If it is WPD/MTP, use a Stream 3-specific adapter that enumerates storage objects and lets the user choose the destination. Do not reuse Android's hard-coded `Audiobooks` path. For SD-card sending, use `$VROtherBooks` as the shelf and create it when missing; verify card presence, write access, and playback before claiming support. If the interface is unclear, stop before writing.

## Phase 2 — Preferences and destination persistence

Keep player setup out of Preferences. Keep Android's WPD device selection in Send while retaining its existing transfer adapter. Keep destination memory as a normal saved application setting owned by Send: last volume identity plus relative folder for USB/SD volumes, or the Android device identity for WPD. The user still chooses or confirms the destination in Send; the remembered location is only a convenient preselection, never an implicit fallback.

Migrate old settings without reinterpreting a saved player profile as a USB/SD volume. Do not delete user files. Update Help, shortcut lists, status messages, and tests. Remove obsolete player-profile code only after checking all callers; retain shared volume identity and copy/recovery helpers still used elsewhere. Keep Android USB available through Send and verify that its transfer behavior is unchanged and that a Windows-provided device name is not displayed as a verified model.

## Verification and release gate

Use focused tests with temporary mounted-volume fixtures and a fake Android/WPD device for:

- USB and SD volume discovery, selecting volume root or a nested folder, and stale/replaced volume identity;
- single-track MP3/M4A/M4B files copied directly using the sanitized book title and preserved extension, and multi-track books placed in their own folder, with ordering, byte verification, and unsupported-format rejection;
- confirmation, overwrite No/Yes, cancellation, disconnect during copy, cleanup, retry, and recovery;
- remembered destination behavior, no silent fallback, legacy preference migration, and no Audio Players profile requirement;
- accessible setup, progress, status, focus, and Escape behavior.

Then verify generic USB-stick and SD-card destinations independently, followed by Android and the friend's Stream 3 where available:

1. Send a disposable single-track book to the volume root and confirm its file is placed directly at the root, without a book folder.
2. Select a nested destination folder and send a multi-track book; confirm its own folder, track order, and playback.
3. Test MP3, M4A, and M4B files supported by the test player. Record any model-specific playback limitation without adding a player-specific folder rule to the generic copy path.
4. Test overwrite No/Yes and disconnect/reconnect recovery. Record volume label/letter, filesystem, Windows version, and playback results. For Android, verify the real Galaxy S22 route and present its WPD name as OS-reported. For the Stream 3, test internal memory first and record firmware, interface type, `$VROtherBooks` placement, and playback; test SD separately only after it has been inspected.

Do not advertise Stream 3 compatibility until physical playback and recovery pass. Existing removable-media tests establish generic USB/SD copy mechanics only; they do not establish player recognition or playback. The brother's Galaxy S22 report confirms a real Android transfer, but retain a focused regression check while moving Android selection into Send.

## References

- [Victor Reader Stream 3 user guide](https://www.humanware.com/wp-content/uploads/2024/11/Victor-Reader-Stream-User-Guide.html)
- [Windows Portable Devices device enumeration](https://learn.microsoft.com/en-us/windows/win32/api/portabledeviceapi/nf-portabledeviceapi-iportabledevicemanager-getdevices)
- [Windows Portable Devices storage-object enumeration](https://learn.microsoft.com/en-us/windows/win32/api/portabledeviceapi/nf-portabledeviceapi-iportabledevicecontent-enumobjects)
