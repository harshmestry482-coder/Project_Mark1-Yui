"""Controls your Windows PC: finds and opens apps, types, presses keys and takes screenshots."""
import ctypes
import difflib
import io
import json
import os
import re
import subprocess
from ctypes import wintypes
from pathlib import Path, PureWindowsPath

import config

# Yui never types into these, because typing there can run commands or change Windows
NO_TYPING = {"cmd", "powershell", "pwsh", "windowsterminal", "openconsole", "conhost", "wsl", "bash",
             "mintty", "regedit", "mmc", "taskmgr"}
KEYS = {"enter": [13], "tab": [9], "escape": [27], "space": [32], "backspace": [8],
        "up": [38], "down": [40], "left": [37], "right": [39], "page up": [33], "page down": [34],
        "ctrl+a": [17, 65], "ctrl+c": [17, 67], "ctrl+v": [17, 86], "ctrl+s": [17, 83],
        "ctrl+z": [17, 90], "ctrl+f": [17, 70], "ctrl+t": [17, 84], "ctrl+l": [17, 76],
        "play pause": [179], "next track": [176], "previous track": [177],
        "volume up": [175], "volume down": [174], "mute": [173]}
_apps = None


def need_windows():
    if os.name != "nt":
        raise RuntimeError("This only works on Windows.")


def installed_apps():
    """Every app in your Start menu, as {name: id}."""
    global _apps
    if _apps is None:
        need_windows()
        found = shortcuts()
        try:
            found.update(start_menu())
        except Exception as error:
            if not found:
                raise
            print(f"(Start menu list failed, using shortcuts only: {error})")
        _apps = {name: target for name, target in found.items()
                 if not re.search(r"uninstall|readme|documentation", name, re.I)}
    return _apps


def shortcuts():
    """Shortcuts on your desktop and Start menu (many games are only there)."""
    places = [(os.environ.get("APPDATA"), "Microsoft/Windows/Start Menu"),
              (os.environ.get("PROGRAMDATA"), "Microsoft/Windows/Start Menu"),
              (os.environ.get("USERPROFILE"), "Desktop"), (os.environ.get("OneDrive"), "Desktop"),
              (os.environ.get("PUBLIC"), "Desktop")]
    found = {}
    for base, rest in places:
        if base:
            folder = Path(base, rest)
            for file in (folder.glob("*") if rest == "Desktop" else folder.rglob("*")):
                if file.suffix.lower() in (".lnk", ".url"):
                    found[file.stem] = str(file)
    return found


def start_menu():
    command = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
               "Get-StartApps | ConvertTo-Json -Compress")
    result = subprocess.run(["powershell", "-NoProfile", "-Command", command], capture_output=True,
                            encoding="utf-8", timeout=30, check=True, creationflags=0x08000000)
    items = json.loads(result.stdout)
    items = items if isinstance(items, list) else [items]
    return {i["Name"]: i["AppID"] for i in items}


def find_app(wanted):
    """Returns (name, id) for the best match, or (None, similar names)."""
    apps = installed_apps()
    clean = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    target = clean(config.APP_NICKNAMES.get(wanted.lower().strip(), wanted))
    if not target:
        return None, []
    for test in (lambda n: n == target, lambda n: n.startswith(target), lambda n: target in n):
        found = sorted((name for name in apps if test(clean(name))), key=len)
        if found:
            return found[0], apps[found[0]]
    names = {clean(n): n for n in apps}
    close = difflib.get_close_matches(target, names, n=3, cutoff=0.6)
    if close and difflib.SequenceMatcher(None, target, close[0]).ratio() > 0.82:
        return names[close[0]], apps[names[close[0]]]
    return None, [names[c] for c in close]


def launch(app_id):
    need_windows()
    if app_id.lower().endswith((".lnk", ".url")):
        os.startfile(app_id)  # a shortcut file
    else:
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + app_id])


def active_window():
    """(handle, title, program name) of the window you're using."""
    need_windows()
    user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user.GetForegroundWindow.restype = wintypes.HWND
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                  ctypes.POINTER(wintypes.DWORD)]
    window = user.GetForegroundWindow()
    title = ctypes.create_unicode_buffer(300)
    user.GetWindowTextW(wintypes.HWND(window), title, 300)
    process = wintypes.DWORD()
    user.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(process))
    program = ""
    handle = kernel.OpenProcess(0x1000, False, process.value)
    if handle:
        path, size = ctypes.create_unicode_buffer(600), wintypes.DWORD(600)
        if kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
            program = PureWindowsPath(path.value).stem.lower()
        kernel.CloseHandle(handle)
    return window, title.value, program


def safe_to_type(title, program):
    return bool(program) and program not in NO_TYPING and not (program == "explorer" and title == "Run")


def type_text(text):
    need_windows()

    class Key(ctypes.Structure):
        _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]

    class Mouse(ctypes.Structure):  # only here so the size is what Windows expects
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG), ("data", wintypes.DWORD),
                    ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]

    class Union(ctypes.Union):
        _fields_ = [("key", Key), ("mouse", Mouse)]

    class Input(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("value", Union)]

    data = text.encode("utf-16-le")
    for i in range(0, len(data), 2):
        code = int.from_bytes(data[i:i + 2], "little")
        for flags in (4, 6):  # unicode key down, then up
            event = Input(1, Union(key=Key(0, code, flags, 0, 0)))
            if ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(Input)) != 1:
                raise RuntimeError("Windows blocked the typing (the app may be running as administrator).")


def press(name):
    need_windows()
    codes = KEYS[name]
    for code in codes:
        ctypes.windll.user32.keybd_event(code, 0, 0, 0)
    for code in reversed(codes):
        ctypes.windll.user32.keybd_event(code, 0, 2, 0)


def screenshot():
    """A picture of your main screen, kept in memory only."""
    from PIL import ImageGrab
    image = ImageGrab.grab()
    image.thumbnail((1600, 1000))
    out = io.BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=85)
    return out.getvalue()
