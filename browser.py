"""Her own browser window (Playwright). She reads pages, clicks and fills in fields.

It is a separate browser profile in data/browser, so it doesn't use your normal sign-ins.
"""
import ipaddress
import queue
import socket
import threading
from urllib.parse import urlparse

import config
from memory import data_folder

MAX_TEXT = 2500      # characters of page text she reads at once
MAX_ITEMS = 30       # things on the page she can click or fill
THINGS = "a[href], button, input, textarea, select, summary, [role=button], [role=link], [role=tab]"


def allowed(url):
    """Only public web pages: never files, this PC, or devices on your home network."""
    parts = urlparse(url)
    host = parts.hostname
    if parts.scheme not in ("http", "https") or not host or parts.username or parts.password:
        return False
    try:
        found = {entry[4][0] for entry in socket.getaddrinfo(host, None)}
        return all(ipaddress.ip_address(address.split("%")[0]).is_global for address in found)
    except (OSError, ValueError):
        return False


class Browser:
    """Playwright must stay on one thread, so every job is passed to that thread."""

    def __init__(self):
        self.jobs = queue.Queue()
        self.thread = None
        self.lock = threading.Lock()
        self.play = self.context = self.page = None
        self.items = []  # (element, kind, label) from the last look at the page

    def _call(self, work, *details):
        with self.lock:
            if self.thread is None:
                self.thread = threading.Thread(target=self._worker, daemon=True)
                self.thread.start()
        answer = queue.Queue()
        self.jobs.put((work, details, answer))
        try:
            ok, value = answer.get(timeout=75)
        except queue.Empty:
            raise RuntimeError("The browser took too long.") from None
        if not ok:
            raise value
        return value

    def _worker(self):
        while True:
            work, details, answer = self.jobs.get()
            try:
                answer.put((True, work(*details)))
            except Exception as error:
                message = str(error).strip().split("\n")[0][:200]
                answer.put((False, RuntimeError(message or type(error).__name__)))

    # ---------- everything below runs on the browser's own thread ----------
    def _start(self):
        if self.context is not None:
            try:
                self.page = self._newest()
                return
            except Exception:  # you closed the window
                self._stop()
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise RuntimeError("Browser control isn't installed. "
                               "Run: python -m pip install playwright") from None
        self.play = sync_playwright().start()
        try:
            self.context = self.play.chromium.launch_persistent_context(
                str(data_folder() / "browser"), channel=config.BROWSER_CHANNEL or None,
                headless=config.BROWSER_HIDDEN, no_viewport=True, accept_downloads=False)
            self.context.set_default_timeout(15000)
            self.context.route("**/*", self._guard)
            self.page = self._newest()
        except Exception:
            self._stop()
            raise

    def _stop(self):
        for close in (self.context and self.context.close, self.play and self.play.stop):
            try:
                if close:
                    close()
            except Exception:
                pass
        self.play = self.context = self.page = None
        self.items = []

    def _newest(self):
        pages = [p for p in self.context.pages if not p.is_closed()]
        return pages[-1] if pages else self.context.new_page()

    @staticmethod
    def _guard(route):
        """Stops pages from reaching this PC or your home network."""
        url = route.request.url
        if urlparse(url).scheme in ("http", "https") and not allowed(url):
            route.abort()
        else:
            route.continue_()

    def _open(self, url):
        self._start()
        self.page.goto(url, wait_until="domcontentloaded", timeout=30000)
        return self._look()

    def _settle(self):
        self.page.wait_for_timeout(900)
        self.page = self._newest()  # a click may have opened a new tab
        try:
            self.page.wait_for_load_state("domcontentloaded", timeout=8000)
        except Exception:
            pass

    def _look(self):
        self._settle()
        if not allowed(self.page.url):
            self.items = []
            raise RuntimeError("That page isn't a public web page, so I won't read it.")
        self.items = []
        for element in self.page.query_selector_all(THINGS):
            if len(self.items) >= MAX_ITEMS:
                break
            try:
                if not element.is_visible():
                    continue
                kind, label = element.evaluate("""e => {
                    const tag = e.tagName.toLowerCase(), type = (e.type || "").toLowerCase();
                    const field = tag === "textarea" || tag === "select" ||
                      (tag === "input" && !["button", "submit", "reset", "checkbox", "radio", "image"].includes(type));
                    const kind = type === "password" ? "password" : type === "file" ? "file"
                      : tag === "select" ? "list" : field ? "field" : tag === "a" ? "link" : "button";
                    const label = e.getAttribute("aria-label") || (field ? "" : e.innerText || e.value)
                      || e.placeholder || e.labels?.[0]?.innerText || e.title || e.name || "";
                    return [kind, label.replace(/\\s+/g, " ").trim().slice(0, 80)];
                }""")
            except Exception:
                continue
            if label or kind in ("field", "password", "list"):
                self.items.append((element, kind, label))
        text = self.page.inner_text("body") if self.page.query_selector("body") else ""
        text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
        listed = "\n".join(f"[{number}] {kind}: {label}" for number, (_, kind, label) in enumerate(self.items, 1))
        return (f"Page: {self.page.title()}\nAddress: {self.page.url[:300]}\n\n{text[:MAX_TEXT]}\n\n"
                f"Things you can use:\n{listed or '(none found)'}")

    def _describe(self, number):
        if self.context is None or not 1 <= number <= len(self.items):
            return None
        element, kind, label = self.items[number - 1]
        return kind, label, element.owner_frame().page.url

    def _same(self, number, url):
        element = self.items[number - 1][0]
        page = element.owner_frame().page
        if page.url != url or not element.is_visible():
            raise RuntimeError("The page changed. Read it again.")
        return element

    def _click(self, number, url):
        self._same(number, url).click()
        return self._look()

    def _fill(self, number, url, text, send):
        element = self._same(number, url)
        if self.items[number - 1][1] == "list":
            element.select_option(label=text)
        else:
            element.fill(text)
        if send:
            element.press("Enter")
        return self._look()

    def _scroll(self):
        self._start()
        self.page.mouse.wheel(0, 800)
        return self._look()

    # ---------- what the rest of her code uses ----------
    def open(self, url):
        return self._call(self._open, url)

    def look(self):
        def work():
            if self.context is None:
                raise RuntimeError("No page is open yet.")
            self._start()
            return self._look()
        return self._call(work)

    def describe(self, number):
        """(kind, label, page address) of a numbered thing, or None."""
        return self._call(self._describe, number)

    def click(self, number, url):
        return self._call(self._click, number, url)

    def fill(self, number, url, text, send):
        return self._call(self._fill, number, url, text, send)

    def scroll(self):
        return self._call(self._scroll)

    def close(self):
        if self.thread is not None:
            self._call(self._stop)


shared = Browser()  # one browser window for the whole app
