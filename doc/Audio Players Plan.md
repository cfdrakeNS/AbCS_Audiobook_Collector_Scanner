# Audio Players Plan

## AbCS 3.3 release scope

The Windows copy workflow was the first validation phase of 3.3. It established that AbCS can send a saved MP3 audiobook to removable media with an accessible workflow. The additional player, direct USB, and phone and local Wi-Fi trials are part of 3.3. Advertise each model and transfer route once it passes its device checks.

| Phase | AbCS 3.3 scope | Status |
| --- | --- | --- |
| 1. Validate Windows transfer | Send one saved, unprotected MP3 audiobook at a time to a writable USB stick, SD card or folder. Use the player and transfer method selected in Preferences. Offer Browse for the generic Choose folder profile. | Windows copy and JAWS workflow verified. |
| 2. Verify and extend removable media | Verify playback on the HumanWare Victor Reader Stream 3 via SD card. Evaluate SensePlayer via microSD, Victor Reader Stratus4 M and Stratus12 M via SD or USB media, APH Joy Player via removable media, and NLS Digital Advanced Player 2 via USB drive. | Windows copy verified for Stream 3 and all four additional profiles. The additional profiles passed the saved-audiobook test on real FAT32 USB media. Physical player playback is pending. |
| 3. Direct USB | Verify the Stream 3 direct USB route and evaluate SensePlayer USB through MTP. Test ordinary filesystem access or the required device protocol, then verify transfer and playback on each supported model. | Pending. |
| 4. Phone and local Wi-Fi transfer | Trial iPhone with BookPlayer over local Wi-Fi, then Android using the same book export. Evaluate app-specific phone USB import where available. Offer both routes for models that pass both checks. | Pending. |

The APH original Book Port, Book Port Plus and Book Port DT remain legacy research. Bulk transfer, cloud delivery, DAISY packaging, protected content, format conversion, bookmark or listening-position sync, and iPad remain outside the 3.3 scope.

## Player research

This research summarizes manufacturer-documented workflows. The progress section records which transfers and playback checks have been tested. Store and support listings establish product presence, with stock and regional availability subject to change.

