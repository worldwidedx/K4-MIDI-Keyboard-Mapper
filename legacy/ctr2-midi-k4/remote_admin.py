"""Run one bridge management action on the K4 over SSH."""

import contextlib
import fcntl
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

APP = Path("/opt/ctr2-midi-bridge")
BRIDGE = APP / "bridge.py"
PROFILE = APP / "profile.json"
UNIT = Path("/etc/systemd/system/ctr2-midi-bridge.service")
SERVICE = "ctr2-midi-bridge.service"


def systemctl(*args, check=True):
    result = subprocess.run(["systemctl", *args], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, universal_newlines=True, timeout=18)
    if check and result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "systemctl failed")
    return result.stdout.strip()


def state():
    running = systemctl("is-active", SERVICE, check=False) or "unknown"
    boot = systemctl("is-enabled", SERVICE, check=False) or "unknown"
    return {"installed": all(path.is_file() for path in (UNIT, BRIDGE, PROFILE)),
            "running": running, "boot": boot}


def restore_service(previous):
    if previous["boot"] == "enabled":
        systemctl("enable", SERVICE)
    else:
        systemctl("disable", SERVICE)
    systemctl("start" if previous["running"] == "active" else "stop", SERVICE)


def write_atomic(path, content, mode=0o644):
    with tempfile.NamedTemporaryFile(dir=str(path.parent), prefix=".ctr2-", delete=False) as temp:
        staged = Path(temp.name)
        try:
            temp.write(content)
            temp.flush()
            os.fchmod(temp.fileno(), mode)
            os.fsync(temp.fileno())
            temp.close()
            os.replace(str(staged), str(path))
        finally:
            unlink(staged)


def unlink(path):
    try:
        path.unlink()
    except FileNotFoundError:
        pass


@contextlib.contextmanager
def preserve_files(paths):
    original = {path: (path.read_bytes(), stat.S_IMODE(path.stat().st_mode))
                for path in paths if path.exists()}
    try:
        yield
    except Exception:
        for path in paths:
            if path in original:
                write_atomic(path, *original[path])
            else:
                unlink(path)
        raise


def check_profile(bridge, profile_bytes):
    with tempfile.TemporaryDirectory() as folder:
        candidate = Path(folder) / "profile.json"
        candidate.write_bytes(profile_bytes)
        result = subprocess.run([sys.executable, "-B", str(bridge), "--check", str(candidate)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                universal_newlines=True, timeout=8)
        if result.returncode:
            raise ValueError(result.stderr.strip() or "The bridge rejected the profile")


def change_installation(operation, previous):
    try:
        with preserve_files((BRIDGE, PROFILE, UNIT)):
            operation()
    except Exception:
        try:
            systemctl("daemon-reload")
            if previous["installed"]:
                restore_service(previous)
        except Exception as recovery_error:
            raise RuntimeError("Installation change failed and recovery was incomplete: {}"
                               .format(recovery_error))
        raise


def install(request, previous):
    if not shutil.which("amidi"):
        raise RuntimeError("amidi was not found on the K4")
    content = PROFILE.read_bytes() if PROFILE.exists() else profile_content(request)
    bridge_bytes = request["bridge"].encode("utf-8")
    unit_bytes = request["unit"].encode("utf-8")
    with tempfile.TemporaryDirectory() as folder:
        candidate_bridge = Path(folder) / "bridge.py"
        candidate_bridge.write_bytes(bridge_bytes)
        check_profile(candidate_bridge, content)
    APP.mkdir(parents=True, exist_ok=True)

    def publish():
        write_atomic(BRIDGE, bridge_bytes)
        if not PROFILE.exists():
            write_atomic(PROFILE, content)
        write_atomic(UNIT, unit_bytes)
        systemctl("daemon-reload")
        if previous["running"] == "active":
            systemctl("restart", SERVICE)

    change_installation(publish, previous)
    return "Bridge installed. Existing profile and startup choice were kept." if previous["installed"] else "Bridge installed. Select Enable bridge when you are ready to start it."


def profile_content(request):
    profile = request.get("profile")
    if not isinstance(profile, dict):
        raise ValueError("A profile is required")
    return (json.dumps(profile, indent=2, ensure_ascii=True) + "\n").encode("ascii")


def send_profile(request, previous):
    profile = dict(request["profile"])
    saved = json.loads(PROFILE.read_text(encoding="utf-8-sig"))
    for key in ("keyboard", "keyboard_device"):
        if key in saved:
            profile.setdefault(key, saved[key])
    content = profile_content({"profile": profile})
    check_profile(BRIDGE, content)
    running = previous["running"] == "active"
    try:
        with preserve_files((PROFILE,)):
            write_atomic(PROFILE, content)
            if running:
                systemctl("restart", SERVICE)
    except Exception:
        if running:
            systemctl("restart", SERVICE)
        raise
    return "Profile sent. Bridge restarted." if running else "Profile sent. The bridge is stopped."


def uninstall(previous):
    def remove():
        if UNIT.exists():
            systemctl("disable", "--now", SERVICE)
        for path in (UNIT, BRIDGE, PROFILE):
            unlink(path)
        systemctl("daemon-reload")

    change_installation(remove, previous)
    try:
        APP.rmdir()
    except OSError:
        pass
    return "Bridge and active profile uninstalled."


def change_startup(enabled, previous):
    try:
        systemctl("enable" if enabled else "disable", "--now", SERVICE)
    except Exception:
        restore_service(previous)
        raise


def dispatch(request):
    action = request.get("action")
    previous = state()
    if action == "status":
        return {"message": "Radio status checked.", **previous}
    if action == "read":
        if not PROFILE.is_file():
            raise RuntimeError("There is no active bridge profile on the K4")
        return {"message": "Loaded the active K4 profile.",
                "profile": json.loads(PROFILE.read_text(encoding="utf-8-sig")), **previous}
    if action == "install":
        message = install(request, previous)
    elif action == "uninstall":
        message = uninstall(previous)
    else:
        if not previous["installed"]:
            raise RuntimeError("Install the bridge on the K4 first")
        if action == "send":
            message = send_profile(request, previous)
        elif action == "enable":
            change_startup(True, previous)
            message = "Bridge started and enabled at boot."
        elif action == "disable":
            change_startup(False, previous)
            message = "Bridge stopped and disabled at boot."
        else:
            raise ValueError("Unknown bridge action")
    return {"message": message, **state()}


def main():
    try:
        if os.geteuid() != 0:
            raise RuntimeError("Connect as root to manage the bridge")
        request = json.load(sys.stdin)
        if request.get("action") in ("status", "read"):
            print(json.dumps(dispatch(request)))
            return
        with open("/run/lock/ctr2-midi-bridge.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            print(json.dumps(dispatch(request)))
    except BlockingIOError:
        print(json.dumps({"error": "Another bridge operation is in progress."}))
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        print(json.dumps({"error": str(error)}))


if __name__ == "__main__":
    main()
