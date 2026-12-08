# Managed by k4-user-mapper
"""Front USB release installation. Runs entirely as k4user."""
import base64
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

APP = Path("/opt/k4-user-mapper")
HOME = APP / "home"
RELEASES = HOME / "releases"
CURRENT = HOME / "current"
PENDING = HOME / "pending"
UNITS = HOME / ".config/systemd/user"
NAME = "k4-mapper.service"
FILES = ("bridge.py", NAME)
FRONT = Path("/dev/disk/by-path/pci-0000:00:15.0-usb-0:3.1:1.0-scsi-0:0:0:0-part1")
UPDATE = Path("/run/k4mapperusb/K4-MIDI/update.json")
PROFILE = APP / "state/profile.json"
LIMIT = 2 * 1024 * 1024


def sync_dir(path):
    fd = os.open(str(path), os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def link(path, dest):
    tmp = path.with_name("." + path.name + ".new")
    if tmp.is_symlink():
        tmp.unlink()
    tmp.symlink_to(dest)
    os.replace(tmp, path)
    sync_dir(path.parent)


def seed():
    source = Path("/run/k4-installer")
    RELEASES.mkdir(exist_ok=True)
    if not CURRENT.is_symlink():
        initial = RELEASES / "4"
        initial.mkdir(exist_ok=True)
        for filename in FILES:
            shutil.copyfile(source / filename, initial / filename)
        link(CURRENT, initial)
    UNITS.mkdir(parents=True, exist_ok=True)
    link(UNITS / NAME, CURRENT / NAME)
    watcher = "k4-update.service"
    (UNITS / watcher).write_text("[Unit]\nDescription=K4 front USB software updates\n"
        "[Service]\nExecStart=/usr/bin/python3 -Bu /opt/k4-user-mapper/updater.py\n"
        "NoNewPrivileges=yes\nRestart=always\nRestartSec=3\nUMask=0077\n")
    wants = UNITS / "default.target.wants"
    wants.mkdir(exist_ok=True)
    for name in (NAME, watcher):
        link(wants / name, UNITS / name)


def ctl(*args):
    return subprocess.check_output(["systemctl","--user", *args], timeout=45).decode().strip()


def restart():
    ctl("daemon-reload")
    ctl("reset-failed", NAME)
    ctl("restart", NAME)
    pid = int(ctl("show", "-p", "MainPID", "--value", NAME))
    time.sleep(3)
    if pid <= 0 or ctl("is-active", NAME) != "active" or int(ctl("show","-p","MainPID","--value",NAME)) != pid:
        raise ValueError("Updated mapper failed its startup check")


def recover():
    if PENDING.is_symlink():
        link(CURRENT, os.readlink(PENDING))
        restart()
        PENDING.unlink()
        sync_dir(HOME)


def apply(data):
    envelope = json.loads(data.decode("utf-8"))
    body = base64.b64decode(envelope["release"], validate=True)
    signature = base64.b64decode(envelope["signature"], validate=True)
    with tempfile.NamedTemporaryFile() as sig:
        sig.write(signature)
        sig.flush()
        subprocess.run(["openssl","dgst","-sha256","-verify",str(APP / "update-public.pem"),
                        "-signature",sig.name],input=body,check=True,timeout=10)
    package = json.loads(body.decode("utf-8"))
    n = package["revision"]
    old = CURRENT.resolve(strict=True)
    if type(n) is not int or not 1 <= n <= 2147483647:
        raise ValueError("Invalid software revision")
    if n <= int(old.name):
        return
    target = RELEASES / str(n)
    with tempfile.TemporaryDirectory(dir=str(RELEASES)) as temp:
        stage = Path(temp) / "payload"
        stage.mkdir()
        for name in FILES:
            with (stage / name).open("wb") as f:
                f.write(package[name].encode("utf-8"))
                f.flush()
                os.fsync(f.fileno())
        subprocess.run([sys.executable,"-B",str(stage / "bridge.py"),"--check",str(PROFILE)],check=True,timeout=20)
        sync_dir(stage)
        if target.exists():
            shutil.rmtree(target)
        stage.rename(target)
        sync_dir(RELEASES)
    link(PENDING, old)
    try:
        link(CURRENT, target)
        restart()
    except Exception:
        recover()
        raise
    PENDING.unlink()
    sync_dir(HOME)
    logging.warning("Installed mapper revision %s", n)
    for path in RELEASES.iterdir():
        if path.name.isdigit() and path not in (old,target):
            shutil.rmtree(path)


def watch():
    recover()
    seen = None
    while True:
        insertion = None
        try:
            node = FRONT.lstat()
            insertion = (node.st_ino, node.st_ctime_ns)
            if insertion != seen:
                with UPDATE.open("rb") as f:
                    if os.fstat(f.fileno()).st_dev != FRONT.stat().st_rdev:
                        raise ValueError("Update is not on the front USB partition")
                    data = f.read(LIMIT + 1)
                seen = insertion
                if len(data) > LIMIT:
                    raise ValueError("Update too large")
                apply(data)
        except FileNotFoundError:
            seen = insertion
        except Exception:
            logging.exception("Front USB software update failed")
            if PENDING.is_symlink():
                raise
        time.sleep(1)


if __name__ == "__main__":
    if os.getuid() == 0:
        sys.exit("Run as k4user")
    os.umask(0o077)
    seed() if sys.argv[1:] == ["--seed"] else watch()
