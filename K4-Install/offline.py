"""Configure the inactive filesystem from the installer's private chroot."""
import grp
import os
from pathlib import Path
import pwd
import shutil
import subprocess
import sys
from devices import FRONT, HELPER, SOURCE, USER, run, write_system

APP = Path("/opt/k4-user-mapper")
STATE = APP / "state"
UNIT = "k4-mapper.service"
UNITS = Path("/etc/systemd/system")
MARKER = APP / ".managed-v1"


def as_service(command):
    run("su", "-s", "/bin/sh", "-c", command, USER)


def main():
    if not (SOURCE == Path("/run/k4-installer") and os.getuid() == 0
            and not Path("/run/systemd/private").exists()):
        sys.exit("Use install.sh from the rescue console.")
    if not Path("/usr/lib/systemd/system/user@.service").exists() and not Path("/lib/systemd/system/user@.service").exists():
        sys.exit("Target lacks the systemd user manager.")
    run("openssl", "pkey", "-pubin", "-in", str(SOURCE / "update-public.pem"), "-noout")
    for tool in ("amidi", "systemctl", "useradd", "su", "systemd-tmpfiles"):
        if not shutil.which(tool):
            sys.exit("Required target program missing: " + tool)
    for legacy in ("ctr2-midi-bridge.service",):
        if subprocess.run(["systemctl","--root=/","is-enabled","--quiet",legacy]).returncode == 0:
            sys.exit("Original mapper enabled. Use the clean clone to keep the working installation intact.")
    run(sys.executable, "-B", str(SOURCE / "bridge.py"), "--check", str(SOURCE / "profile.json"))
    if os.path.lexists(APP) and (APP.is_symlink() or not MARKER.is_file() or
                                APP.stat().st_uid or APP.stat().st_mode & 0o022):
        sys.exit("Unmanaged application directory already exists.")
    for path in (APP.parent, UNITS):
        if path.is_symlink() or path.stat().st_uid or path.stat().st_mode & 0o022:
            sys.exit("Expected a root-controlled directory: " + str(path))
    try:
        account = pwd.getpwnam(USER)
    except KeyError:
        account = None
    if account and not MARKER.exists():
        sys.exit("Unrelated account named k4user already exists.")
    APP.mkdir(mode=0o755, exist_ok=True)
    MARKER.touch(mode=0o600, exist_ok=True)
    if account is None:
        run("useradd","--system","--user-group","--no-create-home","--home-dir","/nonexistent",
            "--shell",shutil.which("nologin") or "/bin/false","--password","!",USER)
        account = pwd.getpwnam(USER)
    if (not account.pw_uid or not account.pw_gid or grp.getgrgid(account.pw_gid).gr_name != USER
            or set(os.getgrouplist(USER,account.pw_gid)) != {account.pw_gid}
            or account.pw_dir not in ("/nonexistent", str(APP / "home")) or Path(account.pw_shell).name not in ("nologin","false")):
        sys.exit("Unexpected service account settings.")
    if STATE.is_symlink():
        sys.exit("Unexpected state directory link.")
    STATE.mkdir(mode=0o700, exist_ok=True)
    os.chown(STATE,account.pw_uid,account.pw_gid)
    STATE.chmod(0o700)
    # Root never follows or opens a filename inside the user-owned directory.
    as_service("set -eu; cd /opt/k4-user-mapper/state; umask 077; "
               "if [ ! -e profile.json ]; then cp /run/k4-installer/profile.json profile.json; fi; "
               "chmod 600 profile.json; "
               "/usr/bin/python3 -B /run/k4-installer/bridge.py --check profile.json")
    home = APP / "home"
    if home.is_symlink():
        sys.exit("Unexpected mapper home link.")
    home.mkdir(mode=0o700, exist_ok=True)
    os.chown(home, account.pw_uid, account.pw_gid)
    home.chmod(0o700)
    if account.pw_dir != str(home):
        run("usermod", "--home", str(home), USER)
    write_system(UNITS / ("user@" + str(account.pw_uid) + ".service.d") / "50-k4-mapper.conf",
                 "# Managed by k4-user-mapper\n[Service]\nNoNewPrivileges=yes\n"
                 "ProtectSystem=strict\nPrivateTmp=yes\n"
                 "Environment=XDG_RUNTIME_DIR=/run/user/%i\n"
                 "ReadWritePaths=" + str(home) + " " + str(STATE) + " /run/user/%i\n")
    key = APP / "update-public.pem"
    public = (SOURCE / key.name).read_text()
    if key.exists() and key.read_text() != public:
        sys.exit("Installer signing key differs from the paired key.")
    write_system(key, public)
    write_system(APP / "updater.py", (SOURCE / "updater.py").read_text())
    as_service("/usr/bin/python3 -B /opt/k4-user-mapper/updater.py --seed")
    linger = Path("/var/lib/systemd/linger")
    linger.mkdir(parents=True, exist_ok=True)
    (linger / USER).touch(mode=0o644)
    # The old root-owned unit, if present, belongs to the first non-root edition.
    old = UNITS / UNIT
    if old.exists():
        if "# Managed by k4-user-mapper" not in old.read_text():
            sys.exit("Unrelated system unit: " + str(old))
        run("systemctl","--root=/","disable",UNIT)
    write_system(UNITS / "run-k4mapperusb.mount", f"""# Managed by k4-user-mapper
[Unit]
Description=Read-only K4 front USB profile volume
[Mount]
What={FRONT}
Where=/run/k4mapperusb
Type=vfat
Options=ro,nodev,nosuid,noexec,uid=0,gid={account.pw_gid},fmask=0137,dmask=0027
""")
    write_system(UNITS / "run-k4mapperusb.automount", """# Managed by k4-user-mapper
[Unit]
Description=On-demand K4 front USB profile volume
[Automount]
Where=/run/k4mapperusb
TimeoutIdleSec=2
[Install]
WantedBy=multi-user.target
""")
    for kind in ("midi", "keyboard"):
        rule = SOURCE / (kind + ".rules")
        if rule.exists():
            write_system(HELPER, """#!/bin/sh
# Managed by k4-user-mapper
set -eu
case "$1" in
    /dev/snd/controlC*) access=rw- ;;
    /dev/input/event*|/dev/snd/midiC*) access=r-- ;;
    *) exit 1 ;;
esac
test -c "$1"
printf 'a+ %s - - - - u:k4user:%s\\n' "$1" "$access" | """ + shutil.which("systemd-tmpfiles") + " --create -\n", 0o755)
            write_system("/etc/udev/rules.d/98-k4-user-" + kind + ".rules", rule.read_text())
    for unit in ("run-k4mapperusb.automount",):
        run("systemctl","--root=/","enable",unit)
        run("systemctl","--root=/","is-enabled",unit)
    print("Enabled user unit " + UNIT + " for boot, UID " + str(account.pw_uid))


if __name__ == "__main__":
    main()
