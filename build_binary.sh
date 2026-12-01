#!/bin/sh
# Builds the stand-alone binary with PyInstaller (run inside the virtual environment).
set -e
pyinstaller --onefile --noconfirm --name secreq --add-data "secreq/llm.py:secreq" main.py
echo "Binary written to dist/secreq"
