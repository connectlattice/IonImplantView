# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Shahbaz Afzal and the IonImplantView contributors
"""The start screen. It imports nothing slow, so that it is there while the rest of the program loads"""
import time

from PySide6.QtCore import QElapsedTimer, QEventLoop, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QSplashScreen

from ii_about import HERE, WEBSITE

WIDTH, HEIGHT, ART, LEAST_MS = 640, 372, 230, 1800
NAVY, SEA, PINK, CREAM = "#13242E", "#BFE3EE", "#FF5CAE", "#FBFBF2"      # the colors of connectlattice.net


def picture(name, version, icon, scale=1.0):
    pic = QPixmap(round(WIDTH * scale), round(HEIGHT * scale))
    pic.setDevicePixelRatio(scale)
    pic.fill(QColor(NAVY))
    p = QPainter(pic)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
    art = QPixmap(str(HERE / "assets" / "start.png"))
    if not art.isNull():
        p.drawPixmap(QRectF(0, 0, WIDTH, ART), art, QRectF(art.rect()))
    p.fillRect(QRectF(0, ART, WIDTH, 3), QColor(PINK))
    p.drawPixmap(QRectF(26, ART + 24, 92, 92), (logo := QIcon(str(icon)).pixmap(256, 256)), QRectF(logo.rect()))

    def write(text, x, y, pixels, color, bold=False, right=None):
        f = QFont(p.font())
        f.setPixelSize(pixels)
        f.setBold(bold)
        p.setFont(f)
        p.setPen(QColor(color))
        w = QFontMetricsF(f).horizontalAdvance(text) + 2
        p.drawText(QRectF(x if right is None else right - w, y, w, pixels * 1.5), Qt.AlignLeft | Qt.AlignVCenter, text)
    write(name, 138, ART + 15, 38, CREAM, True)
    write(f"Version {version}", 0, ART + 33, 17, PINK, True, right=WIDTH - 28)
    write("Ion distribution, vacancies, NRT-dpa and energy loss from SRIM", 139, ART + 67, 15, SEA)
    write("Developed by Shahbaz Afzal", 139, ART + 101, 15, CREAM, True)
    write(WEBSITE.split("//")[1], 0, ART + 101, 15, SEA, right=WIDTH - 28)
    p.setPen(QPen(QColor(SEA), 1))
    p.drawRect(QRectF(0.5, 0.5, WIDTH - 1, HEIGHT - 1))
    p.end()
    return pic


class StartScreen(QSplashScreen):
    """Stays for at least LEAST_MS, so that it can be read. A click closes it earlier"""
    def __init__(self, app, name, version, icon):
        super().__init__(picture(name, version, icon, app.primaryScreen().devicePixelRatio()))
        self.app, self.since, self.clicked = app, QElapsedTimer(), False
        self.since.start()
        self.show()
        for _ in range(3):                         # drawn before the slow part begins
            app.processEvents()
            time.sleep(0.01)

    def mousePressEvent(self, _):
        self.clicked = True

    def open(self, window):
        """Show the window when the start screen has been there long enough"""
        while not self.clicked and self.since.elapsed() < LEAST_MS:
            QTimer.singleShot(40, (loop := QEventLoop()).quit)
            loop.exec()
        window.show()
        self.finish(window)
