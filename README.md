# K4 MIDI and Keyboard Mapper

Control an Elecraft K4 with a CTR2-MIDI controller and a USB keyboard. The running bridge is currently hard-coded to find the CTR2-MIDI by its ALSA port name, which must contain `XIAO_ESP32S3`. Selecting another controller in the installer grants access to that device, but the bridge still looks for this name. The bridge reads MIDI and keyboard events and sends the mapped CAT commands to the radio on loopback port 9200. The included browser app edits both sets of mappings. After the one-time installation, the owner can update mappings or install a publisher-signed software release through the front USB port.

**Compatibility:** This installer targets the Elecraft K4 radio. It checks for an ext4 root partition and the expected K4 system files. General compatibility with other K4 disks than the owner's has not been established, but should be doable. 

### Adapting the source for another MIDI controller

- **Device detection.** Extend the installer to save the selected controller's USB vendor ID, product ID, serial number (when available), and MIDI interface. Have the bridge resolve that identity to the current ALSA port at startup and on reconnect. This lets the owner move the controller between USB ports. If two identical devices have no serial number, let the owner choose a physical port to distinguish them. [Installer device selection](K4-Install/devices.py) | [Bridge port discovery](K4-Install/bridge.py)
- **Button and knob mappings.** The bridge currently accepts channel 1 and expects CTR2-specific note and control-change numbers. A programmable controller can send those same messages once detection is adapted. For controllers with fixed assignments, extend the profile and bridge decoder to accept each control's channel, message type, and number, then expose those fields in the editor. Keep the installer and publisher copies of the bridge in sync. [Bridge decoder](K4-Install/bridge.py) | [Mapping editor](K4-Install/editor.html) | [Publisher bridge](K4-Publisher/bridge.py)

## 1. Make the bootable installer USB

