"""Run on Linux with python3 tests/test_doom.py. No radio or keyboard required."""
import contextlib
import json
import os
from pathlib import Path
import socket
import sys
import threading
import unittest
from unittest.mock import patch
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "K4-Install"))
import bridge


class DoomPlaybackTest(unittest.TestCase):
    def test_keyboard_to_radio(self):
        profile = json.loads((ROOT / "K4-Install/profile.json").read_bytes())
        profile["keyboard"]["Ctrl+Shift+D"]["cat"] = "@doom"
        active = bridge.decode_profile(profile)
        mapper = bridge.Mapper(active)
        self.assertEqual(mapper.command(0x90, 47, 127), b"@DOOM;")
        self.assertEqual(mapper.command(0x90, 47, 0), b"")
        self.assertEqual(active[1][48], b"@ANTHEM;")
        self.assertEqual(active[3]["Ctrl+Shift+D"]["cat"], "@DOOM;")
        state = bridge.UsbProfile(Path("unused"), active)
        score = list(bridge.doom_steps())
        with wave.open(str(ROOT / "media/K4-DOOM-preview.wav")) as wav:
            self.assertAlmostEqual(sum(t for _, t in score), wav.getnframes() / wav.getframerate(), places=2)
        expected = [cmd for data, _ in score for cmd in data.split(b";") if cmd]
        with contextlib.ExitStack() as stack:
            r, w = os.pipe()
            stack.callback(os.close, r)
            stack.callback(os.close, w)
            stack.enter_context(patch.object(bridge, "keyboards", return_value=[
                dict(id="fixture", name="test keyboard", node="/proc/self/fd/%s" % r)]))
            stack.enter_context(patch.object(bridge, "held_keys", return_value=set()))
            server = stack.enter_context(socket.socket())
            server.bind(("127.0.0.1", 0))
            server.listen()
            server.settimeout(5)
            worker = threading.Thread(target=bridge.run_keyboard, args=(state, server.getsockname()))
            worker.start()
            def finish():
                state.stop.set()
                worker.join(timeout=5)
            stack.callback(finish)
            conn = stack.enter_context(server.accept()[0])
            conn.settimeout(5)
            stream = stack.enter_context(conn.makefile("rb"))
            def recv():
                buf = bytearray()
                while True:
                    c = stream.read(1)
                    self.assertTrue(c, "keyboard disconnected")
                    if c == b";":
                        return bytes(buf)
                    buf.extend(c)
            def press():
                for code, value in ((29,1),(42,1),(32,1),(32,0),(42,0),(29,0)):
                    os.write(w, bridge.EVENT.pack(0, 0, 1, code, value))
            self.assertEqual(recv(), b"FA")
            conn.sendall(b"FA00014200000;")
            # Wait until the worker consumes the initial CAT handshake.
            import time
            time.sleep(0.3)
            press()
            self.assertEqual(recv(), b"TQX")
            conn.sendall(b"TQ1;")
            press()
            self.assertEqual(recv(), b"TQX")
            conn.sendall(b"TQ0;")
            self.assertEqual(recv(), b"SP")
            conn.sendall(b"SP0;")
            self.assertEqual(recv(), b"MD")
            conn.sendall(b"MD2;")
            self.assertEqual(recv(), b"MD3")
            self.assertEqual(recv(), b"MD")
            conn.sendall(b"MD3;")
            self.assertEqual(recv(), b"CW")
            conn.sendall(b"CW54;")
            for command in expected + [b"SP0", b"CW54", b"MD2"]:
                self.assertEqual(recv(), command)
            state.stop.set()
            worker.join(timeout=3)
            self.assertFalse(worker.is_alive())


if __name__ == "__main__":
    unittest.main()
