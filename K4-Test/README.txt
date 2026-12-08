Front-panel tests - use the normally running K4 after the first installation

1. On Windows open K4-Install/editor.html. Start with K4-Install/profile.json
   for the fresh install. Add Ctrl+Shift+2 with CAT text:
     FA00014260000;#SPN100000;
   Export to K4-MIDI/profile.json at the root of a FAT USB stick. You can also
   copy the prepared K4-Test/profile.json there. Eject it, insert it in the
   front port, wait a few seconds, then press Ctrl+Shift+2. Expect VFO A to
   read 14.260 MHz and main panadapter span to read 100 kHz. Briefly tap F5.
   Release 1 requests 80 kHz; releases 2 and 3 request 50 kHz.

2. For the software-only test, return the stick to Windows and move the active
   K4-MIDI/profile.json out of that folder. Download the publisher's update.json
   and place it at K4-MIDI/update.json. Eject it and insert it in the running
   radio's front port. Allow about 10 seconds for restart. Press Ctrl+Shift+2
   again and tap F5 once. Release 3 requests 50 kHz from 100 kHz. Test Ctrl+Shift+D for the DOOM riff.
   The custom shortcut still working verifies your mapping was preserved.
   Both steps change the receiver's tuning or panadapter span.

K4-Test/profile.json is a complete first-install test profile. When editing
your own customized mappings, use your latest saved profile as the starting
point. The K4 reads mapping and program updates from the K4-MIDI folder only.
