"""Partition discovery fixtures for the SystemRescue installer."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "K4-Install"))
from target_partitions import partitions


def part(path, size, **changes):
    return dict(dict(type="part", path=path, size=size, fstype="ext4",
                     ro=False, mountpoints=[None]), **changes)


def disk(*children, **changes):
    return dict(dict(type="disk", tran="sata", rm=False, ro=False,
                     mountpoints=[None], children=list(children)), **changes)


class Targets(unittest.TestCase):
    def test_largest_internal_partition(self):
        radio = disk(part("/dev/sdc1", 2, fstype="vfat"), part("/dev/sdc2", 5),
                     part("/dev/sdc4", 25), part("/dev/sdc5", 50, mountpoints=["/mnt"]))
        backup = disk(part("/dev/sdb1", 1000), tran="usb")
        rescue = disk(part("/dev/sda1", 1, mountpoints=["/run/archiso/bootmnt"]),
                      part("/dev/sda2", 100), tran=None)
        self.assertEqual(partitions([rescue, radio, backup]),
                         [(25, "/dev/sdc4"), (5, "/dev/sdc2")])

    def test_no_eligible_targets(self):
        p = part("/dev/sdb1", 100)
        self.assertEqual(partitions([disk(p, rm=True), disk(p, ro=True),
                                     disk(dict(p, ro=True))]), [])


if __name__ == "__main__":
    unittest.main()
