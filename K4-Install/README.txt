K4 MIDI and keyboard mapper - first install on the K4

Connect the controller and keyboard. Boot this USB and choose SystemRescue's
default entry. At its console, run:

  bash /run/archiso/bootmnt/K4-Install/start

Choose each attached device by number. Review the disk list and type the target
partition path. The installer suggests the largest available internal ext4
partition and checks your choice read-only for K4 system files. Verify the
hostname and type the exact INSTALL confirmation. When installation succeeds,
boot the internal disk. The installer stops if the original system bridge is
enabled. There is no SSH, DEVMD or key-pairing step for the owner.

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
