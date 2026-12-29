# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Shahbaz Afzal and the IonImplantView contributors
"""Parts of the window that FerroView, XView and IonImplantView have in common: colors, axes, menus, Origin, updates."""
from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from dataclasses import asdict, replace
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QProcess, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxyFactory, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QMainWindow, QMenu, QMessageBox, QProgressDialog, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QTableWidget,
    QTabWidget, QTextBrowser, QToolButton, QVBoxLayout, QWidget)

import matplotlib
import matplotlib.image
matplotlib.use("QtAgg")
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from matplotlib.path import Path as Curve

import ii_colors as fc
import ii_export as fx
import ii_plots as pp
from ii_core import DataError
from ii_about import APP, DOWNLOAD, HERE, LOGO, MANUAL, RELEASES, SOURCE, STRIP, VERSION, WINDOWS


def to_number(text):
    """'1256.64', '10,000' and '0,5' all work. Returns None if it is not a positive number."""
    s = str(text).strip().replace(" ", "")
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")
    try:
        v = float(s.replace(",", "."))
    except ValueError:
        return None
    return v if 0 < v < float("inf") else None


def to_float(text):
    """Any number, '-4.5' or '1e-3' or '0,5'. None if it is not one."""
    try:
        v = float(str(text).strip().replace("−", "-").replace(",", "."))
    except ValueError:
        return None
    return v if abs(v) < float("inf") else None


def version_key(text):
    """'v1.10' gives (1, 10), so that 1.10 is newer than 1.9. None if it is not a version number."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", str(text).strip())
    if not m:
        return None
    parts = [int(x) for x in m[1].split(".")]
    while len(parts) > 1 and parts[-1] == 0:      # 2.0 is the same as 2
        parts.pop()
    return tuple(parts)


def newest_release(releases, ending=DOWNLOAD):
    """Tag of the newest release on GitHub with a program for this system to download. None if there is none."""
    tags = [r["tag_name"] for r in releases if not r.get("draft") and version_key(r["tag_name"])
            and any(a["name"].lower().endswith(ending.lower()) for a in r.get("assets", []))]
    return max(tags, key=version_key, default=None)


def show_number(v):
    return "" if v is None else f"{v:.10g}"


def strip_icon(colors, w=76, h=16):
    """The colors side by side in one small picture."""
    pic = QPixmap(w, h)
    pic.fill(QColor("#B9C0C9"))
    p = QPainter(pic)
    n = len(colors)
    for i, c in enumerate(colors):
        a, b = 1 + (w - 2) * i // n, 1 + (w - 2) * (i + 1) // n
        p.fillRect(a, 1, b - a, h - 2, QColor(c))
    p.end()
    icon = QIcon(pic)
    icon.addPixmap(pic, QIcon.Selected)   # keep the true color in a selected row
    return icon


class ColorPopup(QFrame):
    """Color menu: the current palette with lighter and darker shades, recent colors, any other color."""
    recent: list = []

    def __init__(self, parent, palette, pick, automatic=""):
        super().__init__(parent, Qt.Popup)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setObjectName("popup")
        self.pick = pick
        name, colors = palette
        colors = colors[:16]
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 8, 10, 10)
        v.addWidget(QLabel(f"Palette: {name}"))
        g = QGridLayout()
        g.setSpacing(3)
        for i, c in enumerate(colors):
            g.addWidget(self.cell(c), 0, i)
            for r, s in enumerate(fc.shades(c), 2):
                g.addWidget(self.cell(s), r, i)
        g.setRowMinimumHeight(1, 5)
        g.setColumnStretch(len(colors), 1)
        v.addLayout(g)
        if ColorPopup.recent:
            v.addWidget(QLabel("Recent colors"))
            h = QHBoxLayout()
            h.setSpacing(3)
            for c in ColorPopup.recent:
                h.addWidget(self.cell(c))
            h.addStretch(1)
            v.addLayout(h)
        h = QHBoxLayout()
        b = QPushButton("More colors…")
        b.setToolTip("Any color, by hex code, or picked from the screen.")
        b.clicked.connect(self.more)
        h.addWidget(b)
        if automatic:
            b = QPushButton(automatic)
            b.clicked.connect(lambda: self.done(None))
            h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)

    def cell(self, c):
        b = QToolButton()
        b.setFixedSize(22, 22)
        b.setToolTip(c)
        b.setAccessibleName(c)
        b.setStyleSheet(f"QToolButton{{background:{c};border:1px solid #8D95A0;border-radius:0}}"
                        "QToolButton:hover,QToolButton:focus{border:2px solid #1E2329}")
        b.clicked.connect(lambda *_: self.done(c))
        return b

    def more(self):
        parent, pick = self.parentWidget(), self.pick
        self.close()
        c = QColorDialog.getColor(QColor(ColorPopup.recent[0] if ColorPopup.recent else "#1F5FA8"), parent, "Choose a color")
        if c.isValid():
            ColorPopup.use(c.name().upper(), pick)

    def done(self, c):
        pick = self.pick
        self.close()
        ColorPopup.use(c, pick)

    @staticmethod
    def use(c, pick):
        if c:
            ColorPopup.recent = [c, *(x for x in ColorPopup.recent if x != c)][:10]
        pick(c)


class ColorButton(QPushButton):
    """Shows one color; click to change it."""
    def __init__(self, win, field, text, tip):
        super().__init__(text)
        self.win, self.field, self.default = win, field, getattr(pp.Style(), field)
        self.color = win.settings.value(f"color/{field}", self.default)
        self.setToolTip(tip)
        self.setIconSize(QSize(16, 16))
        self.setIcon(strip_icon([self.color], 16))
        self.clicked.connect(self.menu)

    def menu(self):
        p = ColorPopup(self.win, self.win.palette_now(), self.set, "Default color")
        p.move(self.mapToGlobal(QPoint(0, self.height() + 2)))
        p.show()

    def set(self, c):
        self.color = c or self.default
        self.win.settings.setValue(f"color/{self.field}", self.color)
        self.setIcon(strip_icon([self.color], 16))
        self.win.refresh_plot()


class PaletteDialog(QDialog):
    """Make, change and delete the user's own palettes."""
    def __init__(self, win):
        super().__init__(win)
        self.setWindowTitle("My palettes")
        self.palettes = {k: list(v) for k, v in win.user_palettes.items()}
        self.last = None
        self.resize(560, 360)
        root = QHBoxLayout(self)
        lv = QVBoxLayout()
        self.list = QListWidget()
        self.list.setIconSize(QSize(76, 16))
        self.list.currentTextChanged.connect(self.show_one)
        lv.addWidget(self.list, 1)
        h = QHBoxLayout()
        for text, fn in (("New", self.new), ("Copy built-in…", self.copy_menu), ("Delete", self.delete)):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(fn)
            h.addWidget(b)
        lv.addLayout(h)
        root.addLayout(lv, 1)
        rv = QVBoxLayout()
        rv.addWidget(QLabel("Name"))
        self.name = QLineEdit()
        self.name.editingFinished.connect(self.rename)
        rv.addWidget(self.name)
        rv.addWidget(QLabel("Colors (hex codes, in plotting order)"))
        self.codes = QLineEdit(placeholderText="#FF0000 #00A087 …")
        self.codes.textEdited.connect(self.codes_edited)
        rv.addWidget(self.codes)
        self.pic = QLabel()
        rv.addWidget(self.pic)
        h = QHBoxLayout()
        b = QPushButton("Add color…")
        b.setAutoDefault(False)
        b.clicked.connect(self.add)
        h.addWidget(b)
        b = QPushButton("Remove last")
        b.setAutoDefault(False)
        b.clicked.connect(lambda: self.set_colors(self.palettes.get(self.last, [])[:-1]))
        h.addWidget(b)
        h.addStretch(1)
        rv.addLayout(h)
        rv.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.finish)
        bb.rejected.connect(self.reject)
        rv.addWidget(bb)
        root.addLayout(rv, 1)
        self.fill(win.palette_now()[0])

    def fill(self, select=None):
        self.list.blockSignals(True)
        self.list.clear()
        for k, v in self.palettes.items():
            self.list.addItem(k)
            self.list.item(self.list.count() - 1).setIcon(strip_icon(v or ["#FFFFFF"]))
        self.list.blockSignals(False)
        keys = list(self.palettes)
        if keys:
            self.list.setCurrentRow(keys.index(select) if select in keys else 0)
        self.show_one(self.list.currentItem().text() if keys else "")

    def show_one(self, name):
        self.last = name or None
        colors = self.palettes.get(name, [])
        for w in (self.name, self.codes):
            w.setEnabled(bool(name))
        self.name.setText(name)
        self.codes.setText(" ".join(colors))
        self.pic.setPixmap(strip_icon(colors or ["#FFFFFF"], 250, 26).pixmap(250, 26))

    def unique(self, base):
        n, k = base, 2
        while n in self.palettes or n in fc.PALETTES:
            n, k = f"{base} {k}", k + 1
        return n

    def new(self):
        n = self.unique("New palette")
        self.palettes[n] = ["#FF0000"]
        self.fill(n)
        self.name.setFocus()
        self.name.selectAll()

    def copy_menu(self):
        m = QMenu(self)
        for k, v in fc.PALETTES.items():
            m.addAction(strip_icon(v), k, lambda k=k: self.copy(k))
        m.exec(self.sender().mapToGlobal(QPoint(0, 0)))

    def copy(self, k):
        n = self.unique(f"{k} copy")
        self.palettes[n] = list(fc.PALETTES[k])
        self.fill(n)

    def delete(self):
        if self.last:
            del self.palettes[self.last]
            self.fill()

    def rename(self):
        new = self.name.text().strip()
        if self.last and new and new != self.last:
            if new in self.palettes or new in fc.PALETTES:
                self.name.setText(self.last)
                return
            self.palettes = {new if k == self.last else k: v for k, v in self.palettes.items()}
            self.fill(new)

    def set_colors(self, colors, keep_text=False):
        if not self.last or not colors:
            return
        self.palettes[self.last] = colors
        if not keep_text:
            self.codes.setText(" ".join(colors))
        self.pic.setPixmap(strip_icon(colors, 250, 26).pixmap(250, 26))
        self.list.currentItem().setIcon(strip_icon(colors))

    def codes_edited(self, text):
        self.set_colors(fc.parse_colors(text), keep_text=True)

    def add(self):
        if not self.last:
            self.new()
        c = QColorDialog.getColor(QColor("#1F5FA8"), self, "Add a color")
        if c.isValid():
            self.set_colors(self.palettes[self.last] + [c.name().upper()])

    def finish(self):
        self.rename()
        self.accept()


