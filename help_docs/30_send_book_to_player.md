# Send Book to Player

## What this is

Send Book to Player copies a saved audiobook to a writable USB drive or SD card. A one-file book is copied directly into the selected location using the book title and its original extension. A book with multiple files gets its own folder, with tracks in Listen order. On Windows, an Android phone or tablet can also be selected.

## When to use it

Use this window to send a saved audiobook to a connected USB drive, SD card, or Windows Android phone or tablet.

## Before you start

- Connect a writable USB drive or SD card to the PC.
- On Linux, mount the drive or card in the file manager first.
- The audiobook must have a saved path. If its path is missing, use [Listen to a book](26_listen_to_a_book.md) to repair it.

## Window layout

- The book title appears at the top.
- **Send to:** lists connected writable USB drives and SD cards. Each item shows its label, drive location, filesystem, free space, and total capacity. On Windows, connected Android devices are listed too; their names are reported by Windows and do not verify a phone model.
- **Browse** chooses a folder on a selected USB drive or SD card. If you do not browse to a folder, files go at the volume root.
- **Refresh** checks for connected USB drives, SD cards, and Android devices.
- The status line reports connection problems and transfer results. A progress bar shows copy progress.
- The buttons are **Browse**, **Refresh**, and **Send**. **Browse** is unavailable when an Android device is selected. The close button is omitted; press **Escape** to close the window when no transfer is running.
- Tab order is destination, Browse, Refresh, Send. Disabled controls are skipped.

## Send a book

1. Select a saved audiobook in the main window or open it in Book Details. Press **Ctrl+T** or choose **Send Book to Player**.
2. Choose a USB drive or SD card from **Send to:**. Optionally use **Browse** to select a folder on it. Or, on Windows, select a connected Android phone or tablet.
3. Choose **Send**. AbCS checks the book and destination, then starts copying. A one-file book goes directly in the selected USB/SD location using its title and original extension; multiple files go in a book folder.
4. When the transfer finishes, the Send window closes and a popup confirms the book title and destination. Press **Enter** or **Escape** to dismiss it. Safely eject the drive or card before disconnecting it.

MP3, M4A, and M4B tracks are supported. AbCS preserves the track extensions and Listen order. If a book includes an unsupported track, AbCS names the file that prevents the transfer.

AbCS remembers the last destination: the USB/SD volume and selected folder, or the Android device identity. It preselects the same destination only when it is available; it never silently switches to another drive or device. If it is unavailable, reconnect it and choose **Refresh**, or choose a different destination.

## Replace or cancel a transfer

- If the book already exists in the destination folder, AbCS asks before replacing it. **No** has initial focus. Choose **No** or press **Escape** to keep the existing copy. AbCS stages and checks the replacement before publishing it.
- While checking or copying, press **Escape** to pause and open the cancellation prompt. Choose **Yes** to cancel and close Send. Choose **No** or press **Escape** in that prompt to resume.

## Android phone or tablet

Android USB transfer is available on Windows and is separate from removable USB and SD volumes. Connect the device, unlock it, enable **File Transfer** mode, and select it in **Send to:**. AbCS sends the book to **Internal storage / Audiobooks**. If Windows shows a device name, AbCS presents it as reported by Windows, not as a verified model.

## What happens next

When the transfer finishes, the Send window closes automatically and a popup confirms the book title and destination. Press **Enter** or **Escape** to dismiss it. Safely eject a USB drive or SD card before removing it. For Android, use Windows' safe-removal command before unplugging the device.

## Mouse, shortcuts, and accessibility

Use the mouse to choose a destination, browse to a folder on USB/SD, refresh the device list, or start the send. Keyboard users can move through the destination and buttons with Tab and Shift+Tab.

| Shortcut | Action |
|----------|--------|
| Ctrl+T | Open Send from the main window or Book Details |
| Alt+D | Focus Destination |
| Alt+B | Browse for a folder on USB/SD |
| Alt+R | Refresh the destination list |
| Alt+S | Send the book |
| Alt+/ | Re-read status |
| Escape | Close, keep the existing copy, or ask to cancel an active transfer |
| F1 | Keyboard shortcuts for this window |
| Shift+F1 | Help for this window |

## Related help

Click a guide name, or press Enter on its line, to open it. You can also open these from All Help Topics.

- [Preferences](10_preferences.md)
- [Listen to a book](26_listen_to_a_book.md)
