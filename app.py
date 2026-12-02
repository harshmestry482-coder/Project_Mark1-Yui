"""Yui's app window. Double-click her desktop shortcut, or run: python app.py"""
import json
import os
import queue
import secrets
import shutil
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

FOLDER = Path(__file__).parent

# The desktop shortcut has no terminal, so messages go to a log file
if sys.stdout is None or sys.stderr is None:
    sys.stdout = sys.stderr = open(FOLDER / "yui.log", "w", encoding="utf-8", buffering=1)

import anatomy
import bus
import config
import settings

PORT = 8765
TOKEN = secrets.token_urlsafe(24)  # stops other web pages from talking to Yui
events = queue.Queue()
clients = []
chat = []        # recent lines, so a reloaded window can show them
latest = {}      # latest state and mic status
activity = []    # what the parts of her body did recently
lock = threading.Lock()
last_seen = [time.time()]
connected = threading.Event()


def remember_and_send(message):
    with lock:
        kind = message["type"]
        if kind in ("state", "mic", "confirm", "settings", "anatomy", "stats"):
            latest[kind] = message
        elif kind == "confirm_done":
            latest.pop("confirm", None)
        elif kind in ("user", "reply_start", "sentence", "notice", "sources"):
            chat.append(message)
            del chat[:-60]
        elif kind == "organ":
            activity.append(message)
            del activity[:-60]
        if kind == "clear":
            chat.clear()
            activity.clear()
        for client in clients:
            client.put(message)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _allowed(self, token):
        host_ok = self.headers.get("Host") == f"127.0.0.1:{PORT}"
        return host_ok and secrets.compare_digest(token or "", TOKEN)

    def do_GET(self):
        url = urlparse(self.path)
        if not self._allowed(parse_qs(url.query).get("token", [""])[0]):
            return self.send_error(403)
        if url.path == "/":
            page = (FOLDER / "ui.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
        elif url.path == "/body.js":
            code = (FOLDER / "body.js").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(code)))
            self.end_headers()
            self.wfile.write(code)
        elif url.path == "/events":
            self._stream()
        else:
            self.send_error(404)

    def _stream(self):
        """Keeps one connection open and pushes Yui's news to the window."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        mine = queue.Queue()
        with lock:
            for message in [{"type": "hello", "name": config.AI_NAME}, *chat, *activity, *latest.values()]:
                mine.put(message)
            clients.append(mine)
            connected.set()
        try:
            while True:
                try:
                    message = mine.get(timeout=1)
                    data = f"data: {json.dumps(message)}\n\n"
                except queue.Empty:
                    data = ": still here\n\n"
                self.wfile.write(data.encode())
                self.wfile.flush()
                last_seen[0] = time.time()
        except OSError:
            pass  # the window was closed
        finally:
            with lock:
                clients.remove(mine)

    def do_POST(self):
        if not self._allowed(self.headers.get("X-Token")):
            return self.send_error(403)
        try:
            length = min(int(self.headers.get("Content-Length", 0)), 10000)
            body = json.loads(self.rfile.read(length) or b"{}")
            text = str(body.get("text", "")).strip()
        except (ValueError, AttributeError):
            return self.send_error(400)
        if self.path == "/send" and text:
            events.put(("typed", text))
        elif self.path == "/stop":
            events.put(("typed", ""))
        elif self.path == "/answer":
            events.put(("answer", body.get("yes") is True))
        elif self.path == "/window" and body.get("mode") in ("mini", "full"):
            bus.emit("window", mode=body["mode"])
        elif self.path == "/window" and type(body.get("resize")) is int:  # mouse wheel on the floating body
            settings.update({"MINI_SIZE": config.MINI_SIZE + max(-200, min(200, body["resize"]))})
            bus.emit("settings", fields=settings.public())
        elif self.path == "/settings" and isinstance(body.get("values"), dict):
            settings.update(body["values"])
            bus.emit("settings", fields=settings.public())
        elif self.path == "/memory" and body.get("what") in ("history", "all"):
            events.put(("clear", body["what"]))
        elif self.path == "/mic":
            events.put(("mic", None))
        else:
            return self.send_error(404)
        self.send_response(204)
        self.end_headers()


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # on Windows this blocks a second Yui


def start_ollama():
    """Open Ollama if it isn't running yet."""
    import ollama
    try:
        ollama.list()
        return
    except Exception:
        pass
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama app.exe"
    program = [str(local)] if local.exists() else None
    if not program and shutil.which("ollama"):
        program = ["ollama", "serve"]
    if program:
        subprocess.Popen(program)
        time.sleep(5)
    else:
        bus.notice("Please open the Ollama app.")


def run_yui():
    try:
        bus.state("loading")
        start_ollama()
        import main
        main.run(events, use_keyboard=False)
        time.sleep(1)
        bus.emit("closed")
        time.sleep(1.5)
        os._exit(0)
    except Exception as error:
        traceback.print_exc()
        bus.notice(f"{config.AI_NAME} couldn't start: {error}")


def open_window(url):
    """Open a clean app window with Edge or Chrome. Otherwise use the normal browser."""
    places = [os.environ.get(v) for v in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
    for relative in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
        for place in filter(None, places):
            browser = Path(place) / relative
            if browser.exists():
                subprocess.Popen([str(browser), f"--app={url}", "--window-size=1100,800"])
                return
    webbrowser.open(url)


def main():
    try:
        server = Server(("127.0.0.1", PORT), Handler)
    except OSError:
        message = f"{config.AI_NAME} is already running (or port 8765 is busy)."
        print(message)
        if os.name == "nt":
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, message, config.AI_NAME, 0x40)
        return
    bus.listeners.append(remember_and_send)
    settings.load()
    bus.emit("settings", fields=settings.public())
    bus.emit("anatomy", parts=anatomy.PARTS)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{PORT}/?token={TOKEN}"
    threading.Thread(target=run_yui, daemon=True).start()
    try:
        import desktop
    except ImportError as error:
        bus.notice(f"Floating mode needs PySide6 ({error}). Using a browser window.")
    else:
        desktop.run(url, bus.listeners)  # returns when you close her window
        os._exit(0)
    open_window(url)

    # Quit shortly after the window is closed, so the mic doesn't stay on
    try:
        while True:
            time.sleep(1)
            limit = 8 if connected.is_set() else 90  # time for the window to open
            if not clients and time.time() - last_seen[0] > limit:
                break
    except KeyboardInterrupt:
        pass
    os._exit(0)


if __name__ == "__main__":
    main()