1. Obtain **SystemRescue 13.03 amd64** (`systemrescue-13.03-amd64.iso`) and verify the ISO against the checksum supplied for that release. This is the 64-bit Arch Linux–based rescue environment used for testing. [SystemRescue downloads](https://www.system-rescue.org/Download/)
2. Back up anything you want to keep on the USB stick. **Flashing erases the selected stick.** A 16 GB stick was used for this project.
3. On Windows, open Rufus, select the intended USB device by capacity, then select the ISO. Choose **MBR**, **BIOS or UEFI**, and **FAT32**. Keep the ISO's volume label, **RESCUE1303**. Click **Start** and choose **ISO Image mode** if prompted. On Linux, use the SystemRescue USB Writer with the same ISO and select the intended stick. Both methods create a writable filesystem. [Rufus](https://rufus.ie/) · [Official USB instructions](https://www.system-rescue.org/Installing-SystemRescue-on-a-USB-memory-stick/)
4. Extract the installer ZIP to the root of the flashed stick, or copy the entire `K4-Install` source directory there. Check that the stick contains `K4-Install/start`, `K4-Install/profile.json`, and `K4-Install/update-public.pem` alongside the SystemRescue folders. [Installer ZIP](dist/K4-Install-test.zip)
5. For a first-install demonstration, leave the root-level `K4-MIDI` folder empty or absent so later insertion cannot import a previous test profile or software release. Eject the stick.

## 2. Install on the K4

1. Connect the CTR2-MIDI and the keyboard or wireless receiver to their intended ports. Insert the installer stick, boot from USB, and select **Boot SystemRescue using default options**. The rescue console supplies the privileges for installation. The owner needs no K4 root password, SSH login, or DEVMD access.
2. At the rescue prompt run:

   ```sh
   bash /run/archiso/bootmnt/K4-Install/start
   ```

3. Select the MIDI controller and keyboard by number. The installer records the selected interface in the fresh profile. MIDI permissions follow the selected controller model across USB ports. Keep the keyboard in the selected port.
4. Review the disk list and type the target partition path. The installer suggests the largest available internal ext4 partition, excludes USB drives, and checks your choice read-only for K4 system files. Read the displayed partition and hostname. If they match your intended K4 disk, type the exact confirmation shown, for example `INSTALL /dev/sda4`.
5. Review the completion message. The launcher displays its log path and pauses before rebooting. Boot from the internal disk. The mapper and update watcher start under the locked, unprivileged `k4user` account.
6. With the radio receiving, tap **F5** and **F6** to zoom in and back out. The default MIDI profile uses **Extended** button mode. Enable **Extended BTN Mode** on the CTR2-MIDI itself. In knob **Mode 3**, hold **Button 6** for about two seconds and release. The assigned MIDI note is **48**, mapped to `@ANTHEM;`. The bridge checks receive status before playback. The default map also includes transmit and tune controls; use the zoom keys for a receive-only keyboard check.

Fresh installs bind **Mode 3, Button 5 long press** (MIDI note **47**) and **Ctrl+Shift+D** to `@DOOM;`. Press it in receive to play the nine-second *At Doom's Gate* sidetone riff; press it again to stop. The bridge restores the CW pitch, mode and spot setting when playback ends. [Listen to the WAV preview](media/K4-DOOM-preview.wav)

## 3. Edit mappings and load them from the front port

1. Open the HTML editor in a browser on your computer. It runs locally as a single file. If viewing the file on GitHub, download it or open your local checkout. [Mapping editor](K4-Install/editor.html)
2. Click **Open profile** and choose your latest saved mapping file. For a fresh setup, start with the bundled profile. Use **Extended** for the supplied MIDI layout. Edit a button's short or long press, an encoder direction, or a keyboard shortcut. [Default profile](K4-Install/profile.json)
3. For a keyboard test, choose **Add row** and enter `Ctrl+Shift+2`, a label, and `FA00014260000;#SPN100000;`. This tunes VFO A to 14.260 MHz and sets the main panadapter span to 100 kHz.
4. Preserve your selected **Device ID** when exporting a customized keyboard profile. A blank field requests automatic selection, which can be ambiguous on composite receivers. If using the bundled profile on the test Microsoft receiver, its verified ID on the tested port was `Microsoft Microsoft® 2.4GHz Transceiver v9.0|usb-0000:00:15.0-3.1/input0`. Other hardware or ports can produce a different ID. For a MIDI-only JSON edit, omitting both `keyboard` and `keyboard_device` preserves the installed keyboard settings.
5. Click **Export profile**. On a FAT32 stick, create `K4-MIDI` at the root and save the exported file as **`K4-MIDI/profile.json`**. Keep a copy on your computer. The import replaces the saved mappings supplied in the file.
6. Eject the stick from the computer and insert it in the **running K4's front USB port**. Wait a few seconds. If you removed the keyboard receiver to insert the stick, swap it back into the same port. Try the shortcut. For a mapping-only test, keep `update.json` off this stick.

## 4. Install a software update as a radio owner

1. Download the publisher's signed **update.json**. The included release 4 is ready to copy. [Signed release 4](dist/update.json)
2. On a FAT32 stick, place it at **`K4-MIDI/update.json`**. Move any `K4-MIDI/profile.json` aside for a software-only update.
3. Insert the stick in the front port of the running K4 and allow about 10 seconds. The watcher verifies the signature and revision, checks the candidate bridge against the installed profile, and restarts the mapper. It restores the prior release if the new service fails its initial startup check.
4. Existing profiles keep their shortcuts. To enable DOOM after an upgrade, assign Mode 3 Button 5 long press to `@DOOM;` in Extended mode. For keyboard access, add a free shortcut in the current editor (the fresh-install default is **Ctrl+Shift+D**), enter `@DOOM;`, and import the profile as described above. The riff plays through the K4 spot tone. The MIDI anthem remains on note 48.

## 5. Build an update as the publisher

1. Install Python 3 and OpenSSL on your publishing computer. Edit `bridge.py` and/or `k4-mapper.service` in `K4-Publisher`, which contains the release 4 sources.
2. From that directory, sign the next revision with the **existing private key matching the installer's public key**. Substitute your private key path. Keep that key on your publishing computer and maintain a private backup.

   ```sh
   python make_update.py build "/path/to/k4-mapper-private.pem" 5 release
   ```

3. Publish **`release/K4-MIDI/update.json`** on your website. The owner downloads that one file and follows section 4. Use an increasing revision number for each subsequent release.
4. To maintain a first-install release, edit the corresponding files in `K4-Install`, verify the default profile and keyboard-selection flow, and rebuild the installer ZIP with `K4-Install/` as its top-level folder. The signed update mechanism covers the bridge and mapper unit. Changes to the installer, system device rules, or update watcher require a separate installer/administrative change.

## Repository layout

| Path | Contents |
| --- | --- |
| [K4-Install](K4-Install/) | USB launcher, device selection, offline installer, Python bridge, systemd user unit, updater, default profile, editor and public verification key |
| [K4-Publisher](K4-Publisher/) | Release 2 bridge and unit, public key and desktop signing tool |
| [dist](dist/) | First-install ZIP and signed release 4 update |
| [K4-Test](K4-Test/) | Sample mapping and front-panel smoke-test instructions |
| [legacy/ctr2-midi-k4](legacy/ctr2-midi-k4/) | Earlier system-wide bridge, desktop manager, PDF cheat-sheet generator, launchers and packaging tools |

The current radio app runs directly under Python 3. The current editor is self-contained HTML and JavaScript. Both run from the checked-in sources without a compilation step. The local K4 CAT listener is on port 9200. The active profile lives at `/opt/k4-user-mapper/state/profile.json`; the active release is selected by `/opt/k4-user-mapper/home/current`.

## Troubleshooting

- **No eligible partition or missing K4 system files:** Check the displayed `lsblk` output and the compatibility note above before proceeding.
- **MIDI works but keyboard shortcuts do nothing:** Check the selected keyboard interface, Device ID and receiver port. A receiver can expose both keyboard and media-control interfaces.
- **No USB import:** Check the first FAT partition, front port, folder name and exact filename. Eject the stick after saving, then reinsert it. A file accidentally named `profile.json.json` or `update.json.txt` will be ignored.
- **Update appears unchanged:** Verify the key pairing, revision number and USB filename. On an available administrative console, inspect the current boot with `journalctl -b _SYSTEMD_USER_UNIT=k4-update.service` or `journalctl -b _SYSTEMD_USER_UNIT=k4-mapper.service`.
