#!/usr/bin/env python3
"""Route CTR2-MIDI button and encoder events to Elecraft K4 CAT."""

from collections import deque
import select
import struct
import argparse
import json
import logging
import os
import re
import selectors
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path


FORMATS = ("wheelA", "wheelB", "wheelB-r", "sliderA", "sliderB", "button")
PORT_PATTERN = re.compile(r"^\s*\S+\s+(hw:[^\s]+)\s+(.+)$")
RETRY_SECONDS = 3
RELATIVE = re.compile(rb"@(BW|NR|PC|KS|SPAN)([+-]);")
ANTHEM = b"@ANTHEM;"

# Public-domain melody, rounded to the K4's 10 Hz pitch steps.
# Durations are in eighth notes. The opening repeats.
ANTHEM_PITCHES = {
    "D": 29, "F": 37, "G#": 42, "A": 44, "B": 49, "c": 55,
    "d": 59, "e": 66, "f": 74, "g": 78, "a": 88,
}
ANTHEM_OPENING = """
A1.5 F0.5 D2 F2 A2 d4 f1.5 e0.5 d2 F2 G#2 A4 A2
f3 e1 d2 c4 B1 c1 d2 d2 A2 F2 D2
"""
ANTHEM_ENDING = """
f1.5 f0.5 f2 g2 a2 a4 g1.5 f0.5 e2 f2 g2 g4 g2
f3 e1 d2 c4 B1.5 c0.5 d2 F2 G#2 A4 A2
d2 d2 d1 c1 B2 B2 B2 e2 g1 f1 e1 d1 d2 c2 A1.5 A0.5
d3 e1 f1 g1 a4 d1.5 e0.5 f3 g1 e2 d6
"""


def cat_bytes(value, allow_melody=False):
    if not isinstance(value, str):
        raise ValueError("CAT commands must be text")
    if allow_melody and value.upper() in ("@DOOM", "@DOOM;"):
        return b"@DOOM;"
    if allow_melody and value == ANTHEM.decode("ascii"):
        return ANTHEM
    if value and (
        len(value) > 4096
        or not value.endswith(";")
        or any(not 32 <= ord(char) <= 126 for char in value)
        or any(not re.match(r"[#A-Za-z]", command)
               and not RELATIVE.fullmatch((command + ";").encode("ascii"))
               for command in value[:-1].split(";"))
    ):
        raise ValueError("Use printable CAT commands or supported preset adjustments ending in semicolons")
    return value.encode("ascii")


KEY_NAMES = ["F%d" % n for n in range(1, 13)]
F_KEYS = dict(zip(list(range(59, 69)) + [87, 88], KEY_NAMES))
MODIFIERS = {"Ctrl": {29, 97}, "Shift": {42, 54}, "Alt": {56, 100}, "Meta": {125, 126}}
KEY_CODES = {
    **F_KEYS, **dict(zip(range(183, 195), ("F%d" % n for n in range(13, 25)))),
    **dict(zip(range(2, 12), "1234567890")), **dict(zip(range(16, 26), "QWERTYUIOP")),
    **dict(zip(range(30, 39), "ASDFGHJKL")), **dict(zip(range(44, 51), "ZXCVBNM")),
    1: "Escape", 12: "Minus", 13: "Equal", 14: "Backspace", 15: "Tab", 26: "BracketLeft",
    27: "BracketRight", 28: "Enter", 39: "Semicolon", 40: "Quote", 41: "Backquote",
    43: "Backslash", 51: "Comma", 52: "Period", 53: "Slash", 57: "Space",
    102: "Home", 103: "ArrowUp", 104: "PageUp", 105: "ArrowLeft", 106: "ArrowRight",
    107: "End", 108: "ArrowDown", 109: "PageDown", 110: "Insert", 111: "Delete",
    71: "Numpad7", 72: "Numpad8", 73: "Numpad9", 75: "Numpad4", 76: "Numpad5",
    77: "Numpad6", 79: "Numpad1", 80: "Numpad2", 81: "Numpad3", 82: "Numpad0",
    55: "NumpadMultiply", 74: "NumpadSubtract", 78: "NumpadAdd", 83: "NumpadDecimal",
    96: "NumpadEnter", 98: "NumpadDivide",
}
TRACKED_KEYS = set(KEY_CODES).union(*MODIFIERS.values())
KEY_NAMES_BY_CASE = {name.lower(): name for name in KEY_CODES.values()}
ZOOM_MACROS = {"@ZOOM-;": -1, "@ZOOM+;": 1}
EVENT = struct.Struct("<qqHHi")  # struct input_event on the K4's x86-64 Linux

