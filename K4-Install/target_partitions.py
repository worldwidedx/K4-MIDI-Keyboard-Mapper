"""Print eligible install partitions, largest first, from lsblk JSON."""
import json
import sys


def partitions(disks):
    candidates = []
    for disk in disks:
        children = disk.get("children", [])
        if (disk["type"] != "disk" or disk["tran"] == "usb" or disk["rm"]
                or disk["ro"]):
            continue
        # Exclude the whole rescue disk, even when its transport is unknown.
        pending = [disk]
        while pending:
            node = pending.pop()
            if "/run/archiso/bootmnt" in (node["mountpoints"] or []):
                break
            pending.extend(node.get("children", []))
        else:
            for part in children:
                if (part["type"] == "part" and part["fstype"] == "ext4"
                        and not part["ro"] and not any(part["mountpoints"] or [])
                        and not part.get("children")):
                    candidates.append((int(part["size"]), part["path"]))
    return sorted(candidates, reverse=True)


if __name__ == "__main__":
    for size, path in partitions(json.load(sys.stdin)["blockdevices"]):
        print(size, path)
