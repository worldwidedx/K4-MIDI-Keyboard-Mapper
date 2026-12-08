#!/usr/bin/env python3
"""Serve the CTR2-MIDI editor and manage a K4 over SSH."""

import argparse
import base64
import hashlib
import hmac
import ipaddress
import json
import secrets
import shlex
import socket
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import bridge

try:
    import paramiko
except ImportError:
    paramiko = None

BASE = Path(__file__).resolve().parent
ACTIONS = {"status", "read", "send", "install", "uninstall", "enable", "disable"}
MAX_REQUEST = 1024 * 1024


class UnknownHostKey(Exception):
    def __init__(self, fingerprint):
        super().__init__("The K4's SSH host key is unknown.")
        self.fingerprint = fingerprint


def fingerprint_policy(approved):
    class MatchFingerprint(paramiko.MissingHostKeyPolicy):
        def missing_host_key(self, client, hostname, key):
            digest = hashlib.sha256(key.asbytes()).digest()
            actual = "SHA256:" + base64.b64encode(digest).decode("ascii").rstrip("=")
            if not hmac.compare_digest(actual, approved):
                if approved:
                    raise ValueError("The K4's SSH key differs from the confirmed fingerprint.")
                raise UnknownHostKey(actual)
    return MatchFingerprint()


def run_remote(ip, password, approved, data):
    if paramiko is None:
        raise RuntimeError("Install the local SSH dependency with: python -m pip install -r requirements.txt")
    command = "python3 -B -c " + shlex.quote((BASE / "remote_admin.py").read_text(encoding="utf-8"))
    with paramiko.SSHClient() as client:
        known_hosts_files = (Path.home() / ".ssh" / "known_hosts", Path("/etc/ssh/ssh_known_hosts"))
        for filename in known_hosts_files:
            if filename.is_file():
                client.load_system_host_keys(str(filename))
        client.set_missing_host_key_policy(fingerprint_policy(approved))
        try:
            client.connect(ip, username="root", password=password, timeout=8, banner_timeout=8,
                           auth_timeout=8, allow_agent=not password, look_for_keys=not password)
        except paramiko.BadHostKeyException as error:
            raise ValueError("The K4's SSH host key differs from the saved key.") from error
        except paramiko.AuthenticationException as error:
            raise ValueError("The K4 rejected the root password or SSH key.") from error
        stdin, stdout, stderr = client.exec_command(command, timeout=75)
        stdin.write(json.dumps(data))
        stdin.channel.shutdown_write()
        output = stdout.read().decode("utf-8", "replace")
        errors = stderr.read().decode("utf-8", "replace")
        if stdout.channel.recv_exit_status() != 0:
            raise RuntimeError(errors.strip() or "The K4 could not run the management command.")
        try:
            result = json.loads(output)
        except ValueError as error:
            raise RuntimeError("The K4 returned an invalid management response.") from error
        if not isinstance(result, dict):
            raise RuntimeError("The K4 returned an invalid management response.")
        return result


def radio_action(request):
    if not isinstance(request, dict) or request.get("action") not in ACTIONS:
        raise ValueError("Choose a bridge action.")
    action = request["action"]
    try:
        ip = str(ipaddress.ip_address(request.get("ip", "").strip()))
    except (ValueError, AttributeError) as error:
        raise ValueError("Enter the K4's IP address.") from error
    password = request.get("password", "")
    approved = request.get("fingerprint", "")
    if not isinstance(password, str) or not isinstance(approved, str):
        raise ValueError("Invalid radio credentials.")
    data = {"action": action}
    if action in ("send", "install"):
        data["profile"] = request.get("profile")
        bridge.decode_profile(data["profile"])
    if action == "install":
        data["bridge"] = (BASE / "bridge.py").read_text(encoding="utf-8")
        data["unit"] = (BASE / "ctr2-midi-bridge.service").read_text(encoding="utf-8")
    return run_remote(ip, password, approved, data)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def respond(self, status, content, content_type, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        if filename is not None:
            self.send_header("Content-Disposition", 'attachment; filename="{}"'.format(filename))
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; "
                         "style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, status, value):
        self.respond(status, json.dumps(value).encode("utf-8"), "application/json; charset=utf-8")

    def valid_host(self):
        return self.headers.get("Host") == "127.0.0.1:" + str(self.server.server_port)

    def do_GET(self):
        if not self.valid_host() or self.path != "/":
            self.send_json(404, {"error": "Page unavailable."})
            return
        markup = (BASE / "editor.html").read_text(encoding="utf-8")
        token_meta = '<meta name="k4-manager-token" content="{}">'.format(self.server.token)
        self.respond(200, markup.replace("<title>", token_meta + "\n<title>", 1).encode("utf-8"),
                     "text/html; charset=utf-8")

    def do_POST(self):
        if not self.valid_host() or self.path not in ("/api/radio", "/api/cheat-sheet"):
            self.send_json(404, {"error": "Action unavailable."})
            return
        if (self.headers.get("Origin") != self.server.origin or
                not hmac.compare_digest(self.headers.get("X-K4-Token", ""), self.server.token)):
            self.send_json(403, {"error": "Open the editor from the manager window."})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= MAX_REQUEST:
                raise ValueError("Invalid request size.")
            data = json.loads(self.rfile.read(length))
            if self.path == "/api/cheat-sheet":
                if not isinstance(data, dict):
                    raise ValueError("A mapping profile is required.")
                from cheat_sheet import render_pdf
                pdf = render_pdf(data.get("profile"), data.get("paper", "letter"))
                self.respond(200, pdf, "application/pdf", "CTR2-MIDI Cheat Sheet.pdf")
                return
            result = radio_action(data)
            self.send_json(400 if "error" in result else 200, result)
        except UnknownHostKey as error:
            self.send_json(409, {"error": str(error), "fingerprint": error.fingerprint})
        except (OSError, ValueError, RuntimeError, TypeError, socket.timeout) as error:
            self.send_json(400, {"error": str(error) or "The K4 did not respond."})
        except Exception:
            message = ("The PDF could not be generated." if self.path == "/api/cheat-sheet"
                       else "The SSH operation did not complete.")
            self.send_json(502, {"error": message})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0, help="optional local HTTP port")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if paramiko is None:
        parser.exit(2, "Install the local dependency first: python -m pip install -r requirements.txt\n")
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.token = secrets.token_urlsafe(32)
        server.origin = "http://127.0.0.1:" + str(server.server_port)
        print("Open " + server.origin + "  (Ctrl+C stops the manager)", flush=True)
        if not args.no_browser:
            threading.Thread(target=webbrowser.open, args=(server.origin,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