DEFAULT_KEYBOARD = {'F1': {'label': '20 m SSB overview',
        'cat': 'FA00014250000;MD2;#FRZ0;#DSM1;#HDSM1;#WFH050;#HWFH050;#WFC1;#HWFC1;#SPN100000;'},
 'F2': {'label': '20 m FT8 window',
        'cat': 'FA00014074000;MD6;DT0;#FRZ0;#DSM1;#HDSM1;#WFH050;#HWFH050;#SPN12000;'},
 'F3': {'label': '20 m CW window', 'cat': 'FA00014060000;MD3;#FRZ0;#DSM1;#HDSM1;#WFH050;#HWFH050;#SPN10000;'},
 'F4': {'label': '40 m SSB overview',
        'cat': 'FA00007185000;MD1;#FRZ0;#DSM1;#HDSM1;#WFH050;#HWFH050;#SPN100000;'},
 'F5': {'label': 'Zoom in (hold to repeat)', 'cat': '@ZOOM-;'},
 'F6': {'label': 'Zoom out (hold to repeat)', 'cat': '@ZOOM+;'},
 'F7': {'label': 'Spectrum only', 'cat': '#DSM0;#HDSM0;'},
 'F8': {'label': 'Add waterfall', 'cat': '#DSM1;#HDSM1;#WFH050;#HWFH050;'},
 'F9': {'label': 'Gray waterfall', 'cat': '#DSM1;#HDSM1;#WFH050;#HWFH050;#WFC0;#HWFC0;'},
 'F10': {'label': 'Color waterfall', 'cat': '#DSM1;#HDSM1;#WFH050;#HWFH050;#WFC1;#HWFC1;'},
 'F11': {'label': 'Freeze display', 'cat': '#FRZ1;'},
 'F12': {'label': 'Resume display', 'cat': '#FRZ0;'},
 'Ctrl+F1': {'label': 'Previous band', 'cat': 'BN-;'},
 'Ctrl+F2': {'label': 'Next band', 'cat': 'BN+;'},
 'Ctrl+F3': {'label': 'Previous mode', 'cat': 'MD-;'},
 'Ctrl+F4': {'label': 'Next mode', 'cat': 'MD+;'},
 'Ctrl+F5': {'label': 'Center panadapter on VFO A', 'cat': 'FC;'},
 'Ctrl+F6': {'label': 'Toggle tuning rate', 'cat': 'VT/;'},
 'Ctrl+F7': {'label': 'Toggle noise blanker', 'cat': 'NB/;'},
 'Ctrl+F8': {'label': 'Toggle noise reduction', 'cat': 'SW62;'},
 'Ctrl+F9': {'label': 'Toggle RIT', 'cat': 'RT/;'},
 'Ctrl+F10': {'label': 'Clear RIT/XIT offset', 'cat': 'RC;'},
 'Ctrl+F11': {'label': 'Toggle split', 'cat': 'FT/;'},
 'Ctrl+F12': {'label': 'Swap VFO A/B frequencies', 'cat': 'AB2;'},
 'Ctrl+Shift+D': {'label': "At Doom's Gate", 'cat': '@DOOM;'},
 'Ctrl+P': {'label': 'Toggle transmit / receive (PTT)', 'cat': 'SW30;'}}


def canonical_shortcut(text):
    if not isinstance(text, str):
        raise ValueError("Enter a keyboard shortcut")
    parts = [part.strip().lower() for part in re.split(r"[+-]", text)]
    modifiers, key = parts[:-1], KEY_NAMES_BY_CASE.get(parts[-1])
    ordered = [name for name in MODIFIERS if name.lower() in modifiers]
    if key is None or len(ordered) != len(modifiers):
        raise ValueError("Invalid keyboard shortcut: " + text)
    return "+".join(ordered + [key])


def validate_keyboard(profile):
    if not isinstance(profile, dict):
        raise ValueError("Expected a keyboard mapping object")
    normalized = {}
    for shortcut, row in profile.items():
        key = canonical_shortcut(shortcut)
        if key in normalized:
            raise ValueError("Duplicate keyboard shortcut: " + key)
        normalized[key] = row
        if not isinstance(row, dict):
            raise ValueError("%s needs a label and a CAT macro." % key)
        label, cat = row.get("label"), row.get("cat")
        if not isinstance(label, str) or len(label) > 80 or any(ord(c) < 32 for c in label):
            raise ValueError("%s needs a single-line label of up to 80 characters." % key)
        if not isinstance(cat, str) or len(cat) > 4096 or not re.fullmatch(r"[ -~]*", cat):
            raise ValueError("%s needs printable ASCII CAT text." % key)
        if cat.upper() in ("@DOOM", "@DOOM;"):
            normalized[key] = dict(row, cat="@DOOM;")
        elif cat and cat not in ZOOM_MACROS and (not cat.endswith(";") or any(
                not re.match(r"[A-Za-z#]", part) for part in cat[:-1].split(";"))):
            raise ValueError("%s needs complete CAT commands, each ending in a semicolon." % key)
    return normalized


