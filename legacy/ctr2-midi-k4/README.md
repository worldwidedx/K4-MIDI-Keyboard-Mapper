# Elecraft K4 MIDI Control

The editor programs the mapping used by the CAT bridge on the K4. The CTR2-MIDI can stay connected to a front or rear USB-A port. The editor and computer can be closed after transfer.

## Manage the radio from the editor

1. On Windows, you can run the separate **Start CTR2-MIDI Mapper.cmd** download directly. It extracts its bundled files next to the download. If using the ZIP instead, right-click it, select **Extract All**, then run **Start Mapper.cmd** from the extracted folder. On macOS or Linux, open a terminal in the extracted folder and run `sh start-mapper.sh`. The launcher needs Python 3.9 or later and downloads the SSH and PDF libraries on first run. It opens the editor in your browser at a local address.
2. Enter the K4's IP address and root password. Leave the password blank if your radio accepts an SSH key or an empty password. The app keeps the entered password only in the open page and uses SSH to reach the radio. It does not write passwords to disk. If the SSH key is new, verify the displayed fingerprint before trusting it for the session.
3. Select **Check status**. Use **Install / update bridge** to copy the bridge and service onto the K4. First install uses the profile in the editor. An update preserves the active profile and the service's startup setting.
4. Edit the CAT commands, then select **Send profile**. The K4 validates the replacement before switching to it. A running bridge restarts to load the new profile. A stopped bridge stays stopped.
5. **Enable bridge** starts it now and on subsequent boots. **Disable bridge** stops it and removes it from startup. **Uninstall bridge** stops and removes the bridge, startup entry, and active profile. Export a copy first if you want to keep the active mappings.

With the bridge installed and enabled, the K4 handles MIDI and CAT by itself. Start the manager again whenever you want to change the mapping or manage the service.

## Edit a profile

1. Use the managed editor above, or open `editor.html` directly for offline profile editing. The offline file can import and export JSON.
2. Match **Button mode** and the eight **MIDI format** fields to your CTR2-MIDI settings. The starter uses Wheel A for CC 100 and Slider A for CC 101–107, matching the K4-Control Map 1 settings. Normal mode has six short and six long presses. Extended mode has those presses for each of four encoder modes.
3. Enter ordinary K4 CAT commands. End each command with a semicolon. A sequence such as `UP;UP;` is allowed. Leave an assignment blank to disable it. The VFO A preset uses `UP;` and `DN;`. The VFO B preset uses `UPB;` and `DNB;`.
4. Export `profile.json`. The profile contains the selected button mode. Keep separate profile files if you use both modes.

The bundled test profile uses the QK4 Mobile control layout. Home turn tunes VFO A and Mode 1 turn tunes VFO B. The other assignments use main-receiver CAT controls. Extended mode puts the button defaults in Home and leaves Modes 1–3 empty.

Button 3 short press sends `SW30;`, the K4's XMIT switch. In SSB it toggles between transmit and receive. Button 3 long press still toggles noise reduction. Button 6 long press still sends `SW16;` (TUNE). For the first PTT test, use an SSB mode and confirm the K4 shows **TX Test** before pressing Button 3. If an amplifier is connected, leave it in standby. The front-panel XMIT switch can return the radio to receive.

The test profile uses five bridge adjustments (`@BW±;`, `@NR±;`, `@PC±;`, `@KS±;`, and `@SPAN±;`). Each reads the current setting and sends an ordinary K4 CAT command with the new value. These entries can be replaced with plain CAT commands. The bridge validates command framing and the K4 interprets the CAT command parameters.

## Play the anthem

In **Buttons**, choose a target and select **Assign Star-Spangled Banner**. It replaces that one button assignment in the draft. Install or update the bridge before sending this profile if the K4 has an older bridge.

With the bridge running and the K4 receiving, press the assigned button. The bridge switches to CW if needed and plays one verse in about 52 seconds through the K4 speaker. Press the same button again, or use another mapped control, to stop playback. The bridge switches SPOT off and restores the CW pitch and previous operating mode when playback ends or is canceled. The action is available only as a standalone button mapping (`@ANTHEM;`).

## Print a mapping cheat sheet

