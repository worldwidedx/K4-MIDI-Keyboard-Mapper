import base64
import hashlib
import io
import textwrap
from pathlib import Path
from shutil import copyfile
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT
OUTPUT = ROOT / "dist"
OUTPUT.mkdir(exist_ok=True)
FILES = [
    "editor.html", "manager.py", "remote_admin.py", "cheat_sheet.py", "requirements.txt",
    "Start Mapper.cmd", "start-mapper.sh", "bridge.py", "profile.json",
    "ctr2-midi-bridge.service", "README.md",
]
PREFIX = "ctr2-midi-k4/"
bundle = OUTPUT / "CTR2-MIDI K4 Bridge.zip"
with ZipFile(bundle, "w", compression=ZIP_DEFLATED) as archive:
    for name in FILES:
        archive.write(SOURCE / name, PREFIX + name)
copyfile(SOURCE / "editor.html", OUTPUT / "CTR2-MIDI CAT Mapper.html")

payload = bundle.read_bytes()
version = hashlib.sha256(payload).hexdigest()[:12]
extract = (
    "import base64,io,os,pathlib,zipfile;"
    "p=pathlib.Path(os.environ['CTR2_BUNDLE_LAUNCHER']);"
    "lines=p.read_bytes().splitlines();"
    "raw=base64.b64decode(b''.join(line.split()[2] for line in lines if line.startswith(b'rem CTR2_PAYLOAD ')),validate=True);"
    "folder=pathlib.Path(os.environ['CTR2_BUNDLE_FOLDER']);"
    "folder.mkdir(parents=True,exist_ok=True);"
    "zipfile.ZipFile(io.BytesIO(raw)).extractall(folder);"
    "(folder/'.ready').touch()"
)
header = rf'''@echo off
setlocal
set "CTR2_BUNDLE_LAUNCHER=%~f0"
set "CTR2_BUNDLE_FOLDER=%~dp0CTR2-MIDI Mapper\{version}"
if exist "%CTR2_BUNDLE_FOLDER%\.ready" if exist "%CTR2_BUNDLE_FOLDER%\ctr2-midi-k4\Start Mapper.cmd" goto launch
python -c "import sys; raise SystemExit(sys.version_info < (3, 9))" >nul 2>nul
if errorlevel 1 (
    py -3 -c "{extract}"
) else (
    python -c "{extract}"
)
if errorlevel 1 goto failed

:launch
if /i "%~1"=="--extract-only" exit /b 0
call "%CTR2_BUNDLE_FOLDER%\ctr2-midi-k4\Start Mapper.cmd"
exit /b %errorlevel%

:failed
echo Could not unpack the mapper. Check that Python 3 is installed and this folder is writable.
if /i not "%~1"=="--extract-only" pause
exit /b 1
'''
lines = textwrap.wrap(base64.b64encode(payload).decode("ascii"), width=88)
launcher = OUTPUT / "Start CTR2-MIDI Mapper.cmd"
launcher.write_bytes(("\r\n".join(header.splitlines() + ["rem CTR2_PAYLOAD " + line for line in lines])
                      + "\r\n").encode("ascii"))
with ZipFile(io.BytesIO(payload)) as archive:
    assert archive.testzip() is None
    assert set(archive.namelist()) == {PREFIX + name for name in FILES}
    assert archive.read(PREFIX + "editor.html") == (OUTPUT / "CTR2-MIDI CAT Mapper.html").read_bytes()
assert base64.b64decode(b"".join(line.split()[2] for line in launcher.read_bytes().splitlines()
                                if line.startswith(b"rem CTR2_PAYLOAD "))) == payload
print("Packaged the ZIP and verified the self-contained Windows launcher.")
