"""Select the attached controller and keyboard at the SystemRescue console."""
import os
from pathlib import Path
import subprocess
import sys

from devices import identify_device
from bridge import keyboards


def choose(kind, pattern):
    while True:
        choices = []
        keyboards_by_node = {d["node"]: d for d in keyboards()} if kind == "keyboard" else {}
        for path in sorted(Path("/dev").glob(pattern)):
            if kind == "keyboard" and str(path) not in keyboards_by_node:
                continue
            try:
                identify_device(str(path), kind)
                props = subprocess.check_output(
                    ["udevadm", "info", "-q", "property", "-n", str(path)], text=True)
            except (OSError, ValueError, subprocess.SubprocessError):
                continue
            properties = dict(line.split("=", 1) for line in props.splitlines() if "=" in line)
            choices.append(path)
            model = properties.get("ID_MODEL_FROM_DATABASE") or properties.get("ID_MODEL") or path.name
            if kind == "keyboard":
                model = keyboards_by_node[str(path)]["name"]
            print("  %d. %s (%s)" % (len(choices), model.replace("_", " "), path))
        print("  R. Scan again     S. Skip this device     Q. Quit")
        answer = input("Choose your USB %s: " % kind).strip().lower()
        if answer == "q":
            sys.exit("Cancelled.")
        if answer == "s":
            return []
        if answer.isdecimal() and 1 <= int(answer) <= len(choices):
            return ["--" + kind, str(choices[int(answer) - 1])]
        if answer != "r":
            print("Enter a listed number, R, S, or Q.")


if __name__ == "__main__":
    print("K4 MIDI and keyboard mapper installation")
    print("Connect the MIDI controller and keyboard to their intended ports.")
    options = choose("midi", "snd/midiC*D*") + choose("keyboard", "input/event*")
    os.execvp("bash", ["bash", "install.sh"] + options + sys.argv[1:])
