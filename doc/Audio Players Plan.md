# Audio Players Plan

## AbCS 3.3 release scope

AbCS 3.3 offers transfer routes that AbCS can complete through native OS or device interfaces. The Windows copy workflow has verified sending saved MP3 audiobooks to removable media. AbCS delivers books without a separate transfer utility or a manual export and import. Advertise each route once its device checks pass.

| Phase | AbCS 3.3 scope | Status |
| --- | --- | --- |
| 1. Validate desktop transfer | Send one saved, unprotected MP3 audiobook at a time to a writable USB stick or SD card on Windows or Linux. Use the player and transfer method selected in Preferences. | Windows copy and JAWS workflow verified. The user reported that Send worked on Linux Mint as it did on Windows. |
| 2. Verify and extend removable media | Verify playback on the HumanWare Victor Reader Stream 3 via SD card. Evaluate SensePlayer via microSD, Victor Reader Stratus4 M and Stratus12 M via SD or USB media, APH Joy Player via removable media, and NLS Digital Advanced Player 2 via USB drive. | Windows copy verified for Stream 3 and all four additional profiles. The additional profiles passed the saved-audiobook test on real FAT32 USB media. Physical player playback is pending. |
| 3. Direct USB | Verify the Stream 3 direct USB route and evaluate SensePlayer USB through MTP. Trial Windows Portable Devices (WPD) for the documented MTP connection, then verify transfer and playback on each supported model. | Manufacturer documentation reviewed. Physical trial pending. |
| 4. Android USB transfer | Use the generic Android USB route to send books directly from AbCS. | Galaxy S23 first transfer and disconnect-and-resend passed. Android replacement passed simulated tests. S23 replacement test pending. |

The APH original Book Port, Book Port Plus and Book Port DT remain legacy research. Bulk transfer, cloud delivery, DAISY packaging, protected content, format conversion, and bookmark or listening-position sync remain outside the 3.3 scope.

iPhone and iPad transfer are outside the v3.3 scope. The available workflows required a separate sync, export, or import step.

## Player research

This research summarizes manufacturer-documented workflows. The progress section records which transfers and playback checks have been tested. Store and support listings establish product presence, with stock and regional availability subject to change.

