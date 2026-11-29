"""Run once to put a Yui icon on your Windows desktop: python make_shortcut.py"""
import os
import subprocess
import sys
from pathlib import Path

FOLDER = Path(__file__).resolve().parent


def quote(value):
    return "'" + str(value).replace("'", "''") + "'"


if os.name != "nt":
    sys.exit("This script is for Windows only.")
pythonw = Path(sys.executable).with_name("pythonw.exe")  # runs without a terminal
script = f"""
$path = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Yui.lnk'
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
$link.TargetPath = {quote(pythonw)}
$link.Arguments = {quote(f'"{FOLDER / "app.py"}"')}
$link.WorkingDirectory = {quote(FOLDER)}
$link.Description = 'Open Yui'
$link.Save()
"""
subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)
print("Done! Double-click 'Yui' on your desktop.")
