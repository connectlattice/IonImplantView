#!/usr/bin/env bash
# Runs IonImplantView from these source files. The first start makes a private Python environment in .venv.
set -e
cd "$(dirname "$0")"
python=${PYTHON:-python3}
if [ ! -x .venv/bin/python ]; then
    "$python" -m venv .venv || { echo "Python 3.10 or newer with venv is needed (Ubuntu/Debian: sudo apt install python3-venv)"; exit 1; }
    .venv/bin/python -m pip install --upgrade pip
    .venv/bin/python -m pip install -r requirements.txt
fi
exec .venv/bin/python app.py "$@"