def keyboards(sys_input=Path("/sys/class/input"), dev_input=Path("/dev/input")):
    found = []
    for event in sorted(sys_input.glob("event*")):
        device = event / "device"
        try:
            if int((device / "id/bustype").read_text().strip(), 16) != 3:  # BUS_USB
                continue
            bits = 0
            for word in (device / "capabilities/key").read_text().split():
                bits = (bits << 64) | int(word, 16)
            if not (all(bits & (1 << code) for code in F_KEYS) or
                    all(bits & (1 << code) for code in (2, 16, 28, 30, 44, 57))):
                continue
            name = (device / "name").read_text(encoding="utf-8", errors="replace").strip()
            physical = (device / "phys").read_text().strip() if (device / "phys").exists() else ""
            if not physical:
                # A USB interface directory survives renumbering of the HID and input devices.
                path = device.resolve()
                interface = next((p for p in path.parents if re.fullmatch(r"\d+-[\d.]+:\d+\.\d+", p.name)), path)
                physical = str(interface)
            found.append({"id": name + "|" + physical, "name": name,
                          "location": physical, "node": str(dev_input / event.name)})
        except (OSError, ValueError):
            continue  # A device may disappear during enumeration.
    return found


def choose(devices, wanted):
    matches = [d for d in devices if not wanted or d["id"] == wanted]
    if len(matches) == 1:
        return matches[0], ""
    if len(matches) > 1:
        return None, "Multiple USB keyboards match. Select one in the editor."
    return None, "Waiting for the selected USB keyboard." if wanted else "Waiting for a USB keyboard."