class GuideDialog(QDialog):
    def __init__(self, win, title=f"{APP} user guide", files=("GUIDE.md",)):
        super().__init__(win)
        self.setWindowTitle(title)
        self.resize(820, 700)
        v = QVBoxLayout(self)
        self.view = QTextBrowser(openExternalLinks=True)
        texts = [(HERE / f).read_text(encoding="utf-8") for f in files if (HERE / f).exists()]
        if not texts:
            self.view.setPlainText(f"{files[0]} is missing from the program folder. See {SOURCE}")
        elif files[0].endswith(".md"):
            self.view.setMarkdown(texts[0])
        else:
            self.view.setPlainText(("\n\n" + "=" * 78 + "\n\n").join(texts))
        self.search = QLineEdit(placeholderText="Search, then press Enter for the next hit")
        self.search.returnPressed.connect(self.find)
        v.addWidget(self.search)
        v.addWidget(self.view, 1)

    def find(self):
        if not self.view.find(self.search.text()):
            self.view.moveCursor(self.view.textCursor().MoveOperation.Start)
            self.view.find(self.search.text())

    def go_to(self, heading):
        self.view.moveCursor(self.view.textCursor().MoveOperation.End)
        self.view.moveCursor(self.view.textCursor().MoveOperation.Start)
        block = self.view.document().begin()
        while block.isValid():
            if block.blockFormat().headingLevel() and block.text().strip() == heading:
                c = self.view.textCursor()
                c.setPosition(block.position())
                self.view.setTextCursor(c)
                bar = self.view.verticalScrollBar()
                bar.setValue(bar.value() + self.view.cursorRect().top() - 8)
                return
            block = block.next()


def color_title_bar(widget, background, text):
    """Color the window's own title bar. Works on Windows 11; returns False everywhere else."""
    if sys.platform != "win32" or sys.getwindowsversion().build < 22000:
        return False
    try:
        import ctypes
        from ctypes import wintypes
        fn = ctypes.windll.dwmapi.DwmSetWindowAttribute
        fn.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        fn.restype = ctypes.c_long
        ok = True
        for attribute, color in ((35, background), (36, text), (34, background)):    # caption, text, border
            c = QColor(color)
            value = wintypes.DWORD(c.red() | c.green() << 8 | c.blue() << 16)
            ok &= fn(int(widget.winId()), attribute, ctypes.byref(value), ctypes.sizeof(value)) == 0
        return ok
    except Exception:                       # only decoration: never stop the program for it
        return False


