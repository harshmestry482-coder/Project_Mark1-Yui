"""Run once to put her icon on your Windows desktop: python make_shortcut.py"""
import os
import subprocess
import sys
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
sys.path.insert(0, str(FOLDER))
from config import AI_NAME


def quote(value):
    return "'" + str(value).replace("'", "''") + "'"


if os.name != "nt":
    sys.exit("This script is for Windows only.")
pythonw = Path(sys.executable).with_name("pythonw.exe")  # runs without a terminal
script = f"""
$path = Join-Path ([Environment]::GetFolderPath('Desktop')) '{AI_NAME}.lnk'
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
$link.TargetPath = {quote(pythonw)}
$link.Arguments = {quote(f'"{FOLDER / "app.py"}"')}
$link.WorkingDirectory = {quote(FOLDER)}
$link.Description = 'Open {AI_NAME}'
$link.Save()
"""
subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)
print(f"Done! Double-click '{AI_NAME}' on your desktop.")
