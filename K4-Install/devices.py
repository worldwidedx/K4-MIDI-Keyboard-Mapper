import argparse
import grp
import os
from pathlib import Path
import pwd
import re
import shlex
import shutil
import stat
import subprocess
import tempfile
import time

USER = "k4user"


def seed_keyboard(profile_path, node):
    import json
    from bridge import keyboards, decode_profile
    device = next((d for d in keyboards() if d["node"] == str(Path(node).resolve())), None)
    if device is None:
        raise ValueError("The selected interface does not expose mapper shortcut keys.")
    profile = json.loads(profile_path.read_text(encoding="utf-8-sig"))
    profile["keyboard_device"] = device["id"]
    decode_profile(profile)
    profile_path.write_text(json.dumps(profile, indent=2) + "\n", encoding="ascii")

FRONT = "/dev/disk/by-path/pci-0000:00:15.0-usb-0:3.1:1.0-scsi-0:0:0:0-part1"
HELPER = "/usr/local/libexec/k4-user-device-read"
SOURCE = Path(__file__).resolve().parent


def run(*args):
    return subprocess.run(args, check=True)


def write_system(path, data, mode=0o644):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text() != data and "Managed by k4-user-mapper" not in path.read_text():
        raise RuntimeError("Unrelated existing file: " + str(path))
    with tempfile.NamedTemporaryFile(dir=str(path.parent), delete=False) as tmp:
        try:
            tmp.write(data.encode())
            tmp.flush()
            os.fchmod(tmp.fileno(), mode)
            tmp.close()
            os.replace(tmp.name, path)
        finally:
            if os.path.exists(tmp.name):
                os.unlink(tmp.name)


def identify_device(arg, kind):
    node = Path(arg).resolve(strict=True)
    pattern = r"/dev/snd/midiC(\d+)D\d+" if kind == "midi" else r"/dev/input/event\d+"
    match = re.fullmatch(pattern, str(node))
    if not match or not stat.S_ISCHR(node.stat().st_mode):
        raise ValueError("Expected a " + kind + " device: " + str(node))
    subsystem = "sound" if kind == "midi" else "input"
    syspath = (Path("/sys/class") / subsystem / node.name).resolve(strict=True)
    usb = next((p for p in syspath.parents if (p / "idVendor").is_file()), None)
    if not usb or not re.fullmatch(r"\d+-\d+(?:\.\d+)*", usb.name):
        raise ValueError("Device must be attached via USB")
    vendor, product = [(usb / attr).read_text().strip() for attr in ("idVendor", "idProduct")]
    if not all(re.fullmatch(r"[0-9a-fA-F]{4}", v) for v in (vendor, product)):
        raise ValueError("Invalid USB identifiers")
    matchers = [f'SUBSYSTEM=="{subsystem}"',
                f'ATTRS{{idVendor}}=="{vendor}"', f'ATTRS{{idProduct}}=="{product}"']
    if kind == "keyboard":
        matchers.insert(1, f'KERNELS=="{usb.name}"')
        props = subprocess.check_output(["udevadm","info","--query=property","--name",str(node)], text=True)
        if "ID_INPUT_KEYBOARD=1" not in props.splitlines():
            raise ValueError("Selected input is not identified as a keyboard")
        matchers.extend(['ENV{ID_INPUT_KEYBOARD}=="1"', 'KERNEL=="event*"'])
    else:
        matchers.append('KERNEL=="midiC*|controlC*"')
    rules = '# Managed by k4-user-mapper\n' + ', '.join(matchers + [f'RUN+="{HELPER} $devnode"']) + '\n'
    nodes = [node] if kind == "keyboard" else [node, node.parent / ("controlC" + match.group(1))]
    return kind, rules, nodes