def held_keys(fd):
    import fcntl
    bitmap = bytearray(96)
    # EVIOCGKEY(96), Linux x86-64. Read current state when attaching or recovering.
    fcntl.ioctl(fd, 0x80000000 | (len(bitmap) << 16) | (ord("E") << 8) | 0x18, bitmap, True)
    return {code for code in TRACKED_KEYS if bitmap[code // 8] & (1 << (code % 8))}


class FunctionKeys:
    def __init__(self, pressed):
        self.pressed = set(pressed)
        self.dropped = False

    def binding(self, code):
        if self.dropped:
            return None
        modifiers = [name for name, codes in MODIFIERS.items() if self.pressed & codes]
        return "+".join(modifiers + [KEY_CODES[code]])

    def holding(self, code, key):
        return code in self.pressed and self.binding(code) == key

    def feed(self, data, snapshot):
        for _, _, kind, code, value in EVENT.iter_unpack(data):
            if kind == 0 and code == 3:  # SYN_DROPPED
                self.dropped = True
            elif self.dropped:
                if kind == 0 and code == 0:  # SYN_REPORT
                    self.pressed = snapshot()
                    self.dropped = False
            elif kind == 1 and code in TRACKED_KEYS:
                if value == 0:
                    self.pressed.discard(code)
                elif value == 1 and code not in self.pressed:
                    self.pressed.add(code)
                    if code in KEY_CODES:
                        key = self.binding(code)
                        if key:
                            yield code, key


class Cat:
    def __init__(self):
        self.sock = None
        self.ready = False
        self.buffer = b""
        self.deadline = 0
        self.zoom_steps = deque(maxlen=64)
        self.span_deadline = None
        self.span_direction = None

    def request_span(self, now):
        if self.zoom_steps and self.span_deadline is None:
            self.sock.sendall(b"#SPN;")
            self.span_direction = self.zoom_steps.popleft()
            self.span_deadline = now + 0.75

    def cancel_zoom(self):
        self.zoom_steps.clear()
        self.span_direction = None

    def apply_span(self, span):
        self.span_deadline = None
        direction, self.span_direction = self.span_direction, None
        if direction is None:
            return
        target = max(6000, min(368000, round(span * (2.0 if direction > 0 else 0.5))))
        if target != span:
            self.sock.sendall(b"#SPN%d;" % target)

    def connect(self, address):
        self.sock = socket.create_connection(address, timeout=0.75)
        self.sock.settimeout(0.75)
        self.sock.sendall(b"FA;")
        self.deadline = time.monotonic() + 2

    def receive(self):
        data = self.sock.recv(4096)
        if not data:
            raise ConnectionError("CAT disconnected")
        self.buffer += data
        frames = self.buffer.split(b";")
        self.buffer = frames.pop()
        if len(self.buffer) > 8192:
            raise ConnectionError("Unframed CAT reply")
        errors = []
        for frame in frames:
            frame = frame.strip()
            if re.fullmatch(rb"FA[0-9]+", frame):
                self.ready = True
            if self.span_deadline is not None and re.fullmatch(rb"#SPN[0-9]{4,6}", frame):
                self.apply_span(int(frame[4:]))
            if frame.endswith(b"?"):
                errors.append(frame.decode("ascii", "replace") + ";")
        return errors

    def close(self):
        if self.sock is not None:
            self.sock.close()
        self.sock = None
        self.ready = False
        self.buffer = b""
        self.cancel_zoom()
        self.span_deadline = None


def run_keyboard(profiles, address):
    wanted = None
    profile = None
    cat = Cat()
    fd, keys = None, None
    name, reason, last = "", "Looking for a USB keyboard.", ""
    next_probe = 0.0
    previous = None
    zoom_hold = None
    melody = None
    try:
        while not profiles.stop.is_set():
            current = profiles.current
            if profile is not current[3]:
                profile = current[3]
                zoom_hold = None
                cat.cancel_zoom()
            selected = current[4]
            if selected != wanted:
                if fd is not None:
                    os.close(fd)
                fd, zoom_hold, wanted = None, None, selected
                next_probe = 0
            now = time.monotonic()
            if now >= next_probe:
                next_probe = now + 1
                if fd is None:
                    devices = keyboards()
                    dev, reason = choose(devices, wanted)
                    if dev is None and len(devices) > 1:
                        reason += ' IDs: ' + ', '.join(d['id'] for d in devices)
                    if dev:
                        try:
                            fd = os.open(dev["node"], os.O_RDONLY | os.O_NONBLOCK)
                            keys = FunctionKeys(held_keys(fd))
                            name = dev["name"]
                        except OSError as error:
                            if fd is not None:
                                os.close(fd)
                            fd, name, reason = None, "", "Keyboard unavailable: " + str(error)
                if cat.sock is None:
                    try:
                        cat.connect(address)
                    except OSError:
                        cat.close()
                elif not cat.ready and now >= cat.deadline:
                    cat.close()

            message = reason if fd is None else ("Ready" if cat.ready else "Waiting for K4 CAT")
            state = {"state": message, "keyboard": name, "last": last}
            if state != previous:
                logging.info("Keyboard: %s %s %s", message, name, last)
                previous = state

            readers = [x for x in (fd, cat.sock) if x is not None]
            if not readers:
                time.sleep(0.25)
                continue
            timeout = min(0.25, max(0, zoom_hold[3] - now)) if zoom_hold else 0.25
            if melody and melody.deadline is not None:
                timeout = min(timeout, melody.timeout())
            readable = select.select(readers, [], [], timeout)[0]
            # Events which arrived before the initial CAT handshake are discarded.
            was_ready = cat.ready
            if cat.sock in readable:
                try:
                    for error in cat.receive():
                        last = "K4 rejected " + error
                except OSError:
                    cat.close()
            if fd is not None and fd in readable:
                try:
                    data = os.read(fd, EVENT.size * 64)
                    if not data:
                        raise OSError("Keyboard disconnected")
                    for code, key in keys.feed(data, lambda: held_keys(fd)):
                        binding = profile.get(key)
                        if not (was_ready and cat.ready and binding and binding["cat"]):
                            continue
                        try:
                            if melody and binding["cat"] != "@DOOM;":
                                melody.stop()
                            direction = ZOOM_MACROS.get(binding["cat"])
                            if binding["cat"] == "@DOOM;":
                                zoom_hold = None
                                cat.cancel_zoom()
                                if melody is None:
                                    melody = SidetonePlayback(cat.sock, doom_steps, "DOOM")
                                melody.toggle()
                            elif direction:
                                cat.zoom_steps.append(direction)
                                zoom_hold = (code, key, direction, time.monotonic() + 0.35)
                            else:
                                zoom_hold = None
                                cat.cancel_zoom()
                                cat.sock.sendall(binding["cat"].encode("ascii"))
                            last = key + "  " + binding["label"]
                        except OSError:
                            cat.close()
                            last = key + "  CAT disconnected"
                except OSError:
                    os.close(fd)
                    fd, name, reason = None, "", "Keyboard disconnected. Waiting for it to reconnect."
            now = time.monotonic()
            if zoom_hold:
                code, key, direction, repeat_at = zoom_hold
                if fd is None or not cat.ready or not keys.holding(code, key):
                    zoom_hold = None
                elif now >= repeat_at:
                    if cat.span_deadline is None and not cat.zoom_steps:
                        cat.zoom_steps.append(direction)
                    zoom_hold = (code, key, direction, now + 0.15)
            if cat.ready:
                try:
                    if melody:
                        melody.advance()
                    if cat.span_deadline is not None and now >= cat.span_deadline:
                        zoom_hold = None
                        raise TimeoutError("no panadapter span reply")
                    cat.request_span(now)
                except OSError as error:
                    cat.close()
                    last = "Zoom: " + str(error)
            if melody and (cat.sock is not melody.cat or melody.deadline is None):
                melody.stop()
                melody = None
    finally:
        if melody:
            melody.stop()
        if fd is not None:
            os.close(fd)
        cat.close()


def load_profile(path):
    return decode_profile(json.loads(path.read_text(encoding="utf-8-sig")))


def decode_profile(profile):
    if not isinstance(profile, dict) or type(profile.get("version")) is not int or profile["version"] != 1:
        raise ValueError("Expected a version 1 CTR2-MIDI profile")
    mode = profile.get("button_mode")
    if mode not in ("normal", "extended"):
        raise ValueError("button_mode must be normal or extended")
    buttons = profile.get("buttons")
    knobs = profile.get("knobs")
    if not isinstance(buttons, dict) or not isinstance(knobs, dict):
        raise ValueError("Expected buttons and knobs objects")
    allowed_notes = range(1, 49) if mode == "extended" else (*range(1, 7), *range(11, 17))
    if set(buttons) - {str(note) for note in allowed_notes}:
        raise ValueError("Profile contains button notes outside the selected button mode")
    if set(knobs) - {str(cc) for cc in range(100, 108)}:
        raise ValueError("Knob CC numbers must be 100–107")
    decoded_buttons = {int(note): cat_bytes(command, allow_melody=True)
                       for note, command in buttons.items()}
    decoded_knobs = {}
    for cc, binding in knobs.items():
        if not isinstance(binding, dict) or binding.get("format") not in FORMATS:
            raise ValueError("Invalid knob format at CC " + cc)
        decoded_knobs[int(cc)] = (
            binding["format"], cat_bytes(binding.get("ccw", "")), cat_bytes(binding.get("cw", "")),
        )
    keyboard = validate_keyboard(profile.get("keyboard", DEFAULT_KEYBOARD))
    device = profile.get("keyboard_device", "")
    if not isinstance(device, str) or len(device) > 512:
        raise ValueError("Invalid keyboard device ID")
    return mode, decoded_buttons, decoded_knobs, keyboard, device


class MidiDecoder:
    def __init__(self):
        self.status = None
        self.data = []

    def feed(self, data):
        for byte in data:
            if byte >= 0xF8:
                continue
            if byte >= 0x80:
                self.status = byte if byte in (0x90, 0xB0) else None
                self.data.clear()
            elif self.status is not None:
                self.data.append(byte)
                if len(self.data) == 2:
                    yield (self.status, *self.data)
                    self.data.clear()


class Mapper:
    def __init__(self, profile):
        mode, self.buttons, self.knobs = profile[:3]
        self.knob_note_base = 60 if mode == "extended" else 40
        self.positions = {}

    def command(self, status, number, value):
        if status == 0x90:
            if not value:
                return b""
            offset = number - self.knob_note_base
            if not 0 <= offset < 16:
                return self.buttons.get(number, b"")
            binding = self.knobs.get(100 + offset // 2)
            return binding[1 + offset % 2] if binding and binding[0] == "button" else b""

        if number not in self.knobs:
            return b""
        output_format, down, up = self.knobs[number]
        if output_format == "wheelA":
            steps = value - 64
        elif output_format in ("sliderA", "sliderB"):
            steps = self.slider_step(number, value)
        elif output_format in ("wheelB", "wheelB-r") and value in (1, 126):
            steps = 1 if value == 1 else -1
            if output_format == "wheelB-r":
                steps = -steps
        else:
            return b""
        return (up if steps > 0 else down) * abs(steps)

    def slider_step(self, number, value):
        previous = self.positions.get(number)
        self.positions[number] = value
        if previous is None:
            return 0
        if (previous >= 120 and value <= 7) or previous == value == 127:
            return 1
        if (previous <= 7 and value >= 120) or previous == value == 0:
            return -1
        return (value > previous) - (value < previous)


def discover_port(output, name):
    ports = set()
    for line in output.splitlines():
        match = PORT_PATTERN.match(line)
        if match and name.casefold() in match[2].casefold() and "I" in line.split()[0]:
            ports.add(match[1])
    if len(ports) != 1:
        raise RuntimeError("Expected one MIDI input matching {!r}, found {}".format(name, len(ports)))
    return ports.pop()


def query_cat(connection, command, response):
    connection.sendall(command)
    deadline = time.monotonic() + 3
    reply = b""
    try:
        while len(reply) < 4096 and time.monotonic() < deadline:
            connection.settimeout(max(0.01, deadline - time.monotonic()))
            chunk = connection.recv(1024)
            if not chunk:
                raise ConnectionError("The CAT connection closed")
            reply += chunk
            match = re.search(rb"(?:^|;)" + response + rb";", reply)
            if match:
                return match.groups()
    except socket.timeout:
        pass
    finally:
        connection.settimeout(3)
    raise ValueError("K4 did not return a valid reply to " + command.decode("ascii"))


def wait_for_cat(connection):
    try:
        query_cat(connection, b"FA;", rb"FA[0-9]+")
    except ValueError as error:
        raise RuntimeError(str(error)) from error


def bound(value, low, high):
    return max(low, min(value, high))


def relative_command(cat, control, direction):
    if control == b"NR":
        value, state = query_cat(cat, b"NRS;", rb"NRS([0-9]{2})([012])")
        if state == b"1":
            return b"NRS%02d%s;" % (bound(int(value) + direction, 0, 20), state)
        value, state = query_cat(cat, b"NR;", rb"NR([0-9]{2})([012])")
        return b"NR%02d%s;" % (bound(int(value) + direction, 0, 10), state)
    if control == b"PC":
        count, band = query_cat(cat, b"PCX;", rb"PC([0-9]{3})([LHX])")
        count = int(count)
        if band == b"X":
            return b"PC%03dX;" % bound(count + direction, 1, 100)
        tenths = count * 10 if band == b"H" else count
        tenths = bound(tenths + direction * (1 if tenths <= 100 else 10), 1, 1100)
        if tenths > 100:
            return b"PC%03dH;" % ((tenths + 9) // 10)
        return b"PC%03dL;" % tenths
    if control == b"SPAN":
        current, = query_cat(cat, b"#SPN;", rb"#SPN([0-9]{4,6})")
        current = int(current)
        coarse = current >= 144000 if direction > 0 else current > 140000
        step = 4000 if coarse else 1000
        return b"#SPN%d;" % bound(current + direction * step, 6000, 368000)
    if control == b"KS":
        current, = query_cat(cat, b"KS;", rb"KS([0-9]{3})")
        return b"KS%03d;" % bound(int(current) + direction, 8, 40)
    current, = query_cat(cat, b"BW;", rb"BW([0-9]{4})")
    mode, = query_cat(cat, b"MD;", rb"MD([0-9])")
    low, high = 5, 500
    if mode in (b"6", b"9"):
        submode, = query_cat(cat, b"DT;", rb"DT([0-9])")
        if submode == b"2":
            low, high = 15, 80
        elif submode == b"3":
            high = 20
    return b"BW%04d;" % bound(int(current) + direction, low, high)


def send_mapping(cat, command):
    if b";@" not in command and not command.startswith(b"@"):
        cat.sendall(command)
        return
    for part in command[:-1].split(b";"):
        part += b";"
        adjustment = RELATIVE.fullmatch(part)
        if adjustment:
            control, sign = adjustment.groups()
            try:
                part = relative_command(cat, control, 1 if sign == b"+" else -1)
            except ValueError as error:
                logging.warning("%s. Adjustment skipped.", error)
                continue
        cat.sendall(part)


def anthem_steps():
    eighth_note = 30.0 / 112
    for note, beats in re.findall(r"([A-Za-z#]+)([0-9.]+)", ANTHEM_OPENING * 2 + ANTHEM_ENDING):
        duration = eighth_note * float(beats)
        gap = min(0.035, duration * 0.2)
        yield b"CW%02d;SP1;" % ANTHEM_PITCHES[note], duration - gap
        yield b"SP0;", gap


def doom_steps():
    # Same transposition, tempo, rests and gate lengths as the 9.21 s WAV.
    tick = 60 / 105 / 4
    phrase = [0, 0, 12, 0, 0, 10, 0, 0, 8, 0, 0, 6, 0, 0, 7, 8]
    notes = phrase + phrase[:12] + [None] * 4 + phrase + phrase[:12] + [0]
    yield b"", 0.07
    for i, semitones in enumerate(notes):
        if semitones is None:
            yield b"", tick
            continue
        pitch = round(329.6276 * 2 ** (semitones / 12) / 10)
        duration = tick * (4 if i == len(notes) - 1 else 1)
        gap = 0.032 if semitones == 0 else 0.018
        yield b"CW%02d;SP1;" % pitch, duration - gap
        yield b"SP0;", gap


class SidetonePlayback:
    # Both input loops share the radio's one spot tone and pitch setting.
    lock = threading.Lock()

    def __init__(self, cat, score, name):
        self.cat = cat
        self.score = score
        self.name = name
        self.owns_tone = False
        self.original_spot = None
        self.original_mode = None
        self.original_pitch = None
        self.steps = None
        self.deadline = None

    def toggle(self):
        if self.deadline is not None:
            self.stop()
            return
        if not self.lock.acquire(blocking=False):
            return
        self.owns_tone = True
        try:
            tx, = query_cat(self.cat, b"TQX;", rb"TQ([01])")
            if tx != b"0":
                logging.info("%s skipped while the K4 is transmitting.", self.name)
                self.stop()
                return
            self.original_spot, = query_cat(self.cat, b"SP;", rb"(SP[01])")
            mode, = query_cat(self.cat, b"MD;", rb"MD([1-7]|9)")
            if mode != b"3":
                self.original_mode = mode
                self.cat.sendall(b"MD3;")
                selected, = query_cat(self.cat, b"MD;", rb"MD([1-7]|9)")
                if selected != b"3":
                    raise ValueError("The K4 did not switch to CW")
            self.original_pitch, = query_cat(self.cat, b"CW;", rb"(CW[0-9]{2})")
        except (OSError, ValueError) as error:
            self.stop()
            logging.warning("%s skipped: %s", self.name, error)
            return
        self.steps = self.score()
        self.deadline = time.monotonic()
        logging.info("%s playback started.", self.name)

    def stop(self):
        mode, pitch = self.original_mode, self.original_pitch
        self.original_mode = self.original_pitch = self.steps = self.deadline = None
        cleanup = b""
        if pitch is not None:
            cleanup += b"SP0;" + pitch + b";"
        if mode is not None:
            cleanup += b"MD" + mode + b";"
        if self.original_spot == b"SP1" and pitch is not None:
            cleanup += b"SP1;"
        self.original_spot = None
        if cleanup:
            try:
                self.cat.sendall(cleanup)
                if pitch is not None:
                    logging.info("%s playback ended. CW pitch and mode restored.", self.name)
            except OSError:
                logging.warning("CAT disconnected before playback settings could be restored.")
        if self.owns_tone:
            self.owns_tone = False
            self.lock.release()

    def timeout(self):
        if self.deadline is not None:
            return max(0, self.deadline - time.monotonic())
        return None

    def advance(self):
        if self.deadline is None or time.monotonic() < self.deadline:
            return
        step = next(self.steps, None)
        if step is None:
            self.stop()
            return
        command, duration = step
        if command:
            self.cat.sendall(command)
        self.deadline = time.monotonic() + duration


FRONT_PARTITION = Path("/dev/disk/by-path/pci-0000:00:15.0-usb-0:3.1:1.0-scsi-0:0:0:0-part1")
MAX_PROFILE_BYTES = 65536


def replace_profile_file(path, data):
    with tempfile.NamedTemporaryFile(dir=str(path.parent), delete=False) as staged:
        try:
            staged.write(data)
            staged.flush()
            os.fchmod(staged.fileno(), 0o600)
            os.fsync(staged.fileno())
            staged.close()
            os.replace(staged.name, path)
        finally:
            if os.path.exists(staged.name):
                os.unlink(staged.name)


def read_usb_profile(device):
    # The system automount provides a read-only view of this exact partition.
    folder = Path("/run/k4mapperusb")
    if not folder.is_dir():
        return None
    try:
        with (folder / "K4-MIDI" / "profile.json").open("rb") as source:
            if os.fstat(source.fileno()).st_dev != device.stat().st_rdev:
                raise ValueError("USB mount does not match the front-port partition")
            data = source.read(MAX_PROFILE_BYTES + 1)
    except FileNotFoundError:
        return None
    if len(data) > MAX_PROFILE_BYTES:
        raise ValueError("USB profile exceeds 64 KiB")
    return data


class UsbProfile:
    def __init__(self, path, current):
        self.path = path
        self.current = current
        self.stop = threading.Event()

    def apply(self, data):
        import fcntl
        incoming = json.loads(data.decode("utf-8-sig"))
        candidate = decode_profile(incoming)
        with open(self.path.parent / ".profile.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            old = self.path.read_bytes()
            saved = json.loads(old.decode("utf-8-sig"))
            missing = {key: saved[key] for key in ("keyboard", "keyboard_device")
                       if key in saved and key not in incoming}
            if missing:
                incoming.update(missing)
                candidate = decode_profile(incoming)
                data = (json.dumps(incoming, indent=2) + "\n").encode("ascii")
            if old == data:
                return
            replace_profile_file(self.path.with_suffix(".previous.json"), old)
            replace_profile_file(self.path, data)
            self.current = candidate
            logging.info("Applied front USB MIDI profile")

    def watch(self):
        seen = None
        while not self.stop.is_set():
            insertion = None
            try:
                key = FRONT_PARTITION.lstat()
                insertion = (key.st_ino, key.st_ctime_ns)
                if insertion != seen:
                    data = read_usb_profile(FRONT_PARTITION)
                    if data is not None:
                        self.apply(data)
                    seen = insertion
            except FileNotFoundError:
                seen = None
            except BlockingIOError:
                pass  # Retry after an active mapper management operation.
            except (OSError, ValueError, TypeError, RecursionError, subprocess.SubprocessError) as error:
                seen = insertion
                logging.warning("USB MIDI import skipped: %s", error)
            self.stop.wait(1)


def relay(midi, cat, profiles):
    active = profiles.current
    mapper = Mapper(active)
    decoder = MidiDecoder()
    melodies = {ANTHEM: (anthem_steps, "Anthem"), b"@DOOM;": (doom_steps, "DOOM")}
    playback = SidetonePlayback(cat, anthem_steps, "Anthem")
    with selectors.DefaultSelector() as events:
        events.register(midi.stdout, selectors.EVENT_READ, "midi")
        events.register(cat, selectors.EVENT_READ, "cat")
        try:
            while True:
                ready = events.select(playback.timeout())
                # Drain a ready CAT socket before a MIDI action can query it.
                for key, _ in sorted(ready, key=lambda event: event[0].data):
                    if key.data == "cat":
                        if not cat.recv(4096):
                            raise RuntimeError("The CAT connection closed")
                        continue
                    midi_data = os.read(midi.stdout.fileno(), 4096)
                    if not midi_data:
                        raise RuntimeError("The MIDI device closed")
                    updated = profiles.current
                    if updated is not active:
                        active = updated
                        mapper = Mapper(active)
                    for event in decoder.feed(midi_data):
                        command = mapper.command(*event)
                        if command in melodies:
                            score, name = melodies[command]
                            if playback.score is not score:
                                playback.stop()
                                playback.score, playback.name = score, name
                            playback.toggle()
                        elif command:
                            playback.stop()
                            send_mapping(cat, command)
                playback.advance()
        finally:
            playback.stop()


def run(profiles, options):
    amidi = shutil.which("amidi")
    if amidi is None:
        raise ValueError("amidi is required")
    last_error = None
    while True:
        try:
            ports = subprocess.run(
                [amidi, "-l"], check=True, stdout=subprocess.PIPE,
                universal_newlines=True, timeout=5,
            ).stdout
            port = discover_port(ports, options.device)
            with socket.create_connection((options.host, options.cat_port), timeout=3) as cat:
                wait_for_cat(cat)
                midi = subprocess.Popen(
                    [amidi, "-p", port, "-r", "/dev/stdout"], stdout=subprocess.PIPE,
                )
                try:
                    logging.info("Listening on %s. CAT connected at %s:%s",
                                 port, options.host, options.cat_port)
                    last_error = None
                    relay(midi, cat, profiles)
                finally:
                    midi.terminate()
                    try:
                        midi.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        midi.kill()
                        midi.wait()
                    midi.stdout.close()
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            message = str(error)
            if message != last_error:
                logging.warning("%s. Retrying in %s seconds.", message, RETRY_SECONDS)
                last_error = message
            time.sleep(RETRY_SECONDS)


def stop_service(_signum, _frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    parser.add_argument("--check", action="store_true", help="validate the profile and exit")
    parser.add_argument("--device", default="XIAO_ESP32S3", help="ALSA MIDI device name substring")
    parser.add_argument("--host", default="127.0.0.1", help="K4 CAT address")
    parser.add_argument("--cat-port", default=9200, type=int)
    options = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        profile = load_profile(options.profile)
        if options.check:
            print("Profile is valid.")
        else:
            signal.signal(signal.SIGTERM, stop_service)
            profiles = UsbProfile(options.profile, profile)
            watcher = threading.Thread(target=profiles.watch, daemon=True)
            keyboard = threading.Thread(target=run_keyboard, args=(profiles, (options.host, options.cat_port)), daemon=True)
            keyboard.start()
            watcher.start()
            try:
                run(profiles, options)
            finally:
                profiles.stop.set()
                watcher.join()
                keyboard.join()
    except (OSError, ValueError) as error:
        parser.exit(2, "Bridge error: {}\n".format(error))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