| Player | Documented media, formats and layout | Implication for AbCS |
| --- | --- | --- |
| **HumanWare Victor Reader Stream 3** | HumanWare lists the current handheld and documents Windows Explorer transfer over USB-C and by SD card reader. On SD, put ordinary audio in one folder per book under `$VROtherBooks`. Talking Books uses `$VRDTB` and a folder containing the complete structured book. The guide lists MP3, AAC in specified containers, FLAC, Ogg Vorbis, Opus and PCM WAV, among others. Other Books lists items alphabetically at each level. | Use the card-reader route first. Explorer visibility alone leaves the USB transport and ordinary path access unverified. Test both direct USB and card reader on current Windows before promising direct support. Check M4B separately because the guide’s AAC extension list does not name it. [Product](https://store.humanware.com/hca/victor-reader-stream-handheld-media-player.html) · [Support and manuals](https://www.humanware.com/en-usa/support/victor_reader_stream_3) · [User guide, §§2, 7 and technical specifications](https://www.humanware.com/wp-content/uploads/2024/11/Victor-Reader-Stream-User-Guide.html) |
| **APH original Book Port** | Officially discontinued. The original handheld used CompactFlash and USB with **Book Port Transfer**. The manual documents MP3 and digital talking book playback. | Historical support only. Verify card layout and transfer software on a real unit before making compatibility claims. [Discontinuation and downloads](https://tech.aph.org/bp_info.htm) · [Original manual](https://tech.aph.org/bp_doc.htm) |
| **APH Book Port Plus** | Discontinued portable player/recorder. The manual describes SD, USB media playback, and **Book Transfer** for Windows and Mac. It documents MP3 and DAISY, with direct SD folder copying documented for structured books. | Trial an SD card on existing units before publishing an MP3 layout or claiming modern Windows support for the utility or USB connection. [APH technology archive](https://tech.aph.org/) · [Plus manual](https://tech.aph.org/bt_doc.htm) |
| **APH Book Port DT** | Discontinued desktop player/recorder, distinct from the Plus. The manual describes SD and USB media, internal memory, and an NLS cartridge bay. It documents scanning inserted SD or USB media and transferring via an SD reader. | Owner-only validation candidate if there is demand. Verify MP3 grouping and supported media on the DT itself. [APH technology archive](https://tech.aph.org/) · [DT manual](https://tech.aph.org/bpdt_doc.htm) |
| **APH Joy Player** | APH still publishes a product page and guide. The guide lists MP3 and WAV on SD, USB flash drives and compatible cartridges. NLS prerecorded cartridges use a different format that this player cannot play. Current sales availability and multi-track book behavior are unverified. | The trial copies a book folder to SD or USB. Use hardware to check whether Joy Player reads the folder and in what order. [Product](https://www.aph.org/product/joy-player/) · [Product guide](https://sites.aph.org/files/manuals/Joy-Player/) |
| **Selvas BLV / HIMS SensePlayer** | Manufacturer lists MP3, M4A, WAV, FLAC and DAISY among its formats. The EZ and OCR manuals describe microSD and Windows Explorer over USB using MTP. The player scans media for playable content without a required audiobook folder. | The microSD trial writes one folder per book. Verify playback through File Manager on a physical SensePlayer. Direct USB requires a separate MTP implementation and hardware verification. [Product](https://selvasblv.com/product/senseplayer/) · [Manufacturer manuals](https://selvasblv.com/support/download-center/senseplayer/) |
| **HumanWare Victor Reader Stratus M** | The Stratus4 M listing and the Stratus4 M / 12 M FAQ describe DAISY and MP3 on SD and USB as well as CD. These references apply to the M models. | The Stratus M trial uses one book folder under `$VROtherBooks` on SD or USB. AbCS adds a missing Other Books folder on USB only after the user confirms Transfer. An SD card must be initialized in the player. Confirm Other Books and playback on both routes. [Stratus4 M product](https://store.humanware.com/hca/victor-reader-stratus4-m-daisy-mp3-player.html) · [Stratus M FAQ](https://www.humanware.com/wp-content/uploads/2024/11/Victor-Reader-Stratus-M-FAQ.html) |
| **NLS Digital Advanced Player 2** | The Library of Congress guide documents copying MP3 and WAV to internal memory, cartridge or USB drive. A folder of audio is one book. A loose audio file is also one book. | The trial profile exports one folder per book directly to the selected USB destination. Playback on a DA2 is pending. Use unprotected MP3s for the trial. [NLS DA2 guide, §10.4](https://www.loc.gov/nls/services-and-resources/equipment-for-nls-materials/da2-user-guide/) |

## USB and local Wi-Fi transfer

- **USB.** Use the mounted-folder workflow for writable volumes. Verify direct USB separately for each player. For devices that expose MTP or app-specific file sharing, validate that route independently before adding it to AbCS.
- **Wi-Fi.** Qualify a device by transferring a user-owned MP3 book from the PC over the local network and importing it for offline playback. The Victor Reader Stream 3 and SensePlayer document Wi-Fi for online services. Local PC-to-player Wi-Fi transfer remains unverified for both. Retain SD or microSD as cable-free options. [Stream 3 support](https://www.humanware.com/en-usa/support/victor_reader_stream_3/) · [SensePlayer manual](https://selvasblv.com/wp-content/uploads/2024/09/SensePlayer-EZ-User-Manual-V2.2.pdf)
- **Verification.** Record the model, software or firmware version, and supported routes. Exercise each route independently with single-file and multi-track books. Confirm accessible setup and progress, correct track order, offline playback and recovery after a cable disconnect or a dropped network connection. Where both routes pass, offer both in Send.

## Phone transfer trial

- **iPhone.** Use the saved book and ordered MP3 playlist from the Windows Send workflow. Try one MP3 and a ZIP containing a complete multi-track book with order-preserving filenames. For the first trial, export to an existing Windows network share. On the same local network, open the share in iPhone Files using Connect to Server, then import the MP3 or ZIP into BookPlayer. This uses the existing player app and requires no AbCS iPhone app. [Apple Files guide](https://support.apple.com/en-au/guide/iphone/iphe9aff429a/ios) · [BookPlayer formats and import methods](https://apps.apple.com/us/app/bookplayer/id1138219998)
- **Simpler setup if the trial succeeds.** Evaluate a temporary download link from AbCS. The user would open the link in the phone browser on the same network, download the book, and import it into the player. Scope the link to the selected export and close it when the transfer ends or expires.
- **Android.** Evaluate the same browser download with an Android audiobook app that can import a local book folder. Check whether ZIP extraction is needed before import and verify the workflow on a real phone.
- **Acceptance check.** With a single MP3 and a multi-disc book, verify accessible transfer and import, one library entry per book, correct track order across discs, offline playback, and resume within the phone player. Phone support remains pending device verification.

## Reuse AbCS playback eligibility

- In [the results window](../src/ui/main_window.py), `MainWindow.on_preview_clicked` gets the focused book and its collection root and calls `show_preview`. The action can be enabled for a focused book before its path has been checked. In [Book Details](../src/ui/book_details.py), `on_preview` blocks new records and Listen-blocking edits, and the button supports the path-recovery workflow.
- [Listen startup](../src/ui/preview_window.py) supplies the configured import directory to `resolve_preview_playlist` and can save a discovered or user-selected path back to the book. In [the audio launcher](../src/core/audio_launcher.py), `locate_book_path` tries the stored path with the existing collection-root and import-directory resolution, then can look under the collection using author, series and title. A valid source is a supported file or a folder with supported audio. The playlist uses top-level tracks first, falling back to immediate subfolders when there is no top-level audio.
- Share the Listen source resolution and playlist rules. For Send, require a saved record with a usable stored path and resolve it fresh before showing a transfer confirmation. If Listen could recover a missing or stale path, direct the user to the existing path-repair workflow and allow Send once the path is saved. Use the full ordered playlist regardless of any saved listening position. Leave path repair, metadata updates and playback initialization to the existing workflows.
- Check the destination profile after source eligibility. AbCS recognizes more source extensions than the first release transfers. If a book has any unsupported track, explain which format blocks the copy and keep the whole book together.

## Accessible workflow

1. Add **File > Send Book to Player…** for the focused result and offer the same command in Book Details. Use **Ctrl+T** in both windows and list it in F1. Ctrl+L opens Listen. Honor existing selection and edit guards. Provide actionable status for a missing path, inaccessible media or unsupported format.
2. Select a player in **Preferences > Audio Players** and save Preferences before opening Send. Offer the Stream 3, DA2, Stratus M, SensePlayer, Joy Player, and generic **Choose folder** profiles there. When the saved volume and folder match, Send prepares the complete confirmation before showing it. The opening has no intermediate status and starts on Transfer or No. If the saved destination is unavailable, offer drive selection and Refresh. Browse is available for Choose folder. For Stream, expect an SD card initialized in the player.
3. Use one short confirmation with the title, author, and device on separate lines, followed by the file count and size in MB. Provide one **Transfer** button for new copies and **Yes** and **No** for overwrites. Include a visible **Press Escape to cancel** instruction. Focus **Transfer** for a new copy and **No** for an overwrite. Keep the copy responsive. During the transfer, Escape pauses copying at the next safe checkpoint and opens a Yes/No cancellation prompt with No selected. No or Escape resumes copying. Announce meaningful progress and results without announcing every file.
4. On success, disable Send, focus Close, and announce the reader model or generic drive name. For the Stream 3, tell the user to safely eject the card, insert it in the player and open **Other Books**. On failure, state what happened and what the user can do next. Restore focus to the originating control or book. Document the workflow in Help using AbCS controls and shortcuts.

## Model rules and Audio Players Preferences

Bundle model rules with AbCS, beginning with the Stream 3 bookshelf path, MP3 allowlist and ordering rules. Use the selected profile to generate the destination folder and file layout.

The **Audio Players** tab shows one active setup. Choose **Set up player** or **Change player**, pick a combined player and transfer mode such as **Victor Reader Stratus M — USB flash drive**, and select the destination drive. List named readers first, followed by **USB flash drive**, **SD card**, and **Choose folder**. Show Windows labels and drive letters when picking a drive. Use reader model names in Preferences and transfer messages. Send uses the active setup after Preferences are saved. **Clear player** removes the active setup. Previously stored inactive entries are retained for compatibility.

Offer only implemented routes in the picker. **USB flash drive** is distinct from future **Direct USB** and **Wi-Fi** routes. Store the profile, expected media identity when available, and destination path. Use the saved folder when the media identity matches. If the saved media is unavailable, require a fresh destination selection. A drive letter by itself is insufficient.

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
| 4. AbCS entry points | Automated tests send books from the File menu and Book Details, including **Ctrl+T**. Both F1 lists and Help include the shortcut. The user confirmed the Listen track-switching fix from `5e8dc24`. |
| 5. Victor Reader Stream 3 SD profile | Folder emulation and the user's transfer verified the `$VROtherBooks` layout. Automated checks cover track order, copied bytes, staging outside the bookshelf and the missing-bookshelf warning. Playback on a physical Stream 3 is pending. |
| 6. Audio Players Preferences | Player profile comes first, followed by the removable device or Browse. The name is optional. Saving **Player for Send** selects the active player. Tests cover reopening Preferences, changing or clearing the selection, a matching device at a different drive letter, and unavailable or replaced volumes. |

## Remaining work for AbCS 3.3

1. **Stream 3 SD playback.** Deferred until the user's friends can run the SD card test below. Record firmware, filesystem, recognition, single-file and multi-track playback, track order and resume. Continue with other 3.3 work while this check is pending.
2. **Additional players on removable media.** Windows transfer validation is complete for DA2, Stratus M, SensePlayer and Joy Player. Two saved audiobooks passed on a real FAT32 USB stick, and the user accepted the result. The SensePlayer run validated its folder layout on USB media. For each physical player, record model, firmware and media. Verify recognition, track order and resume where supported. For Joy Player, check whether it finds MP3s in a book folder. Adjust the trial layout if hardware testing calls for it.
3. **Next development item — direct USB.** Connect a Stream 3 by USB and check whether Windows assigns a drive letter or presents it as a portable device. If it provides writable filesystem access, trial the existing mounted-folder transfer path. Evaluate and implement the device-specific route needed for SensePlayer MTP if it passes the trial. Verify accessible selection, transfer interruption and recovery, and playback.
4. **Phone and local Wi-Fi.** Run the BookPlayer and Android trials described above. Verify accessible transfer and import, chapter order, offline playback and resume. Evaluate app-specific USB routes where available and implement the routes that pass.
5. **Release verification.** Spot-check the revised completion message with JAWS. Record outstanding Windows media cases such as multiple drives, read-only or full media, Unicode or long paths, case-insensitive collisions and concurrent sends. Run the full suite before merge in accordance with the AbCS UI standards. The user runs it per `AGENTS.md`.

Windows-side card check: the mounted exFAT SDXC card at `F:\` contained seven multi-track MP3 book folders under `$VROtherBooks`. Each folder had consecutive track prefixes in filename order. A physical Stream 3 was unavailable for playback verification. The owner test still needs to cover a single-file book as well as a multi-track book.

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
