@echo off
REM SPDX-License-Identifier: GPL-3.0-or-later
REM Starts CMS Sync from source, without a console window.
REM pythonw.exe is signed, so Smart App Control allows it. This window closes right away;
REM CMS Sync keeps running in its own window and in the tray.
cd /d "%~dp0"
if not exist .venv ( python -m venv .venv && .venv\Scripts\python -m pip install -r requirements.txt )
start "" ".venv\Scripts\pythonw.exe" main.py %*
