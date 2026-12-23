@echo off
REM SPDX-License-Identifier: GPL-3.0-or-later
REM Builds dist\CMSSync.exe  (needs Python 3.10+ from python.org, "Add to PATH" ticked)
REM Every tool runs through .venv\Scripts\python -m ... because Smart App Control
REM blocks the unsigned .exe launchers (pip.exe, pyinstaller.exe) in .venv\Scripts.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe ( python -m venv .venv || goto :err )
set PY=.venv\Scripts\python
%PY% -m pip install --upgrade pip
%PY% -m pip install -r requirements.txt pyinstaller || goto :err
%PY% tools\notices.py || goto :err
%PY% tools\version_info.py || goto :err
%PY% -m PyInstaller --noconfirm --onefile --noupx --windowed --name CMSSync ^
  --icon "cmssync\static\icon.ico" --version-file "build\version_info.txt" ^
  --add-data "cmssync\static;cmssync\static" --add-data "CHANGELOG.md;." ^
  --add-data "LICENSE;." --add-data "NOTICE;." --add-data "THIRD_PARTY_NOTICES.md;." ^
  --hidden-import keyring.backends.Windows ^
  --hidden-import pystray._win32 --hidden-import webview.platforms.winforms ^
  --exclude-module PIL.ImageMath --exclude-module PIL._imagingmath ^
  --collect-data webview --collect-binaries webview ^
  --hidden-import uvicorn.logging --hidden-import uvicorn.loops.auto ^
  --hidden-import uvicorn.protocols.http.auto ^
  --hidden-import uvicorn.lifespan.on ^
  main.py || goto :err
%PY% tools\release_zip.py || goto :err
echo.
echo Done:  dist\CMSSync.exe and dist\CMSSync.zip
pause
exit /b 0
:err
echo.
echo Build failed - see the messages above.
pause
exit /b 1