class TitleStrip(QFrame):
    """Green strip at the top of the window: logo, file name, folder and program name."""
    def __init__(self, icon):
        super().__init__()
        self.setObjectName("strip")
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 4, 10, 4)
        h.setSpacing(8)
        pic = QLabel()
        pic.setPixmap(icon.pixmap(20, 20))
        self.label = QLabel()
        self.label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)      # long names never widen the window
        h.addWidget(pic)
        h.addWidget(self.label, 1)
        self.text = ""

    def set_text(self, text):
        self.text = text
        self.setToolTip(text)
        self.label.setText(self.label.fontMetrics().elidedText(text, Qt.ElideMiddle, max(50, self.width() - 50)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.set_text(self.text)


def picture(draw, w, h=None):
    """An icon that is sharp on every screen. draw: function of a QPainter that works with w x h points"""
    icon, h = QIcon(), h or w
    for k in (1, 2, 3):
        pic = QPixmap(w * k, h * k)
        pic.setDevicePixelRatio(k)
        pic.fill(Qt.transparent)
        p = QPainter(pic)
        p.setRenderHint(QPainter.Antialiasing)
        draw(p)
        p.end()
        icon.addPixmap(pic)
    return icon


def paint_symbol(p, shape, fill, size, x, y, edge=1.2):
    """The same symbol as in the plots, with its middle at x, y"""
    m, ink = pp.symbol(shape, fill), QColor(pp.INK)
    p.setPen(QPen(ink, edge, Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin))
    parts = [(m.get_path(), m.get_transform(), ink if fill == "solid" or pp.FILLS[fill] > 7 else Qt.white)]
    if m.get_alt_path() is not None:                         # the empty half
        parts.append((m.get_alt_path(), m.get_alt_transform(), Qt.white))
    for path, t, inside in parts:
        out = QPainterPath()
        for v, code in path.transformed(t).iter_segments(simplify=False):
            q = [QPointF(x + a * size, y - b * size) for a, b in zip(v[::2], v[1::2])]
            if code == Curve.CLOSEPOLY:
                out.closeSubpath()
            else:
                {Curve.MOVETO: out.moveTo, Curve.LINETO: out.lineTo, Curve.CURVE3: out.quadTo, Curve.CURVE4: out.cubicTo}[code](*q)
        p.setBrush(inside if shape in pp.SHAPES else Qt.NoBrush)
        p.drawPath(out)


def symbol_icon(shape, fill="solid", w=22):
    return picture(lambda p: paint_symbol(p, shape, fill, w * 0.62, w / 2, w / 2), w)


def type_icon(plot):
    """Line, scatter, or line + symbol"""
    def draw(p):
        spots = [QPointF(5, 17), QPointF(15, 11), QPointF(25, 5)]
        if plot != "scatter":
            p.setPen(QPen(QColor(pp.INK), 1.5))
            p.drawLine(QPointF(3, 18.2) if plot == "line" else spots[0], QPointF(27, 3.8) if plot == "line" else spots[2])
        if plot != "line":
            for q in spots:
                paint_symbol(p, "o", "solid", 5.5, q.x(), q.y(), 0.5)
    return picture(draw, 30, 22)


def graph_icon(mark=False):
    """A small graph with a gear, for the row of icons above the plot. mark: a dot, because an axis has a fixed range"""
    def draw(p):
        black = QColor("#000000")
        p.setPen(QPen(black, 2.2, Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin))
        p.drawPolyline([QPointF(3.6, 3.2), QPointF(3.6, 20.2), QPointF(21, 20.2)])
        spots = [QPointF(7.4, 15.4), QPointF(11, 9), QPointF(15, 11), QPointF(19.4, 4)]
        p.setPen(QPen(black, 1.5))
        p.drawPolyline(spots)
        p.setPen(Qt.NoPen)
        p.setBrush(black)
        for q in spots:
            p.drawEllipse(q, 2, 2)
        x, y = 18, 17
        p.setBrush(QColor("#F7F8FA"))
        p.drawEllipse(QPointF(x, y), 6.6, 6.6)
        p.save()
        p.translate(x, y)
        p.setBrush(black)
        for _ in range(8):
            p.drawRect(-1, -6, 2, 3)
            p.rotate(45)
        p.drawEllipse(QPointF(0, 0), 4.3, 4.3)
        p.setBrush(QColor("#F7F8FA"))
        p.drawEllipse(QPointF(0, 0), 1.7, 1.7)
        p.restore()
        if mark:
            p.setBrush(QColor("#E07B00"))
            p.drawEllipse(QPointF(20.5, 3.5), 3.2, 3.2)
    return picture(draw, 24)


def read_marks(text):
    """{tab: pp.Mark} from the saved settings. What does not fit is left out"""
    out = {}
    try:
        saved = dict(json.loads(text or "{}"))
    except (ValueError, TypeError):
        return out
    for kind, d in saved.items():
        try:
            m = replace(pp.MARKS[kind], **d)
            if (m.plot in ("line", "scatter", "both") and (m.symbol in pp.SHAPES or m.symbol in pp.STROKES) and m.fill in pp.FILLS
                    and 0.5 <= m.size <= 40 and 0 <= m.edge <= 10 and 0 <= m.width <= 10 and m.every == int(m.every) >= 0):
                out[kind] = m
        except (KeyError, TypeError, ValueError):
            pass
    return out


def save_marks(marks):
    """The settings that differ from the usual ones, as text"""
    return json.dumps({k: {f: v for f, v in asdict(m).items() if v != asdict(pp.MARKS[k])[f]} for k, m in marks.items()})


class SymbolPopup(QFrame):
    """The table of symbols as in Origin: a row for every shape, a column for what is inside"""
    def __init__(self, parent, now, pick):
        super().__init__(parent, Qt.Popup)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setObjectName("popup")
        g = QGridLayout(self)
        g.setContentsMargins(6, 6, 6, 6)
        g.setSpacing(1)
        self.cells = {}
        for r, shape in enumerate((*pp.SHAPES, None)):
            for c, (shape, fill) in enumerate([(shape, f) for f in pp.FILLS] if shape else [(x, "solid") for x in pp.STROKES]):
                b = self.cells[shape, fill] = QToolButton()
                b.setFixedSize(28, 28)
                b.setIconSize(QSize(22, 22))
                b.setIcon(symbol_icon(shape, fill))
                b.setAccessibleName(f"{shape} {fill}")
                b.setObjectName("chosen" if now == (shape, fill) else "cell")
                b.clicked.connect(lambda *_, x=(shape, fill): (self.close(), pick(*x)))
                g.addWidget(b, r, c)


class Toolbar(NavigationToolbar2QT):
    """Home, back, forward, move, zoom, and the window Graph properties"""
    toolitems = [t for t in NavigationToolbar2QT.toolitems if t[0] in ("Home", "Back", "Forward", "Pan", "Zoom")]
    properties = Signal()

    def __init__(self, *args, **options):
        super().__init__(*args, **options)
        for a, tip in zip(self.actions(), ("Show the whole plot again", "Previous view", "Next view", "Move the plot with the mouse", "Zoom into a rectangle")):
            a.setToolTip(tip)
        self.graph = QAction(self)
        self.graph.triggered.connect(self.properties)
        self.addAction(self.graph)
        self.show_state(False, False)

    def show_state(self, plot, fixed):
        """plot: is there one? fixed: an axis has a range that was typed by the user"""
        self.graph.setEnabled(plot)
        self.graph.setIcon(graph_icon(fixed))
        self.graph.setToolTip("Graph properties: lines, symbols, colors and axes (Ctrl+G)" + ("\nAn axis of this plot has a fixed range (orange dot)." if fixed else ""))


class Plot(QWidget):
    def __init__(self):
        super().__init__()
        self.fig = Figure(layout="constrained", facecolor="white", dpi=100)
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.bar = Toolbar(self.canvas, self, coordinates=False)
        self.bar.setMinimumWidth(212)
        self.bar.setStyleSheet("QToolBar{border:0}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.top = QHBoxLayout()
        self.top.addWidget(self.bar, 1)
        lay.addLayout(self.top)
        self.second = QHBoxLayout()
        lay.addLayout(self.second)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setWidget(self.canvas)
        lay.addWidget(self.scroll, 1)

    logo = None

    def redraw(self, draw, message="", min_height=0, logo=False):
        self.fig.clear()
        self.canvas.setMinimumHeight(min_height)
        if logo and LOGO.exists():                       # nothing opened yet: the logo above the message
            if Plot.logo is None:
                Plot.logo = matplotlib.image.imread(LOGO)
            w, h = self.fig.get_size_inches()
            side = min(1.7, 0.3 * h, 0.4 * w)
            ax = self.fig.add_axes([0.5 - side / 2 / w, 0.56, side / w, side / h])
            ax.imshow(Plot.logo, interpolation="lanczos")
            ax.set_axis_off()
        if message:
            self.fig.text(0.5, 0.42 if logo else 0.5, message, ha="center", va="center", fontsize=12, color="#5B6470", wrap=True)
        else:
            draw(self.fig)
        self.bar.update()          # forget the zoom history of the previous plot
        self.canvas.draw_idle()


class ResultsTable(QTableWidget):
    """Ctrl+C copies the selection with headers, ready for Origin or Excel."""
    def keyPressEvent(self, e):
        if e.matches(QKeySequence.Copy):
            self.copy()
        else:
            super().keyPressEvent(e)

    def copy(self, everything=False):
        rows = list(range(self.rowCount())) if everything else sorted({i.row() for i in self.selectedIndexes()})
        cols = list(range(self.columnCount())) if everything else sorted({i.column() for i in self.selectedIndexes()})
        if not rows:
            return
        lines = ["\t".join(self.horizontalHeaderItem(c).text().replace("\n", " ") for c in cols)]
        lines += ["\t".join(self.item(r, c).text() for c in cols) for r in rows]
        QApplication.clipboard().setText("\n".join(lines).replace("−", "-"))


class AxesPage(QWidget):
    """Graph properties → Axes: range, increment, minor ticks and scale of the axes in the visible plot. Changes show at once."""
    NAMES = {k: v[0] for k, v in pp.AXES.items()}

    def __init__(self, win):
        super().__init__()
        self.win, self.shown, self.rows = win, None, {}
        v = QVBoxLayout(self)
        info = QLabel("Empty fields are automatic; the gray number is the current value. "
                      "The settings apply to all runs and to exported figures.", wordWrap=True)
        v.addWidget(info)
        self.box = QWidget()
        self.grid = QGridLayout(self.box)
        self.grid.setContentsMargins(0, 4, 0, 4)
        v.addWidget(self.box)
        self.error = QLabel(wordWrap=True)
        self.error.setStyleSheet("color:#B3261E")
        v.addWidget(self.error)
        h = QHBoxLayout()
        for text, tip, fn in (("Use zoomed view", "Take the ranges from the plot after zooming or moving it.", self.from_view),
                              ("Reset these axes", "Make all axes in this window automatic.", self.reset)):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.setAutoDefault(False)
            b.clicked.connect(fn)
            h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)
        v.addStretch(1)

    def set_by_hand(self):
        """Has an axis of the visible plot a range, increment or scale that the user chose?"""
        return bool(self.win.axis.keys() & self.found().keys())

    def found(self):
        """{axis name: (unit, factor, low, high, step)} of the visible plot."""
        out = {}
        for ax in self.win.visible_plot().fig.axes:
            for which, (name, unit, k) in getattr(ax, "fv_axes", {}).items():
                lim = ax.get_xlim() if which == "x" else ax.get_ylim()
                ticks = ax.get_xticks() if which == "x" else ax.get_yticks()
                step = ticks[1] - ticks[0] if len(ticks) > 1 else 0
                out.setdefault(name, (unit, k, *lim, step))
        return out

    def sync(self):
        """Called after every redraw."""
        now = self.found()
        if (key := [(n, v[0]) for n, v in now.items()]) != self.shown:
            self.build(now)
            self.shown = key
        for n, (_, _, lo, hi, step) in now.items():
            log = self.is_log(n, self.win.axis.get(n, pp.Axis()).alt)
            for w, value in zip(self.rows[n][:3], (lo, hi, step)):
                w.setPlaceholderText("" if w is self.rows[n][2] and log else f"{value:.4g}")
            self.rows[n][2].setEnabled(not log)
            self.rows[n][3].setEnabled(not log)

    def is_log(self, name, alt):
        return pp.AXES[name][1] != alt

    def build(self, now):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        self.rows = {}
        for c, t in enumerate(("Axis", "From", "To", "Increment", "Minor ticks", "Scale")):
            self.grid.addWidget(QLabel(f"<b>{t}</b>"), 0, c)
        order = [n for n in self.NAMES if n in now]
        for r, n in enumerate(order, 1):
            unit, k = now[n][:2]
            a = self.win.axis.get(n, pp.Axis())
            self.grid.addWidget(QLabel(self.NAMES[n] + (f" ({unit})" if unit else "")), r, 0)
            edits = []
            for c, v in enumerate((a.lo, a.hi, a.step), 1):
                w = QLineEdit("" if v is None else f"{v * k:.6g}")
                w.setMinimumWidth(80)
                w.editingFinished.connect(self.apply)
                self.grid.addWidget(w, r, c)
                edits.append(w)
            minor = QSpinBox(minimum=0, maximum=9)
            minor.setValue(a.minor)
            minor.valueChanged.connect(self.apply)
            self.grid.addWidget(minor, r, 4)
            scale = QComboBox()
            scale.addItems(["Log", "Linear"] if pp.AXES[n][1] else ["Linear", "Log"])
            scale.setCurrentIndex(int(a.alt))
            scale.currentIndexChanged.connect(self.apply)
            self.grid.addWidget(scale, r, 5)
            self.rows[n] = (*edits, minor, scale, k)

    def apply(self, *_):
        new, problems = {}, []
        for n, (lo, hi, step, minor, scale, k) in self.rows.items():
            name, vals = self.NAMES[n], []
            alt = scale.currentIndex() == 1
            log = self.is_log(n, alt)
            for w, what in ((lo, "From"), (hi, "To"), (step, "Increment")):
                v = to_float(w.text()) if w.text().strip() else None
                if w.text().strip() and v is None:
                    problems.append(f"{name}: “{w.text()}” in {what} is not a number.")
                vals.append(v)
            a, b, s = vals
            low = a if a is not None else to_float(lo.placeholderText())
            high = b if b is not None else to_float(hi.placeholderText())
            if (a is not None or b is not None) and low is not None and high is not None and low >= high:
                problems.append(f"{name}: From must be smaller than To.")
                a = b = None
            if log and a is not None and a <= 0:
                problems.append(f"{name}: a log scale must start above 0.")
                a = None
            if s is not None and s <= 0:
                problems.append(f"{name}: the increment must be greater than 0.")
                s = None
            elif s and not log and None not in (low, high) and (high - low) / s > 100:
                problems.append(f"{name}: this increment would give more than 100 ticks, so it is not used.")
                s = None
            x = pp.Axis(*(None if v is None else v / k for v in (a, b, s)), minor.value(), alt)
            if x != pp.Axis():
                new[n] = x
        self.error.setText("\n".join(problems))
        rest = {n: a for n, a in self.win.axis.items() if n not in self.rows}
        if {**rest, **new} != self.win.axis:
            self.win.axis = {**rest, **new}
            self.win.refresh_plot()

    def from_view(self):
        for n, (_, _, lo, hi, _) in self.found().items():
            for w, v in zip(self.rows[n][:2], (lo, hi)):
                w.setText(f"{v:.4g}")
        self.apply()

    def reset(self):
        self.win.axis = {n: a for n, a in self.win.axis.items() if n not in self.rows}
        self.shown = None
        self.error.clear()
        self.win.refresh_plot()


class PointBox(QDoubleSpinBox):
    """A size in points. 0 is automatic: the field then says how much that is, and the arrows go on from there"""
    usual = 0.0

    def automatic(self, points):
        self.usual = points
        self.setSpecialValueText(f"Automatic ({points:.3g} pt)")

    def stepEnabled(self):
        both = self.StepEnabledFlag.StepUpEnabled | self.StepEnabledFlag.StepDownEnabled
        return both if self.usual and not self.value() else super().stepEnabled()

    def stepBy(self, n):
        if self.usual:
            self.setValue(max(self.singleStep(), (self.value() or self.usual) + n * self.singleStep()))
        else:
            super().stepBy(n)


class GraphDialog(QDialog):
    """Graph properties: lines and symbols, colors, and axes of the visible plot. Changes show at once.

    The window has: marks ({tab: pp.Mark}), marks_changed(), files_of(kind) -> rows of the file list in the plot, curve_names(files),
    the color fields pal, spread, reverse, c_a, c_b, two_colors (which of them the plot uses) and reset_colors()."""
    TYPES = (("line", "Line"), ("scatter", "Scatter"), ("both", "Line + Symbol"))
    EVERY = (0, 1, 2, 3, 5, 10, 20, 50, 100)

    def __init__(self, win):
        super().__init__(win)
        self.win, self.files, self.placed, self.kind = win, [None], False, ""
        self.setWindowTitle("Graph properties")
        v = QVBoxLayout(self)
        self.pages = QTabWidget()
        v.addWidget(self.pages)
        h = QHBoxLayout()
        note = QLabel("The settings also apply to exported figures" + (" and to Open in Origin." if WINDOWS else "."))
        note.setObjectName("hint")
        b = QPushButton("Close")
        b.setAutoDefault(False)
        b.clicked.connect(self.close)
        h.addWidget(note, 1)
        h.addWidget(b)
        v.addLayout(h)

        # ---- lines and symbols
        page = QWidget()
        f = self.form = QFormLayout(page)
        f.setContentsMargins(12, 12, 12, 8)
        f.setVerticalSpacing(9)
        f.setFieldGrowthPolicy(QFormLayout.FieldsStayAtSizeHint)
        self.curve = QComboBox()
        self.curve.setToolTip("Change all curves together, or only the curves of one calculation.")
        self.curve.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.curve.setMinimumWidth(200)
        self.curve.currentIndexChanged.connect(lambda *_: self.sync())
        f.addRow("Curve", self.curve)
        self.types, row, self.type_row = QButtonGroup(self), QHBoxLayout(), QWidget()
        row.setContentsMargins(0, 0, 0, 0)
        self.type_buttons = {}
        for key, name in self.TYPES:
            b = self.type_buttons[key] = QPushButton(type_icon(key), name)
            b.setIconSize(QSize(30, 22))
            b.setObjectName("type")
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.clicked.connect(lambda *_, k=key: self.put(plot=k))
            self.types.addButton(b)
            row.addWidget(b)
        row.addStretch(1)
        self.type_row.setLayout(row)
        f.addRow("Type", self.type_row)
        self.symbol = QPushButton("  ▾")
        self.symbol.setIconSize(QSize(22, 22))
        self.symbol.setToolTip("Choose a symbol from the table.")
        self.symbol.setAutoDefault(False)
        self.symbol.clicked.connect(self.choose_symbol)
        self.each = QCheckBox("Another symbol for every curve")
        self.each.setToolTip("The first curve gets this symbol, the next curves get the next ones of the table. Helps in black-and-white prints.")
        self.each.clicked.connect(lambda on: self.put(each=on))
        row, w = QHBoxLayout(), QWidget()
        row.setContentsMargins(0, 0, 0, 0)
        for x in (self.symbol, self.each):
            row.addWidget(x)
        row.addStretch(1)
        w.setLayout(row)
        self.symbol_row = w

        def spin(field, lo, hi, step, tip=""):
            w = PointBox(decimals=1 if step == 0.5 else 2, minimum=lo, maximum=hi, singleStep=step, suffix=" pt")
            w.setKeyboardTracking(False)
            w.setFixedWidth(170)
            w.setToolTip(tip)
            w.valueChanged.connect(lambda x: self.put(**{field: x}))
            return w
        self.size_ = spin("size", 1, 30, 0.5)
        self.edge = spin("edge", 0, 5, 0.25, "Thickness of the line around the symbols.")
        self.width_ = spin("width", 0, 10, 0.25, "Automatic: as wide as “Lines: frame, curves” in the Export window.")
        self.every = QComboBox()
        self.every.setMinimumWidth(170)
        for n in self.EVERY:
            self.every.addItem("Automatic" if n == 0 else "All points" if n == 1 else f"1 of {n} points", n)
        self.every.setToolTip("How many symbols are drawn. Automatic: all points in a scatter plot. On a line only so many that they do not touch.")
        self.every.activated.connect(lambda *_: self.put(every=self.every.currentData()))
        for name, w in (("Line width", self.width_), ("Symbol", self.symbol_row), ("Size", self.size_), ("Edge thickness", self.edge), ("Symbols at", self.every)):
            f.addRow(name, w)
        b = self.b_reset = QPushButton("Reset")
        b.setToolTip("Back to the usual look of this plot.")
        b.setAutoDefault(False)
        b.clicked.connect(self.reset)
        row = QHBoxLayout()
        row.addWidget(b)
        row.addStretch(1)
        f.addRow("", row)
        self.pages.addTab(page, "Lines and symbols")

        # ---- colors: the fields belong to the main window
        page = QWidget()
        c = self.colors = QFormLayout(page)
        c.setContentsMargins(12, 12, 12, 8)
        c.setVerticalSpacing(9)
        c.addRow("Palette", win.pal)
        c.addRow("", win.spread)
        c.addRow("", win.reverse)
        self.single = QWidget()
        row = QHBoxLayout(self.single)
        row.setContentsMargins(0, 0, 0, 0)
        for b in (win.c_a, win.c_b):
            b.setAutoDefault(False)
            row.addWidget(b)
        row.addStretch(1)
        c.addRow("Color of", self.single)
        info = QLabel("To color one curve yourself, click its color in the file list.", wordWrap=True)
        info.setObjectName("hint")
        c.addRow("", info)
        b = QPushButton("All colors from palette")
        b.setToolTip("Forget the colors that were chosen in the file list.")
        b.setAutoDefault(False)
        b.clicked.connect(win.reset_colors)
        self.back = QWidget()
        row = QHBoxLayout(self.back)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(b)
        row.addStretch(1)
        c.addRow("", self.back)
        self.of_palette = win.pal, win.spread, win.reverse, info, self.back
        self.pages.addTab(page, "Colors")
        self.axes = AxesPage(win)
        self.pages.addTab(self.axes, "Axes")
        self.setMinimumWidth(560)

    def present(self, page=0, entry=None):
        """Beside the plot, on the file list, so that the plot stays visible"""
        self.axes.shown = None
        self.sync()
        if not self.pages.isTabEnabled(page):
            page = next(i for i in range(self.pages.count()) if self.pages.isTabEnabled(i))
        self.pages.setCurrentIndex(page)
        if entry is not None:
            i = next((k for k, e in enumerate(self.files) if e is entry), 0)
            self.curve.setCurrentIndex(i)
        self.show()
        if not self.placed:
            self.placed = True
            self.adjustSize()
            at = self.win.tabs.mapToGlobal(QPoint(-self.width() - 14, 60))
            self.move(max(self.win.screen().availableGeometry().x(), at.x()), at.y())
        self.raise_()
        self.activateWindow()

    @staticmethod
    def relist(box, items, i):
        box.blockSignals(True)
        if [(box.itemText(k), box.itemData(k)) for k in range(box.count())] != items:
            box.clear()
            for name, key in items:
                box.addItem(name, key)
        box.setCurrentIndex(i)
        box.blockSignals(False)

    def sync(self):
        """Called after every redraw: shows the settings of the visible plot"""
        win = self.win
        self.axes.sync()
        axes_there = bool(self.axes.found())
        self.pages.setTabEnabled(2, axes_there)
        self.pages.setTabText(2, "Axes (set)" if self.axes.set_by_hand() else "Axes")
        c = self.colors
        for w in self.of_palette:
            c.setRowVisible(w, not win.two_colors)
        c.setRowVisible(self.single, win.two_colors)
        kinds = [k for ax in win.visible_plot().fig.axes for k in getattr(ax, "fv_kinds", ())]
        self.pages.setTabEnabled(0, bool(kinds))
        if not kinds:
            if self.pages.currentIndex() == 0:
                self.pages.setCurrentIndex(1)
            return
        kind = self.kind = kinds[0]
        before = self.files[max(0, self.curve.currentIndex())] if self.files else None
        files = win.files_of(kind)
        self.files = [None, *files]
        names = ["All curves", *win.curve_names(files)]
        at = next((k for k, e in enumerate(self.files) if e is before), 0) if len(files) > 1 else 0
        self.relist(self.curve, [(n, i) for i, n in enumerate(names)], at)
        self.form.setRowVisible(self.curve, len(files) > 1)
        e = self.files[at] or (files[0] if len(files) == 1 else None)
        m = pp.Style(marks=win.marks).mark(kind, e.mark if e else None)
        self.type_buttons[m.plot].setChecked(True)
        self.now = m.symbol, m.fill if m.symbol in pp.SHAPES else "solid"
        self.symbol.setIcon(symbol_icon(*self.now))
        self.each.setChecked(m.each)
        self.each.setVisible(at == 0)
        for w, x in ((self.size_, m.size), (self.edge, m.edge), (self.width_, m.width)):
            w.blockSignals(True)
            w.setValue(x)
            w.blockSignals(False)
        self.edge.automatic(replace(m, edge=0).rim)
        self.width_.automatic(float(to_number(str(win.settings.value("style/line_lw", ""))) or pp.Style.line_lw))
        self.relist(self.every, [(self.every.itemText(k), self.every.itemData(k)) for k in range(self.every.count())], max(0, self.every.findData(m.every)))
        for w in (self.symbol_row, self.size_, self.edge, self.every):              # only the fields that belong to this type
            self.form.setRowVisible(w, m.plot != "line")
        self.form.setRowVisible(self.width_, m.plot != "scatter")

    def choose_symbol(self):
        p = SymbolPopup(self, self.now, lambda shape, fill: self.put(symbol=shape, fill=fill))
        p.move(self.symbol.mapToGlobal(QPoint(0, self.symbol.height() + 2)))
        p.show()

    def put(self, **new):
        """These settings for all curves of this plot, or for the chosen calculation alone"""
        e = self.files[self.curve.currentIndex()]
        if e is None:
            self.win.marks[self.kind] = replace(self.win.marks.get(self.kind) or pp.MARKS[self.kind], **new)
            for x in self.files[1:]:
                x.mark = {k: v for k, v in x.mark.items() if k not in new}
        else:
            e.mark = {**e.mark, **new}
        self.win.marks_changed()

    def reset(self):
        e = self.files[self.curve.currentIndex()]
        for x in self.files[1:] if e is None else [e]:
            x.mark = {}
        if e is None:
            self.win.marks.pop(self.kind, None)
        self.win.marks_changed()


class Base(QMainWindow):
    """Everything of the main window that does not depend on the kind of data"""
    def recent_files(self):
        """[[file, file, ...], ...]: the files that were opened together, newest first"""
        try:
            items = json.loads(self.settings.value("recent_files", "") or "[]")
        except ValueError:
            return []
        items = [[x] if isinstance(x, str) else x for x in items if isinstance(x, (str, list))]
        return [x for x in items if x and all(isinstance(p, str) for p in x)]

    def fill_recent(self):
        self.m_recent.clear()
        files = self.recent_files()
        for i, them in enumerate(files, 1):
            more = f"  and {len(them) - 1} more" if len(them) > 1 else ""
            a = self.m_recent.addAction(f"&{i % 10}  {Path(them[0]).name}{more}")
            a.setStatusTip("; ".join(them))
            a.setToolTip("\n".join(them))
            a.setEnabled(all(Path(p).exists() for p in them))
            a.triggered.connect(lambda *_, them=them: self.add_files(them))
        if files:
            self.m_recent.addSeparator()
            self.m_recent.addAction("Clear this list").triggered.connect(lambda *_: self.settings.remove("recent_files"))
        else:
            self.m_recent.addAction("No recent files").setEnabled(False)

    def copy_plot(self):
        pic = fx.Picture(self.visible_plot().fig, 300).pixels()
        img = QImage(pic.tobytes(), pic.width, pic.height, pic.width * 3, QImage.Format_RGB888).copy()
        self.visible_plot().canvas.draw_idle()
        QApplication.clipboard().setImage(img)
        self.statusBar().showMessage("Plot copied", 4000)

    def reset_axes(self):
        self.axis = {}
        self.graph.axes.shown = None
        self.refresh_plot()

    def open_guide(self, heading=None):
        self.guide = GuideDialog(self)
        self.guide.show()
        if heading:
            QTimer.singleShot(0, lambda: self.guide.go_to(heading))

    def open_manual(self):
        """Opens a copy, because the files of the portable program are deleted when it closes."""
        copy = Path(tempfile.gettempdir()) / f"{APP}_{VERSION}_Manual.pdf"
        try:
            shutil.copyfile(HERE / MANUAL, copy)
        except OSError:                       # still open in the PDF reader from the last time
            pass
        if not copy.exists() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(copy))):
            QMessageBox.information(self, APP, "The manual could not be opened. Is a PDF reader installed?\n\n"
                                    "The same topics are in Help → User guide.")

    def show_licenses(self):
        self.licenses = GuideDialog(self, "Licenses", ("LICENSE", "THIRD_PARTY_NOTICES.txt"))
        self.licenses.show()

    def shortcuts(self):
        out = []
        for m in self.menus.actions():
            for a in m.menu().actions():
                if not a.shortcut().isEmpty() and a.isVisible():
                    out.append((a.shortcut().toString(QKeySequence.NativeText), a.text().replace("&", "").rstrip("…")))
        return out + [("Delete", "Remove selected from list (when the list is active)"), ("Ctrl+C", "Copy selected cells of a table")]

    def show_shortcuts(self):
        rows = "".join(f"<tr><td style='padding:3px 18px 3px 0'><b>{k}</b></td><td>{t}</td></tr>" for k, t in self.shortcuts())
        box = QMessageBox(QMessageBox.NoIcon, "Keyboard shortcuts", f"<table>{rows}</table>", QMessageBox.Close, self)
        box.exec()

    def check_updates(self):
        """Asks GitHub for the newest version. Runs only when the user asks for it, and sends nothing about the user."""
        if self.net is None:
            QNetworkProxyFactory.setUseSystemConfiguration(True)
            self.net = QNetworkAccessManager(self)
        request = QNetworkRequest(QUrl(RELEASES))
        request.setHeader(QNetworkRequest.UserAgentHeader, APP)
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        request.setTransferTimeout(20000)
        self.a_update.setEnabled(False)
        reply = self.net.get(request)
        wait = QProgressDialog("Checking for updates…", "Cancel", 0, 0, self)
        wait.setWindowTitle(APP)
        wait.setWindowModality(Qt.WindowModal)
        wait.setMinimumDuration(400)
        wait.setValue(0)                        # starts the clock for showing it
        stopped = []
        wait.canceled.connect(lambda: (stopped.append(True), reply.abort()))
        reply.finished.connect(lambda: self.updates_checked(reply, wait, stopped))

    def updates_checked(self, reply, wait, stopped):
        self.a_update.setEnabled(True)
        wait.blockSignals(True)                 # closing it must not count as Cancel
        wait.close()
        wait.deleteLater()
        reply.deleteLater()
        if stopped:
            return
        page = f"{SOURCE}/releases"
        try:
            if reply.error() != QNetworkReply.NoError:
                raise ValueError(reply.errorString())
            tag = newest_release(json.loads(bytes(reply.readAll())))
        except (ValueError, KeyError, TypeError, AttributeError):
            self.update_box("Could not check for updates.", "GitHub did not answer. Check your internet connection and try "
                            "again, or look at the releases page yourself.", "Open releases page", page)
            return
        if tag and version_key(tag) > version_key(VERSION):
            self.update_box(f"{APP} {tag.lstrip('v')} is available.", f"You have version {VERSION}. " + (f"Download the new Setup file, close {APP} and run it." if WINDOWS else
                            "Download the new AppImage or .tar.gz and use it in place of this one.") + " Your settings are kept.", "Open download page", f"{page}/tag/{tag}")
        else:
            self.update_box(f"{APP} is up to date.", f"You have version {VERSION}.")

    def update_box(self, title, text, button=None, url=None):
        box = QMessageBox(self)
        box.setWindowTitle("Check for updates")
        box.setIconPixmap(self.windowIcon().pixmap(48, 48))
        box.setText(f"<b>{title}</b>")
        box.setInformativeText(text)
        go = box.addButton(button, QMessageBox.AcceptRole) if button else None
        box.addButton(QMessageBox.Close)
        box.exec()
        if go is not None and box.clickedButton() is go:
            QDesktopServices.openUrl(QUrl(url))

    def about(self):
        box = QMessageBox(self)
        box.setWindowTitle(f"About {APP}")
        box.setIconPixmap(self.windowIcon().pixmap(72, 72))
        box.setTextFormat(Qt.RichText)
        box.setText(self.about_text())
        box.setStandardButtons(QMessageBox.Close)
        box.exec()

    def palette_now(self):
        name = self.pal.currentData() or "Default"
        return name, self.user_palettes.get(name) or fc.PALETTES.get(name) or fc.PALETTES["Default"]

    def fill_palettes(self, select):
        self.pal.clear()
        for k, v in fc.PALETTES.items():
            self.pal.addItem(strip_icon(v), k, k)
        if self.user_palettes:
            self.pal.insertSeparator(self.pal.count())
        for k, v in self.user_palettes.items():
            self.pal.addItem(strip_icon(v), k, k)
        self.pal.insertSeparator(self.pal.count())
        self.pal.addItem("My palettes…", None)
        self.pal.setCurrentIndex(max(0, self.pal.findData(select)))
        self.pal_last = self.pal.currentData()

    def palette_chosen(self, *_):
        name = self.pal.currentData()
        if name is None:                      # "My palettes…"
            self.pal.setCurrentIndex(max(0, self.pal.findData(self.pal_last)))
            if not self.edit_palettes(False):
                return
        if self.pal.currentData() != self.pal_last or name is None:
            self.pal_last = self.pal.currentData()
            self.spread.blockSignals(True)
            self.spread.setChecked(self.pal_last in fc.GRADIENTS)
            self.spread.blockSignals(False)
        self.colors_changed()

    def edit_palettes(self, apply=True):
        d = PaletteDialog(self)
        if d.exec() != QDialog.Accepted:
            return False
        self.user_palettes = d.palettes
        self.settings.setValue("palettes", json.dumps(d.palettes))
        last = self.pal_last
        self.fill_palettes(d.last if d.last else last)
        if apply:                             # from the menu
            self.spread.setChecked(self.pal_last in fc.GRADIENTS)
            self.colors_changed()
        return True

    def colors_changed(self, *_):
        self.settings.setValue("palette", self.pal_last)
        self.settings.setValue("spread", self.spread.isChecked())
        self.settings.setValue("reverse", self.reverse.isChecked())
        self.refresh_view()

    def visible_plot(self):
        return list(self.plots.values())[self.tabs.currentIndex()]

    def open_graph(self, entry=None):
        """The window Graph properties. entry: show the settings of this file"""
        self.graph.present(0, entry)

    def open_axes(self):
        self.graph.present(2)

    def marks_changed(self):
        """Lines and symbols: keep them for the next start and draw again"""
        self.marks = {k: m for k, m in self.marks.items() if m != pp.MARKS[k]}
        self.settings.setValue("marks", save_marks(self.marks))
        self.refresh_plot()

    def reset_colors(self):
        for e in self.entries:
            e.color = None
        self.refresh_view()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def showEvent(self, e):
        super().showEvent(e)
        # Windows 11 can color the title bar itself, so a second strip is not needed there
        self.strip.setVisible(not color_title_bar(self, STRIP, "#FFFFFF"))

    def selected(self):
        return sorted({i.row() for i in self.files.selectedIndexes()})

    def show_origin_log(self):
        box = QDialog(self)
        box.setWindowTitle("Last plot in Origin")
        v, t = QVBoxLayout(box), QTextBrowser()
        t.setPlainText(self.origin_log)
        v.addWidget(t)
        b = QPushButton("Copy")
        b.clicked.connect(lambda: QApplication.clipboard().setText(self.origin_log))
        v.addWidget(b, 0, Qt.AlignRight)
        box.resize(760, 460)
        box.exec()

    def open_in_origin(self):
        """Starts a helper that draws the visible plot in Origin. IonImplantView can be used in the meantime"""
        if self.origin is not None or not self.b_origin.isEnabled() or not WINDOWS:
            return
        job = Path(tempfile.mkdtemp(prefix="IonImplantView_Origin_")) / "plot.json"
        QApplication.setOverrideCursor(Qt.WaitCursor)
        why = None
        try:
            job.write_text(json.dumps(self.origin_job()), encoding="utf-8")
        except (OSError, DataError) as err:
            why = err
        finally:
            QApplication.restoreOverrideCursor()
        if why:
            shutil.rmtree(job.parent, ignore_errors=True)
            QMessageBox.warning(self, APP, f"The plot could not be prepared for Origin:\n\n{why}")
            return
        p = self.origin = QProcess(self)
        p.setProgram(sys.executable)
        p.setArguments([*([] if getattr(sys, "frozen", False) else [str(HERE / "app.py")]), "--origin", str(job)])
        p.finished.connect(lambda *_: self.origin_done(job))
        p.errorOccurred.connect(lambda err: err == QProcess.FailedToStart and self.origin_done(job))
        self.sync_origin()
        self.b_origin.setText("Opening…")
        self.statusBar().showMessage("Opening the plot in Origin. If Origin was closed, this can take half a minute…")
        p.start()

    def origin_done(self, job):
        if self.origin is None:
            return
        self.origin.deleteLater()
        self.origin = None
        self.b_origin.setText("Open in Origin")
        self.sync_origin()
        self.statusBar().clearMessage()
        try:
            out = json.loads(job.with_suffix(".result").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            out = {"ok": False, "error": "The connection to Origin ended before the plot was finished.", "failed": [], "log": "", "graphs": []}
        shutil.rmtree(job.parent, ignore_errors=True)
        failed = "".join(f"\nnot taken: {f}" for f in out["failed"])
        self.origin_log = f"{APP} {VERSION}\n{out['log']}{failed}"
        self.a_origin_log.setEnabled(bool(out["log"]))
        if out["ok"] and not out["failed"]:
            self.statusBar().showMessage(f"Opened in Origin: {', '.join(out['graphs'])}", 15000)
            return
        if out["ok"]:
            text = f"The plot is open in Origin ({', '.join(out['graphs'])}), but Origin did not take {len(out['failed'])} of the settings. Something may look different."
        else:
            text = out["error"]
        box = QMessageBox(QMessageBox.Information if out["ok"] else QMessageBox.Warning, APP, text, parent=self)
        if out["log"]:
            box.setDetailedText(self.origin_log)
        box.exec()

    def exported(self, folder, n, text=None, parent=None):
        self.statusBar().showMessage(f"Saved {n} files in {folder}", 15000)
        box = QMessageBox(QMessageBox.Information, APP, text or f"Saved {n} files in:\n{folder}", parent=parent or self)
        b = box.addButton("Open folder", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Close)
        box.exec()
        if box.clickedButton() is b:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def sync_origin(self):
        self.b_origin.setEnabled(self.origin is None and any(ax.lines for ax in self.visible_plot().fig.axes if ax.name != "3d"))
        self.a_origin.setEnabled(self.b_origin.isEnabled())

    def saved_style(self):
        """Size, text and lines of the figures, as set in the Export window"""
        d, s = pp.Style(), self.settings
        return pp.Style(**{k: to_number(str(s.value(f"style/{k}", ""))) or getattr(d, k)
                           for k in ("width_mm", "height_mm", "label_pt", "tick_pt", "frame_lw", "line_lw")}, **self.colors())


QSS = """
* { font-size: 10pt; }
QGroupBox { font-weight: 600; border: 1px solid #D3D8DE; border-radius: 6px; margin-top: 10px; padding-top: 8px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
QPushButton { padding: 5px 12px; border: 1px solid #B9C0C9; border-radius: 5px; background: #FFFFFF; }
QPushButton:hover { background: #EEF3F9; }
QPushButton:focus { border-color: #1F5FA8; }
QPushButton:disabled { color: #8D95A0; background: #F1F3F5; }
QPushButton#primary { background: #1F5FA8; color: white; border-color: #1F5FA8; font-weight: 600; }
QPushButton#primary:hover { background: #184E8C; }
QPushButton#primary:disabled { background: #AFC2D8; border-color: #AFC2D8; }
QHeaderView::section { background: #EEF1F4; border: 0; border-right: 1px solid #D3D8DE;
                       border-bottom: 1px solid #D3D8DE; padding: 4px 6px; font-weight: 600; }
QFrame#strip { background: #1B7F45; }
QFrame#strip QLabel { color: #FFFFFF; font-weight: 600; }
QMenuBar { background: #FFFFFF; border-bottom: 1px solid #D3D8DE; }
QMenuBar::item { padding: 5px 11px; background: transparent; }
QMenuBar::item:selected { background: #E3ECF7; }
QMenu { background: #FFFFFF; border: 1px solid #B9C0C9; padding: 4px 0; }
QMenu::item { padding: 5px 30px 5px 26px; }
QMenu::item:selected { background: #CFE0F3; }
QMenu::item:disabled { color: #8D95A0; }
QMenu::separator { height: 1px; background: #E4E7EB; margin: 4px 8px; }
QPushButton#choice:checked { background: #1F5FA8; color: white; border-color: #1F5FA8; font-weight: 600; }
QTableWidget { border: 1px solid #D3D8DE; gridline-color: #E4E7EB; }
QFrame#popup { background: #FFFFFF; border: 1px solid #8D95A0; }
QPushButton#type { padding: 5px 12px 5px 8px; }
QPushButton#type:checked { border: 2px solid #1B7F45; background: #F1F8F3; color: #14532D; }
QToolButton#cell { border: 1px solid transparent; background: #FFFFFF; }
QToolButton#cell:hover, QToolButton#cell:focus { border-color: #1B7F45; background: #E6F2EA; }
QToolButton#chosen { border: 2px solid #1B7F45; background: #E6F2EA; }
QLabel#hint { color: #5B6470; padding-bottom: 3px; }
QLabel#note { background: #FFF7E3; border: 1px solid #EBD9A6; border-radius: 5px; padding: 6px 8px; color: #4A3A0A; }
"""


def light_palette():
    p = QPalette()
    for role, c in ((QPalette.Window, "#F7F8FA"), (QPalette.Base, "#FFFFFF"), (QPalette.AlternateBase, "#F6F8FA"),
                    (QPalette.Text, "#1E2329"), (QPalette.WindowText, "#1E2329"), (QPalette.ButtonText, "#1E2329"),
                    (QPalette.Button, "#FFFFFF"), (QPalette.Highlight, "#CFE0F3"), (QPalette.HighlightedText, "#1E2329"),
                    (QPalette.ToolTipBase, "#FFFFFF"), (QPalette.ToolTipText, "#1E2329"),
                    (QPalette.PlaceholderText, "#7A828D")):
        p.setColor(role, QColor(c))
    return p
