# Send Book to Player

On Windows and Linux, use **Send Book to Player** to copy a saved MP3 audiobook to the device you set up in AbCS.

## Set up the player

1. Connect the USB drive, mount the SD card, or connect the unlocked Android device in USB File Transfer mode.
2. Open **Preferences > Audio Players** and choose **Set up player**. If you already have a destination, choose **Change player**.
3. Select the player and transfer mode, then choose the destination. Removable drives are listed by label and location. Android devices are listed by name on Windows.
4. Save Preferences. AbCS uses this setup for each transfer until you change it.

On Linux, open the USB drive or SD card in the file manager first if it does not appear in the destination list. Then reopen the player setup. In a virtual machine, connect the USB device to the guest before opening it in the guest's file manager.

## Send a book

1. Select a saved audiobook in the main window or open it in Book Details. Press **Ctrl+T** or choose **Send Book to Player**. If the saved path is missing, use [Listen to a book](26_listen_to_a_book.md) to repair it first.
2. Review the title, author, device name, track count, and size. Choose **Transfer**, or press **Escape** to close the confirmation.
3. When AbCS reports that the transfer is complete, choose **Close**. Safely eject removable media before unplugging it.

If the saved device is missing, connect the named device or insert its card. Once the operating system recognizes it, choose **Retry**. Press **Escape** to close the dialog. To send to a different device, change the setup in Preferences.

## Replace or cancel a transfer

- If the book already exists, choose **Yes** to replace it. **No** has initial focus. Choose **No** or press **Escape** to keep the existing copy. AbCS copies and checks the replacement before moving the previous book.
- During copying, press **Escape** to pause and open the cancellation prompt. Choose **Yes** to cancel. Choose **No** or press **Escape** in that prompt to resume.

## Player-specific setup

- **Victor Reader Stream 3 SD card.** Initialize the card in the player, then mount it on the PC. After transferring, insert the card in the Stream 3 and open **Other Books**. If AbCS reports the bookshelf is missing, initialize the card in the player first.
- **Victor Reader Stratus M.** For a Stratus4 M or 12 M, choose the SD card or USB option in Preferences. Initialize SD cards in the player first. If the USB drive needs the Other Books folder, AbCS offers to create it when you confirm the transfer. Open **Other Books** on the player.
- **NLS Digital Advanced Player 2.** Use the USB flash drive profile. After transferring, connect the drive to the DA2 and open **Bookshelf**.
- **SensePlayer and APH Joy Player.** Choose the profile matching the media you use. AbCS copies each book into its own folder.
- **Android phone or tablet — USB (Windows).** Connect the unlocked device with a USB data cable and enable **File Transfer** on the device. In Preferences, choose the connected phone or tablet. AbCS saves each book in a folder under **Internal storage > Audiobooks** and offers to create **Audiobooks** if needed.

## Keyboard shortcuts

| Key | Action |
| --- | --- |
| Ctrl+T | Open Send from the main window or Book Details |
| Alt+R | Retry when the saved device is missing |
| Alt+S | Start copying from the transfer confirmation |
| Alt+/ | Read the current status or transfer progress |
| Escape | Close the dialog or ask to cancel an active transfer |
| F1 | Show the shortcuts available in the dialog |
| Shift+F1 | Open this Help topic |

## Related help

- [Preferences](10_preferences.md)
- [Listen to a book](26_listen_to_a_book.md)
