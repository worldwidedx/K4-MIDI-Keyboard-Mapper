import ast
import shlex
from pathlib import Path

bundle = Path(__file__).resolve().parent.parent
output = bundle / "dist"
output.mkdir(exist_ok=True)
bridge = (bundle / "bridge.py").read_text(encoding="utf-8")
profile = (bundle / "profile.json").read_text(encoding="utf-8")
test_runner = r'''
import logging
import socket
import sys
from pathlib import Path

import bridge


def tx_test(cat):
    state, = bridge.query_cat(cat, b"TS;", rb"TS([01])")
    return state == b"1"


send_mapping = bridge.send_mapping
transmit_button_used = False


def send_in_test(cat, command):
    global transmit_button_used
    if any(part in (b"SW30", b"SW16") for part in command.split(b";")):
        try:
            in_test = tx_test(cat)
        except ValueError as error:
            logging.warning("%s. TX-related button ignored.", error)
            return
        if not in_test:
            logging.warning("TX Test is off. TX-related button ignored.")
            return
        transmit_button_used = True
    send_mapping(cat, command)


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    address = ("127.0.0.1", 9200)
    try:
        with socket.create_connection(address, timeout=3) as cat:
            if not tx_test(cat):
                raise SystemExit("TX Test is off. Hold the K4 TEST switch and run this again.")
    except (OSError, ValueError) as error:
        raise SystemExit("Could not verify TX Test: {}".format(error))
    bridge.send_mapping = send_in_test
    print("TX Test verified. Turn the Home knob, then tap Button 3 twice. Ctrl+C stops.", flush=True)
    try:
        bridge.main()
    finally:
        if transmit_button_used:
            try:
                with socket.create_connection(address, timeout=2) as cat:
                    if tx_test(cat) and bridge.query_cat(cat, b"TQX;", rb"TQ([01])") == (b"1",):
                        cat.sendall(b"RX;")
            except (OSError, ValueError):
                print("Could not verify receive state. Check the K4 display.", file=sys.stderr)


if __name__ == "__main__":
    main()
'''.lstrip()
script = """(
  test_dir=$(mktemp -d /tmp/ctr2-test.XXXXXX) || exit 1
  trap 'rm -f "$test_dir/bridge.py" "$test_dir/profile.json" "$test_dir/test_run.py"; rmdir "$test_dir"' EXIT
"""
for name, content, marker in (
    ("bridge.py", bridge, "CTR2_BRIDGE"),
    ("profile.json", profile, "CTR2_PROFILE"),
    ("test_run.py", test_runner, "CTR2_RUN"),
):
    assert marker not in content.splitlines()
    script += '  cat > "$test_dir/' + name + '" <<\'' + marker + "'\n"
    script += content.rstrip("\n") + "\n" + marker + "\n"
script += '  python3 -B -u "$test_dir/test_run.py" "$test_dir/profile.json"\n)\n'
ast.parse(bridge)
ast.parse(test_runner)
assert shlex.split(script.splitlines()[-2].strip())[0] == "python3"
(output / "K4 foreground test.txt").write_bytes(script.encode("utf-8"))
