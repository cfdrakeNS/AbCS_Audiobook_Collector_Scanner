# Send Book to Player

## What this is

Send Book to Player copies a saved audiobook to a writable USB drive or SD card. AbCS creates one folder for the book and puts its tracks in Listen order.

## When to use it

Use this window to send a saved audiobook to a connected USB drive or SD card. The same transfer process works for both.

## Before you start

- Connect a writable USB drive or SD card to the PC.
- On Linux, mount the drive or card in the file manager first.
- The audiobook must have a saved path. If its path is missing, use [Listen to a book](26_listen_to_a_book.md) to repair it.

## Window layout

- The book title appears at the top.
- **Send to:** lists connected writable USB drives and SD cards. Each item shows its label, drive location, filesystem, free space, and total capacity.
- **Browse** chooses a folder on the selected volume. If you do not browse to a folder, the book folder goes at the volume root.
- **Refresh** checks for connected USB drives and SD cards.
- The status line reports connection problems and transfer results. A progress bar shows copy progress.
- For USB or SD, the buttons are **Browse**, **Refresh**, and **Send**. The close button is omitted; press **Escape** to close the window when no transfer is running.
- With a saved Android device, AbCS sends directly when it is connected. If it is unavailable, **Retry** is the only button.
- Tab order for USB or SD: destination, Browse, Refresh, Send. When Android is unavailable, Tab reaches **Retry**.

## Send a book

1. Select a saved audiobook in the main window or open it in Book Details. Press **Ctrl+T** or choose **Send Book to Player**.
2. Choose a USB drive or SD card from **Send to:**. Use **Browse** to choose a folder on that volume, or leave the destination at its root.
3. Choose **Send**. AbCS checks the book and destination, then starts copying.
4. When the transfer finishes, the Send window closes and a popup confirms the book title and destination. Press **Enter** or **Escape** to dismiss it. Safely eject the drive or card before disconnecting it.

MP3, M4A, and M4B tracks are supported. AbCS preserves the track extensions and Listen order. If a book includes an unsupported track, AbCS names the file that prevents the transfer.

AbCS remembers the last USB or SD destination and folder. It preselects that location only when the same volume is connected, and **Send** receives initial focus. If it is unavailable, connect it and choose **Refresh**, or select another destination.

## Replace or cancel a transfer

- If the book already exists in the destination folder, AbCS asks before replacing it. **No** has initial focus. Choose **No** or press **Escape** to keep the existing copy. AbCS stages and checks the replacement before publishing it.
- While checking or copying, press **Escape** to pause and open the cancellation prompt. Choose **Yes** to cancel and close Send. Choose **No** or press **Escape** in that prompt to resume.

## Android phone or tablet

Android USB transfer is available on Windows and is separate from removable USB and SD volumes. It uses a previously saved Android setup. The Audio Players setup tab is temporarily hidden, so a new Android setup cannot currently be selected or changed. Connect the unlocked configured device in **File Transfer** mode. AbCS sends the book to **Internal storage / Audiobooks**. If the device is unavailable, choose **Retry**.

## What happens next

When the transfer finishes, the Send window closes automatically and a popup confirms the book title and destination. Press **Enter** or **Escape** to dismiss it. Safely eject a USB drive or SD card before removing it. For Android, use Windows' safe-removal command before unplugging the device.

## Mouse, shortcuts, and accessibility

Use the mouse to choose a destination, browse to a folder, refresh the device list, or start the send. Keyboard users can move through the destination and buttons with Tab and Shift+Tab. The USB and SD controls are hidden when using the saved Android device.

| Shortcut | Action |
|----------|--------|
| Ctrl+T | Open Send from the main window or Book Details |
| Alt+D | Focus Destination (when shown) |
| Alt+B | Browse for a folder (when shown) |
| Alt+R | Refresh the drive list or retry the saved device |
| Alt+S | Send the book (when shown) |
| Alt+/ | Re-read status |
| Escape | Close, keep the existing copy, or ask to cancel an active transfer |
| F1 | Keyboard shortcuts for this window |
| Shift+F1 | Help for this window |

## Related help

Click a guide name, or press Enter on its line, to open it. You can also open these from All Help Topics.

- [Preferences](10_preferences.md)
- [Listen to a book](26_listen_to_a_book.md)
