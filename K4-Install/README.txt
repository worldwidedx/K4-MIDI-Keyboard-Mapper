K4 MIDI and keyboard mapper - first install on the clean K4 test clone

Connect the controller and keyboard. Boot this USB and choose SystemRescue's
default entry. At its console, run:

  bash /run/archiso/bootmnt/K4-Install/start

Choose each attached device by number. Verify the displayed disk and hostname
before confirming. When the installer reports success and reboots, choose the
internal disk or remove the installer stick during restart. This build checks
the root partition ID of the saved K4 clone. It stops if the original system
bridge is enabled. There is no SSH, DEVMD or key-pairing step for the owner.

Updating your mappings
  Open editor.html on your computer. Open your current profile if customized,
  add or edit a mapping, and export it. Save it on a FAT stick as
  K4-MIDI/profile.json and insert it in the running radio's front port.
  The file contains the whole profile. Keep your edited copy on the computer.

Installing a publisher software update
  Download update.json from the publisher. Save it as K4-MIDI/update.json
  on a FAT USB drive and insert it in the running radio's front port.
  The radio verifies the signature and restarts the mapper. Your mappings
  are preserved. Use a stick without K4-MIDI/profile.json for software only.
