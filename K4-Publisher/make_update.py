"""Pair a new installation or prepare a signed front-USB mapper release."""
import argparse
import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def publish(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=str(path.parent), delete=False) as temp:
        name = temp.name
        try:
            temp.write(data)
            temp.close()
            os.replace(name, path)
        finally:
            if os.path.exists(name):
                os.unlink(name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="mode", required=True)
    sub = subs.add_parser("pair", help="Place the public key beside install.sh")
    sub.add_argument("key", type=Path, help="Private PEM path on your computer")
    sub = subs.add_parser("build", help="Build K4-MIDI/update.json")
    sub.add_argument("key", type=Path)
    sub.add_argument("revision", type=int)
    sub.add_argument("destination", type=Path, help="USB root or staging directory")
    args = parser.parse_args()
    key = args.key.resolve()
    if key == HERE or HERE in key.parents:
        parser.error("Keep your private key outside the installer directory.")
    public = HERE / "update-public.pem"
    if args.mode == "pair" and not key.exists():
        if public.exists():
            parser.error("Already paired. Supply the original key.")
        # Exclusive creation also avoids overwriting an existing private key.
        with key.open("xb") as output:
            if os.name == "posix":
                os.fchmod(output.fileno(), 0o600)
            try:
                subprocess.run(["openssl","genpkey","-algorithm","RSA","-pkeyopt",
                                "rsa_keygen_bits:3072"],stdout=output,check=True)
            except BaseException:
                output.close()
                key.unlink()
                raise
    pem = subprocess.check_output(["openssl","pkey","-in",str(key),"-pubout"])
    if public.exists() and public.read_bytes().splitlines() != pem.splitlines():
        parser.error("Key differs from this installer's paired key.")
    if args.mode == "pair":
        publish(public, pem)
        print("Paired installer. Keep the private key on your computer.")
        return
    if not 2 <= args.revision <= 2147483647:
        parser.error("Choose a revision between 2 and 2147483647.")
    if args.destination.resolve() in key.parents:
        parser.error("Keep the private key off the update media.")
    fields = {name:(HERE / name).read_text(encoding="utf-8") for name in ("bridge.py","k4-mapper.service")}
    body = json.dumps(dict(revision=args.revision, **fields)).encode()
    sig = subprocess.run(["openssl","dgst","-sha256","-sign",str(key)], input=body,
                         stdout=subprocess.PIPE,check=True).stdout
    package = json.dumps({"release":base64.b64encode(body).decode(),
                          "signature":base64.b64encode(sig).decode()}).encode()
    if len(package) > 2 * 1024 * 1024:
        parser.error("Update exceeds the radio's 2 MiB limit.")
    dest = args.destination / "K4-MIDI/update.json"
    publish(dest, package)
    print(dest)


if __name__ == "__main__":
    main()
