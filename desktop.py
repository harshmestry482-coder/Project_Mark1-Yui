"""Yui's own desktop windows: the full app, and a small floating body that stays on top."""
import sys
import webbrowser

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QUrl, Signal
from PySide6.QtGui import QColor
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QWidget

import config


def open_outside(request):
    url = request.requestedUrl().toString()
    if url.startswith(("http://", "https://")):
        webbrowser.open(url)


class View(QWebEngineView):
    def __init__(self, url, on_close=None):
        super().__init__()
        self.on_close = on_close
        self.page().newWindowRequested.connect(open_outside)  # source links open in your browser
        self.address = QUrl(url)

    def closeEvent(self, event):
        if self.on_close:
            self.on_close()
        event.accept()


class Dragger(QObject):
    """Left-drag moves the floating body. The buttons at the bottom still work."""

    def __init__(self, window):
        super().__init__()
        self.window, self.start = window, None

    def eventFilter(self, source, event):
        if not (isinstance(source, QWidget) and source.window() is self.window):
            return False
        kind = event.type()
        if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            at = event.globalPosition().toPoint()
            if at.y() - self.window.y() < self.window.height() - 110:
                self.start = at - self.window.pos()
        elif kind == QEvent.MouseMove and self.start is not None and event.buttons() & Qt.LeftButton:
            self.window.move(event.globalPosition().toPoint() - self.start)
            return True
        elif kind == QEvent.MouseButtonRelease:
            self.start = None
        return False


class Windows(QObject):
    switch = Signal(str)  # lets other threads ask for "mini" or "full"

    def __init__(self, app, url):
        super().__init__()
        self.full = View(url, on_close=app.quit)
        self.full.setWindowTitle(config.AI_NAME)
        self.full.resize(1100, 800)
        self.full.load(self.full.address)

        self.mini = View(url + "&mini=1", on_close=app.quit)
        self.mini.setWindowTitle(config.AI_NAME + " mini")
        self.mini.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                                 | Qt.WindowDoesNotAcceptFocus)  # typing stays in your app
        self.mini.setAttribute(Qt.WA_TranslucentBackground)
        self.mini.setAttribute(Qt.WA_ShowWithoutActivating)
        self.mini.page().setBackgroundColor(QColor(0, 0, 0, 0))
        self.size = config.MINI_SIZE
        self.mini.resize(self.size, self.size + 60)
        area = app.primaryScreen().availableGeometry()
        self.mini.move(area.bottomRight() - QPoint(self.mini.width() + 10, self.mini.height() + 10))
        self.mini.load(self.mini.address)

        self.dragger = Dragger(self.mini)
        app.installEventFilter(self.dragger)
        self.switch.connect(self.show_mode)
        self.full.show()

    def refresh(self):
        """Applies a new name or floating size straight away."""
        self.full.setWindowTitle(config.AI_NAME)
        self.mini.setWindowTitle(config.AI_NAME + " mini")
        if self.size == config.MINI_SIZE:
            return
        self.size = config.MINI_SIZE
        middle = self.mini.geometry().center()
        area = self.mini.screen().availableGeometry()
        width = min(self.size, area.width())
        height = min(self.size + 60, area.height())
        x = max(area.left(), min(middle.x() - width // 2, area.right() - width + 1))
        y = max(area.top(), min(middle.y() - height // 2, area.bottom() - height + 1))
        self.mini.setGeometry(x, y, width, height)

    def show_mode(self, mode):
        if mode == "settings":
            self.refresh()
        elif mode == "mini":
            self.mini.show()
            self.full.hide()
        else:
            self.full.showNormal()
            self.full.raise_()
            self.full.activateWindow()
            self.mini.hide()


def run(url, listeners):
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    windows = Windows(app, url)

    def watch(message):
        if message["type"] == "window":
            windows.switch.emit(message["mode"])
        elif message["type"] == "settings":
            windows.switch.emit("settings")
        elif message["type"] == "closed":
            windows.switch.emit("full")
    listeners.append(watch)
    app.exec()