In the desktop mapper, choose **US Letter** or **A4** and select **Export cheat sheet PDF**. The PDF reflects the profile currently open in the editor, including unsent edits. To print the installed mapping, select **Load K4 profile** first. That replaces the editor draft with the profile read over SSH. Encoder directions and button presses are listed under their respective modes. Macros are explained step by step with the original CAT text underneath. Commands without a built-in description are marked as custom. You can export an open profile without connecting to the K4.

## Manual SSH option

The bridge uses Python 3, `amidi`, and the K4's local CAT service at `127.0.0.1:9200`. Stop any previous `amidi` listener or tuning script first. From the computer, replace `K4_ADDRESS` with the address you use for SSH. These commands assume you extracted this bundle and opened a terminal in that folder.

```sh
ssh root@K4_ADDRESS 'mkdir -p /opt/ctr2-midi-bridge'
scp bridge.py profile.json ctr2-midi-bridge.service root@K4_ADDRESS:/opt/ctr2-midi-bridge/
```

If SCP reports that SFTP is unavailable, retry the same command with `scp -O` to use the legacy SCP transfer protocol.

At the K4 SSH prompt, run the following. Turn the knob in Home mode and check VFO A. Press Ctrl+C to end the foreground test.

```sh
cd /opt/ctr2-midi-bridge
python3 bridge.py --check profile.json
python3 bridge.py profile.json
```

The bridge selects the ALSA input by the name `XIAO_ESP32S3` and resolves its port on each connection. It waits for the MIDI device and CAT service, and reconnects if either closes. If the controller appears under a different ALSA name, run `amidi -l` and pass the appropriate unique name substring with `--device` in both the foreground command and the service's `ExecStart` line.

## Start with the K4

After the foreground test passes, run these at the K4 SSH prompt.

```sh
install -m 0644 /opt/ctr2-midi-bridge/ctr2-midi-bridge.service /etc/systemd/system/ctr2-midi-bridge.service
systemctl daemon-reload
systemctl start ctr2-midi-bridge
systemctl status ctr2-midi-bridge --no-pager
journalctl -u ctr2-midi-bridge -n 20 --no-pager
```

Check the knob and the PTT toggle in TX Test with the service running. Then enable startup and verify it after a normal power cycle.

```sh
systemctl enable ctr2-midi-bridge
```

To stop the bridge and remove it from startup, run `systemctl disable --now ctr2-midi-bridge`. The service adds a local startup entry and uses the stock K4 CAT interface.

## Replace a profile

Transfer the new profile as a candidate, validate it on the K4, and replace the active profile only if validation passes. This leaves the working profile in place when a candidate is invalid.

```sh
scp profile.json root@K4_ADDRESS:/opt/ctr2-midi-bridge/profile.next.json
ssh root@K4_ADDRESS 'cd /opt/ctr2-midi-bridge && python3 bridge.py --check profile.next.json && mv profile.next.json profile.json && systemctl restart ctr2-midi-bridge'
```

## References

- [Elecraft K4 Programmer's Reference](https://ftp.elecraft.com/K4/Manuals%20Downloads/K4ProgrammersReferencerev.D12.html)
- [Lynovation CTR2-MIDI manuals](https://ctr2.lynovation.com/ctr2-midi-operation-manual/)
- [QK4 Mobile](https://github.com/worldwidedx/QK4-Mobile), reference for CTR2 encoder and button-mode behavior
- [The Star-Spangled Banner, melody transcription](https://abcnotation.com/tunePage?a=trillian.mit.edu%2F~jc%2Fmusic%2Fabc%2Fmirror%2FLesterBailey%2Fmelnets_big_abc_file%2F14243)

## Build the downloadable tools

From the repository root, run `python tools/build_distribution.py` to generate the ZIP, standalone Windows launcher, and offline HTML editor under `dist/`. Run `python tools/build_foreground_test.py` for the paste-in SSH test that checks TX Test before forwarding the starter profile's transmit buttons. These commands only generate local files.
### Update mappings from the front USB port

Export the mapping from the editor and save it as `K4-MIDI/profile.json` on
the first FAT/FAT32 partition of a USB drive. Insert the drive into the front
USB-A port while the bridge is running. The bridge also checks at startup.
It mounts the partition read-only, reads up to 64 KiB, and unmounts it before
validating the mapping. A valid change takes effect on subsequent MIDI input
and persists across boots. The last active profile is saved next to the
active file as `profile.previous.json`. Reinsert the drive to retry a
corrected file. Import results appear in the bridge service journal.