| Player | Documented media, formats and layout | Implication for AbCS |
| --- | --- | --- |
| **HumanWare Victor Reader Stream 3** | HumanWare lists the current handheld and documents Windows Explorer transfer over USB-C and by SD card reader. On SD, put ordinary audio in one folder per book under `$VROtherBooks`. Talking Books uses `$VRDTB` and a folder containing the complete structured book. The guide lists MP3, AAC in specified containers, FLAC, Ogg Vorbis, Opus and PCM WAV, among others. Other Books lists items alphabetically at each level. | Use the card-reader route first. The guide identifies direct USB as MTP for internal storage and the inserted SD card. Verify both storage targets on current Windows before advertising direct USB support. Check M4B separately because the guide’s AAC extension list does not name it. [Product](https://store.humanware.com/hca/victor-reader-stream-handheld-media-player.html) · [Support and manuals](https://www.humanware.com/en-usa/support/victor_reader_stream_3) · [User guide, §§2, 7 and technical specifications](https://www.humanware.com/wp-content/uploads/2024/11/Victor-Reader-Stream-User-Guide.html) |
| **APH original Book Port** | Officially discontinued. The original handheld used CompactFlash and USB with **Book Port Transfer**. The manual documents MP3 and digital talking book playback. | Historical support only. Verify card layout and transfer software on a real unit before making compatibility claims. [Discontinuation and downloads](https://tech.aph.org/bp_info.htm) · [Original manual](https://tech.aph.org/bp_doc.htm) |
| **APH Book Port Plus** | Discontinued portable player/recorder. The manual describes SD, USB media playback, and **Book Transfer** for Windows and Mac. It documents MP3 and DAISY, with direct SD folder copying documented for structured books. | Trial an SD card on existing units before publishing an MP3 layout or claiming modern Windows support for the utility or USB connection. [APH technology archive](https://tech.aph.org/) · [Plus manual](https://tech.aph.org/bt_doc.htm) |
| **APH Book Port DT** | Discontinued desktop player/recorder, distinct from the Plus. The manual describes SD and USB media, internal memory, and an NLS cartridge bay. It documents scanning inserted SD or USB media and transferring via an SD reader. | Owner-only validation candidate if there is demand. Verify MP3 grouping and supported media on the DT itself. [APH technology archive](https://tech.aph.org/) · [DT manual](https://tech.aph.org/bpdt_doc.htm) |
| **APH Joy Player** | APH still publishes a product page and guide. The guide lists MP3 and WAV on SD, USB flash drives and compatible cartridges. NLS prerecorded cartridges use a different format that this player cannot play. Current sales availability and multi-track book behavior are unverified. | The trial copies a book folder to SD or USB. Use hardware to check whether Joy Player reads the folder and in what order. [Product](https://www.aph.org/product/joy-player/) · [Product guide](https://sites.aph.org/files/manuals/Joy-Player/) |
| **Selvas BLV / HIMS SensePlayer** | Manufacturer lists MP3, M4A, WAV, FLAC and DAISY among its formats. The EZ and OCR manuals describe microSD and Windows Explorer over USB using MTP. The player scans media for playable content without a required audiobook folder. | The microSD trial writes one folder per book. Verify playback through File Manager on a physical SensePlayer. Direct USB requires a separate MTP implementation and hardware verification. [Product](https://selvasblv.com/product/senseplayer/) · [Manufacturer manuals](https://selvasblv.com/support/download-center/senseplayer/) |
| **HumanWare Victor Reader Stratus M** | The Stratus4 M listing and the Stratus4 M / 12 M FAQ describe DAISY and MP3 on SD and USB as well as CD. These references apply to the M models. | The Stratus M trial uses one book folder under `$VROtherBooks` on SD or USB. AbCS adds a missing Other Books folder on USB only after the user confirms Transfer. An SD card must be initialized in the player. Confirm Other Books and playback on both routes. [Stratus4 M product](https://store.humanware.com/hca/victor-reader-stratus4-m-daisy-mp3-player.html) · [Stratus M FAQ](https://www.humanware.com/wp-content/uploads/2024/11/Victor-Reader-Stratus-M-FAQ.html) |
| **NLS Digital Advanced Player 2** | The Library of Congress guide documents copying MP3 and WAV to internal memory, cartridge or USB drive. A folder of audio is one book. A loose audio file is also one book. | The trial profile exports one folder per book directly to the selected USB destination. Playback on a DA2 is pending. Use unprotected MP3s for the trial. [NLS DA2 guide, §10.4](https://www.loc.gov/nls/services-and-resources/equipment-for-nls-materials/da2-user-guide/) |

## USB transfer

- **USB.** Use the mounted-folder workflow for writable volumes. Verify direct USB separately for each player. For devices that expose MTP or app-specific file sharing, validate that route independently before adding it to AbCS.
- **Verification.** Record the model, software or firmware version, and supported routes. Exercise each route independently with single-file and multi-track books. Confirm accessible setup and progress, correct track order, offline playback, and recovery after a USB disconnect or media removal.

## Phone transfer eligibility

AbCS delivers the book directly to the playback destination. A separate transfer utility or a manual export and import falls outside this workflow.

**Android phones and tablets.** Android's built-in USB File Transfer mode is a candidate for the Windows Portable Devices (WPD) work. Unlock the device, connect it with a USB data cable, and select **File Transfer** on the device. For the trial, confirm that WPD sees the device and its storage, then have AbCS write an ordered MP3 book directly to a folder the chosen playback app discovers. Verify accessible setup, one library entry per book, track order, offline playback and resume without a manual import. An Android phone or tablet can be the first WPD test device if one becomes available before the dedicated players. [Android USB File Transfer](https://support.google.com/android/answer/9064445)

## Reuse AbCS playback eligibility

- In [the results window](../src/ui/main_window.py), `MainWindow.on_preview_clicked` gets the focused book and its collection root and calls `show_preview`. The action can be enabled for a focused book before its path has been checked. In [Book Details](../src/ui/book_details.py), `on_preview` blocks new records and Listen-blocking edits, and the button supports the path-recovery workflow.
- [Listen startup](../src/ui/preview_window.py) supplies the configured import directory to `resolve_preview_playlist` and can save a discovered or user-selected path back to the book. In [the audio launcher](../src/core/audio_launcher.py), `locate_book_path` tries the stored path with the existing collection-root and import-directory resolution, then can look under the collection using author, series and title. A valid source is a supported file or a folder with supported audio. The playlist uses top-level tracks first, falling back to immediate subfolders when there is no top-level audio.
- Share the Listen source resolution and playlist rules. For Send, require a saved record with a usable stored path and resolve it fresh before showing a transfer confirmation. If Listen could recover a missing or stale path, direct the user to the existing path-repair workflow and allow Send once the path is saved. Use the full ordered playlist regardless of any saved listening position. Leave path repair, metadata updates and playback initialization to the existing workflows.
- Check the destination profile after source eligibility. AbCS recognizes more source extensions than the first release transfers. If a book has any unsupported track, explain which format blocks the copy and keep the whole book together.

## Accessible workflow

1. Add **File > Send Book to Player…** for the focused result and offer the same command in Book Details. Use **Ctrl+T** in both windows and list it in F1. Ctrl+L opens Listen. Honor existing selection and edit guards. Provide actionable status for a missing path, inaccessible media or unsupported format.
2. Select a player in **Preferences > Audio Players** and save Preferences before opening Send. Offer Stream 3, Stratus M, DA2, SensePlayer, Joy Player, and generic USB flash drive and SD card profiles there. When the saved volume and folder match, Send prepares the complete confirmation before showing it. The opening has no intermediate status and starts on Transfer or No. If the saved destination is unavailable, name the player or media and offer only Retry, with Escape to close. When the same device reconnects, Retry opens its transfer confirmation. Choose a different device in Preferences. For Stream, expect an SD card initialized in the player.
3. Use one short confirmation with the title, author, and device on separate lines, followed by the file count and size in MB. Provide one **Transfer** button for new copies and **Yes** and **No** for overwrites. Include a visible **Press Escape to cancel** instruction. Focus **Transfer** for a new copy and **No** for an overwrite. Keep the copy responsive. During the transfer, Escape pauses copying at the next safe checkpoint and opens a Yes/No cancellation prompt with No selected. No or Escape resumes copying. Announce meaningful progress and results without announcing every file.
4. On success, disable Send, focus Close, and announce the reader model or generic drive name. For the Stream 3, tell the user to safely eject the card, insert it in the player and open **Other Books**. On failure, state what happened and what the user can do next. Restore focus to the originating control or book. Document the workflow in Help using AbCS controls and shortcuts.

## Model rules and Audio Players Preferences

Bundle model rules with AbCS, beginning with the Stream 3 bookshelf path, MP3 allowlist and ordering rules. Use the selected profile to generate the destination folder and file layout.

The **Audio Players** tab shows one active setup. Choose **Set up player** or **Change player**, pick a combined player and transfer mode such as **Victor Reader Stratus M — USB flash drive**, and select the destination drive. List Stream 3, Stratus M, DA2, SensePlayer, and Joy Player in that order, with each model's media options together. Follow these with **USB flash drive** and **SD card**. Existing folder setups remain usable. New setups choose a removable drive. Show Windows labels and drive letters when picking a drive. Use reader model names in Preferences and transfer messages. Send uses the active setup after Preferences are saved. **Clear player** removes the active setup. Previously stored inactive entries are retained for compatibility.

Offer only implemented routes in the picker. **USB flash drive** is distinct from **Direct USB**, which connects the player itself. Store the profile, expected media identity when available, and destination path. Use the saved folder when the media identity matches. If the saved media is unavailable, offer Retry and wait for the same device. To switch devices, change the setup in Preferences. A drive letter by itself is insufficient.

## Copy and recovery

- Copy only audio files from the resolved playlist into one new folder per book. Preserve file contents and tags. For Stream, ensure alphabetical filename order matches the AbCS playlist. Use consistent zero-padded order prefixes where needed, including when flattening disc folders with repeated track names. Sanitize Windows and destination names and check path-length and per-file size limits.
- Preflight readability, space and destination writability. Reject targets overlapping the source or staging within the source tree. Recheck the destination identity before writing or publishing, since drives can be removed and letters reused. Treat a successful preflight as provisional.
- For an existing book folder, offer **Yes** to replace the copy and **No** or **Escape** to keep it. Default to **No**. Stage and verify the new book before moving the existing folder to a same-volume backup. Recheck the confirmed folder at its original path immediately before moving it. Track the backup using its metadata at the new path because removable filesystems can change directory metadata during a move. Restore the previous folder if publishing fails, or report its recovery path if the drive disconnects. Remove the backup after successful publishing. Replace the whole book folder without merging tracks.
- Copy in the background into a uniquely named staging directory on the same volume, outside the Stream's recognized bookshelf. Verify all expected files and byte lengths before publishing the completed directory with a same-volume rename. Check cancellation and report write, verification and publish failures. If the source disappears, the card fills up, or the user cancels, remove only staging data owned by that operation. If cleanup fails, report its location when known. A retry starts from a fresh source and destination check. Verify the staging and publish behavior on the supported card filesystems, including recovery after disconnect.

## AbCS 3.3 progress on `send_to_player`

All six Windows implementation checkpoints are complete. The user reports that accessibility and functionality work in hands-on testing of the Send workflow. They previously confirmed a successful transfer to `F:\$VROtherBooks`. This verifies the Windows-side folder placement. Player recognition and playback still need a Stream 3 owner.

Run AbCS from the checkout with `py -m src.main`. The user tested in AbCS through its normal entry points. The earlier release check passed 135 focused tests. The latest Preferences and transfer run passed 60 tests, including method selection and confirming or canceling bookshelf creation.

| Checkpoint | Implementation and verification |
| --- | --- |
| 1. Source resolver and copy | Reuses Listen's saved-path resolution and playlist order. Focused tests exercise path errors, repeated track names across discs, copied bytes, unsupported tracks, and interrupted writes. |
| 2. Generic removable destinations | Windows detected and selected an exFAT SDXC volume. The user exercised removable media and Browse. Tests simulate insufficient space, drive replacement and a disconnect during copying. |
| 3. Send dialog and recovery | A saved destination opens one confirmation. The title, author and player appear on separate lines, followed by file count and size. New copies use **Transfer**. Overwrite uses **Yes** and **No**, with **No** as the default. Escape pauses an active copy while the cancellation prompt is open. The user verified the workflow with JAWS. Following that review, the completion message was updated to name the device and direct Stream 3 users to **Other Books**. |
| 4. AbCS entry points and Help | Automated tests send books from the File menu and Book Details, including **Ctrl+T**. Both F1 lists include the shortcut. [Send Book to Player](../help_docs/30_send_book_to_player.md) is a standalone topic in All Help Topics and opens with **Shift+F1** from Send. Passed 251 focused Help and routing checks. The user confirmed the Listen track-switching fix from `5e8dc24`. |
| 5. Victor Reader Stream 3 SD profile | Folder emulation and the user's transfer verified the `$VROtherBooks` layout. Automated checks cover track order, copied bytes, staging outside the bookshelf and the missing-bookshelf warning. Playback on a physical Stream 3 is pending. |
| 6. Audio Players Preferences | The combined player and transfer mode comes first, followed by the removable device. Preferences saves one active player. Tests cover reopening Preferences, changing or clearing the selection, a matching device at a different drive letter, and unavailable or replaced volumes. |

## Remaining work for AbCS 3.3

1. **Stream 3 SD playback.** Deferred until the user's friends can run the SD card test below. Record firmware, filesystem, recognition, single-file and multi-track playback, track order and resume. Continue with other 3.3 work while this check is pending.
2. **Additional players on removable media.** Windows transfer validation is complete for DA2, Stratus M, SensePlayer and Joy Player. Two saved audiobooks passed on a real FAT32 USB stick, and the user accepted the result. The SensePlayer run validated its folder layout on USB media. For each physical player, record model, firmware and media. Verify recognition, track order and resume where supported. For Joy Player, check whether it finds MP3s in a book folder. Adjust the trial layout if hardware testing calls for it.
3. **Next development item — direct USB.** HumanWare documents MTP for Stream 3 USB, and SELVAS documents MTP for SensePlayer USB Data Mode. The Windows inventory on the development PC showed removable media and neither player. At the hardware trial, connect each player and confirm its WPD name and exposed storage. Start with read-only discovery of internal storage and any inserted card. Then trial copying one small MP3 book through WPD, confirm where it appears on the player, and verify playback. Check keyboard and JAWS selection, replacement, and unplug and retry behavior before advertising either route. [Stream 3 user guide](https://www.humanware.com/wp-content/uploads/2024/11/Victor-Reader-Stream-User-Guide.html) · [SensePlayer EZ user manual, USB transfer](https://selvasblv.com/wp-content/uploads/2025/04/SensePlayer-EZ-User-Manual-V2.2-rev-04_01_2025.pdf#page=25)
4. **Android USB.** The tester reported a successful transfer on his Windows PC and Galaxy S23, followed by a successful resend after a cable disconnect. Android replacement is implemented. The S23 replacement and mid-copy disconnect trial is pending.
5. **Release verification.** The user ran the full pre-merge suite on Windows and reported **1,255 passed in 77.98 seconds**. Help matches F1 for **Ctrl+T** in the main window and Book Details and **Alt+A** in Preferences. The Windows installer file rules include the standalone Send topic. Coverage includes Unicode names, overlong paths, and simultaneous sends. AbCS volume discovery listed two connected exFAT drives at the same time. Rerun the suite before merge if subsequent changes are made.
6. **Linux Mint.** The user reported a successful Linux Mint Send test. The legacy HP build has not been rebuilt or tested as part of this check. Android USB currently uses Windows Portable Devices. Linux Android MTP requires a separate transport and is not offered in the picker.

Windows-side card check: the mounted exFAT SDXC card at `F:\` contained seven multi-track MP3 book folders under `$VROtherBooks`. Each folder had consecutive track prefixes in filename order. A physical Stream 3 was unavailable for playback verification. The owner test still needs to cover a single-file book as well as a multi-track book.

The full suite passed after two test corrections. The Listen test's simulated player now implements `stop()`. The Preferences test checks every actual tab for a focusable description and verifies tabbing to the Audio Players setup button on Windows.

The closing accessibility and Help audit passed 370 focused tests. It checked the shared dialog and control styles, initial focus, Escape behavior, status readback, the centralized Alt actions, **Ctrl+T** in both entry points, **Alt+A** in Preferences, and **Shift+F1** routing. Send's F1 list now reflects the actions available on the current screen. The standalone Help distinguishes Android's first-copy workflow from removable-media replacement. Existing JAWS retests covered Windows send, replacement, and reconnect. Android and dedicated-player accessibility still need their remaining hardware checks.

### Two-drive and reconnect check

With two removable drives connected, save one drive root in **Preferences > Audio Players** using **SD card** or **USB flash drive**. Safely eject the saved drive, then open **Send Book to Player** with **Ctrl+T**. Check that Send names the missing player or media and opens on **Retry**. Reconnect the saved drive and choose **Retry**. Confirm that Retry opens the transfer confirmation for the saved device. Try Retry with just the other drive connected and confirm that AbCS keeps waiting for the saved device.

**Result:** The user verified the USB stick workflow in AbCS by unmounting the saved stick and reconnecting it through a different USB port. Retry recovered the saved destination. The automated dialog checks also cover a different drive remaining connected while the saved USB or SD device is missing.

### Linux Mint USB and SD check

1. In the VM, attach the device to the guest. On either Mint system, open the removable volume in the file manager so it is mounted.
2. Start AbCS with `python3 -m src.main` from the project environment. In **Preferences > Audio Players**, select **USB flash drive** or **SD card**, choose the mounted destination, and save.
3. Send a small MP3 book using **Ctrl+T**. Verify one complete book folder and numbered tracks. Send it again and verify **No** preserves it and **Yes** replaces it.
4. Safely unmount the volume. Open Send with **Ctrl+T** and check that it names the device and offers **Retry**. Reconnect and mount the same volume, then confirm Retry recognizes it. Repeat with a different drive connected to check that AbCS waits for the saved media.

### Existing-book replacement check

**Complete.** The user verified the fix by repeating the replacement on the H: exFAT USB stick. AbCS now retries removing the empty temporary folder when Windows temporarily refuses it. A focused test simulates the first removal failing and verifies cleanup completes on retry.

Send the same small MP3 book twice to a USB stick or SD card. On the second send, verify **No** has focus and keeps the previous copy. Send again and choose **Yes**. Verify the destination contains one complete book folder and no `.abcs-previous-*` or `.abcs-send-*` folders after completion. The automated release check also exercises concurrent replacement workers in one AbCS process. The final destination validation and publication run together, so a second worker with a stale confirmation stops instead of replacing the first worker's copy.

### Direct USB hardware check

**Discovery started.** A read-only call to the native Windows Portable Devices manager succeeded on the development PC. It returned one device while Windows listed only the mounted SDXC card. No MTP audiobook player was connected. For AbCS, retry must refresh the device manager's inventory, then enumerate the connected player's storage objects before choosing a destination. [Windows device enumeration](https://learn.microsoft.com/en-us/windows/win32/api/portabledeviceapi/nf-portabledeviceapi-iportabledevicemanager-getdevices) · [Windows storage object enumeration](https://learn.microsoft.com/en-us/windows/win32/api/portabledeviceapi/nf-portabledeviceapi-iportabledevicecontent-enumobjects)

1. Record the player model, firmware, and Windows version. Connect the powered-on player with a USB data cable. For SensePlayer, enable USB Data Mode.
2. Open **This PC** in File Explorer. Record the exact device name, whether it has a drive letter, and which storage locations open. For the Stream 3, repeat with its SD card inserted and record whether both internal storage and the card appear.
3. Report the storage names and any connection prompts or errors. This first check is read-only. Use the results to select the storage objects for the subsequent AbCS direct-USB trial.

### Samsung Galaxy S23 AbCS trial

The tester already sends books to the S23 regularly. Start this trial when the generic **Android phone or tablet — USB** option is available in AbCS. Use the S23 as a test device for the generic route.

**First hardware test passed.** The tester used `releases/AbCS-3.3-Android-USB-Test-Setup.exe` on his own PC. Selecting the generic Android profile populated the destination list with his Galaxy S23, and he reported that the transfer test worked. The simulated phone test exercised Preferences, reconnect, confirmation, folder creation and ordered MP3 transfer. The focused run passed 239 tests.

**Disconnect-and-resend complete.** The tester confirmed that unplugging the cable and resending a new book worked as expected. This result closes the first-transfer recovery check. Replacement remains a separate test.

1. Connect the unlocked phone and enable **Transferring files / Android Auto**. In AbCS Preferences, select **Android phone or tablet — USB** and the connected phone, then save. [Samsung USB instructions](https://www.samsung.com/us/support/answer/ANS10013049/)
2. Use **Ctrl+T** to send a small multi-track MP3 book that is new to the phone. Confirm the phone is named in the transfer. Use **Internal storage > Audiobooks** as the destination, with one folder per book. If Audiobooks is missing, AbCS creates it after the user approves the transfer.
3. Open the tester's usual audiobook app. Record whether it finds the book automatically, plays the tracks in order, and resumes playback. Note the app and destination it normally uses if it does not discover the book in Audiobooks. Add a saved folder choice only if testing shows a playback app needs it.

### Samsung Galaxy S23 replacement trial

The replacement build passed 256 focused checks, including keeping the old book on **No** or a simulated mid-copy disconnect, restoring it after a failed publication, and retaining the backup if the device disconnects during publication. The physical S23 trial remains pending.

1. In the replacement test build, use Ctrl+T on a book already on the phone. Check that **No** has focus. Choose it and verify that the existing book still plays.
2. Send again and choose **Yes**. Unplug the USB cable while the tracks are copying. Reconnect in File Transfer mode and verify that the existing book still plays.
3. Send again, choose **Yes**, and let the replacement finish. Verify that the destination has one complete book folder and the tracks play in order.

### Stream 3 tester script

1. Record the Stream 3 firmware, Windows version and card filesystem. Initialize the SD card in the Stream, then mount it on the PC using a card reader.
2. Send one single-file MP3 book and one multi-track MP3 book with a known chapter order. On the PC, verify that each is in its own folder under `$VROtherBooks`. Safely eject the card and insert it in the Stream.
3. Open Other Books. Confirm both titles appear once and play. On the multi-track book, step through the tracks in the expected order, including a disc boundary if the sample spans discs. Restart the player and check resume.
4. Report the observed folder placement, recognition and track order, including the first mismatch and any player message. Folder emulation establishes copy and layout behavior. This run establishes playback on the tested hardware and firmware.


### NLS Digital Advanced Player 2 USB trial

1. In AbCS, open **Preferences > Audio Players**, choose **Set up player** or **Change player**, select **NLS Digital Advanced Player 2 — USB flash drive**, and select the test drive by letter. Save Preferences.
2. Use **Ctrl+T** on a saved multi-track MP3 book. Confirm Send names the DA2 USB drive, then select **Transfer**. Verify the destination has one folder for the book, with order-prefixed MP3 tracks. Use a single-file MP3 book to check that it also receives its own folder.
3. For the hardware check, use the USB drive root as the destination. Safely eject the drive and connect it to the DA2. In **Bookshelf**, confirm each title appears once, then verify ordered playback and resume. Record firmware, drive filesystem and any discrepancy. [NLS DA2 guide, §§5.1.3 and 10.4](https://www.loc.gov/nls/services-and-resources/equipment-for-nls-materials/da2-user-guide/)


### Windows removable-media test results

- **FAT32 USB stick.** On the Patriot USB drive, the AbCS Send dialog passed ordered copying, byte comparison, overwrite with **Yes**, preservation with **No**, and temporary-file cleanup for DA2, Stratus M, SensePlayer and Joy Player profiles. The SensePlayer run exercised the copy layout on FAT32 using the USB stick. Its microSD playback check is still pending. The test used disposable data and removed its temporary folder.
- **Saved audiobooks on FAT32.** Repeated Send using the source-copy AbCS database. *Aliens* (4 tracks) and *The Voices Of The Rivers* (50 tracks) passed on all four trial profiles. Copied bytes and track order matched the sources. **No** preserved the previous copy and **Yes** replaced it. The user can inspect the retained copies in `G:\AbCS FAT32 audiobook test a7mz2zcd`.
- **USB speed and filesystem.** USB 2.0 is an optional slower-transfer check. The Windows exFAT SD-card copy already passed. Record each physical player's filesystem during playback testing.

### Stratus M, SensePlayer and Joy Player media trials

Use **Preferences > Audio Players** to select the combined player and transfer mode for each trial, select the test media by drive letter, then save. Open a saved MP3 book with **Ctrl+T**. Check that **Transfer** has focus. Send the same book again and check that **No** has focus in the replacement prompt.

| Trial profile | What to check on Windows | What to check on the player |
| --- | --- | --- |
| Victor Reader Stratus4 M or 12 M | Use an initialized SD card or a USB drive. Verify that the book is copied under `$VROtherBooks`. On USB without a bookshelf, verify that AbCS offers to create it in the transfer confirmation and creates it only after Transfer. | Open **Other Books** and verify track order and resume. Test SD and USB independently. |
| SensePlayer | Select a microSD card. Verify one folder with ordered MP3 tracks at the selected location. | Browse to the folder in **File Manager** and verify sequential playback. |
| APH Joy Player | Select an SD card or USB drive. Verify one folder with ordered MP3 tracks at the selected location. | Verify that the player finds and plays the MP3s inside the folder. Record the observed track order. |
