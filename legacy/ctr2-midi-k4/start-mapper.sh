#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -f requirements.txt ] || [ ! -f manager.py ] || [ ! -f remote_admin.py ]; then
    printf '%s\n' "Extract the complete ZIP before starting the mapper." >&2
    exit 2
fi
if [ ! -x .venv/bin/python ]; then
    python3 -m venv .venv
fi
if ! .venv/bin/python -c 'import paramiko, reportlab' 2>/dev/null; then
    printf '%s\n' "Installing the mapper's local dependencies from PyPI..."
    .venv/bin/python -m pip --disable-pip-version-check install -r requirements.txt
fi
exec .venv/bin/python manager.py
