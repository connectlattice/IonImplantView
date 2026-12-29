# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Shahbaz Afzal and the IonImplantView contributors
"""IonImplantView: analysis of ion implantation simulated with SRIM/TRIM. Start with:  python app.py"""
from __future__ import annotations

import sys

if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "--origin":       # the helper that talks to Origin, see ii_send.py
    import ii_send
    sys.exit(ii_send.main(sys.argv[2]))

import copy
import json
import os
import re
from pathlib import Path

from PySide6.QtCore import QPoint, QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QIcon, QImage, QKeySequence, QPainter, QPixmap, QColor
from PySide6.QtNetwork import QSslSocket
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGridLayout, QGroupBox,
    QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QMenu, QMenuBar, QMessageBox, QProgressDialog, QPushButton, QSpinBox, QSplitter, QTableWidget,
    QTableWidgetItem, QTabWidget, QTextBrowser, QVBoxLayout, QWidget)

from ii_about import APP, COPYRIGHT, EMAIL, HERE, ICON, MANUAL, SOURCE, VERSION, WEBSITE, WINDOWS

START = None
if __name__ == "__main__" and "--selftest" not in sys.argv:               # visible while the imports below are loading
    from ii_start import StartScreen
    START = StartScreen(QApplication(sys.argv), APP, VERSION, HERE / ICON)

from ii_ui import (QSS, Base, GraphDialog, read_marks, ColorButton, ColorPopup, Plot, ResultsTable, TitleStrip, light_palette, show_number, strip_icon, to_number)
import matplotlib
from matplotlib.backends.backend_agg import FigureCanvasAgg

import ii_colors as fc
import ii_core as core
import ii_export as fx
import ii_origin as fo
import ii_plots as pp
import ii_views as vw
from ii_core import DataError

AMBER, REDTXT, GREEN = QColor("#8A5A00"), QColor("#B3261E"), QColor("#1E6B3C")
TABS = (("both", "Overview"), ("ions", "Ions"), ("vac", "Vacancies"), ("dpa", "NRT-dpa"), ("loss", "Energy loss"), ("lateral", "Lateral"), ("recoils", "Recoils"),
        ("3d", "3D"), ("stop", "Stopping"))
WHAT = {"RANGE": "ions", "VACANCY": "vacancies", "IONIZ": "ionization", "E2RECOIL": "energy to recoils", "PHONON": "phonons", "NOVAC": "replacements", "LATERAL": "lateral spread",
        "RANGE_3D": "ion positions", "COLLISON": "collisions", "TDATA": "calculation data", "TRIMIN": "TRIM input",
        **{k: f"3D {what}" for k, (_, what, *_) in core.MAPS.items()}}


class Entry:
    """One row in the file list: a TRIM calculation, or a table of stopping powers."""
    def __init__(self, run=None, table=None, fluences=()):
        self.run, self.table = run, table
        self.color, self.legend_text = None, ""
        self.mark = {}                        # its own lines and symbols (Graph properties): {field of pp.Mark: value}
        self.use = True
        self.fluences = list(fluences)
        self.label = run.label if run else f"{table['ion']} in {table['label']}"
        self.original = copy.deepcopy(run.layers) if run else None
        self.result, self.error = None, ""

    @property
    def path(self):
        return next(iter(self.run.files.values())) if self.run else self.table["path"]

    @property
    def folder(self):
        return self.run.folder if self.run else self.table["path"].parent

    def calculate(self, method):
        self.result, self.error = None, ""
        if self.run is None:
            return
        try:
            self.result = core.process(self.run, method)
        except DataError as e:
            self.error = str(e)
        except Exception as e:                       # keep the other runs working
            self.error = f"Could not process this calculation ({type(e).__name__}: {e})"


class Row:
    """One curve: a run at one fluence"""
    def __init__(self, entry, fluence, selected, name, plain):
        self.entry, self.fluence, self.selected, self.name, self.label_plain = entry, fluence, selected, name, plain
        self.chosen = False                  # selected in the list, at the fluence chosen above the plot
        self.result = entry.result
        self.label = name

    def plain(self):
        """The same without the fluence"""
        out = Row(self.entry, None, self.selected, self.entry.auto_name, self.label_plain)
        out.fluence, out.chosen = self.fluence, self.chosen
        return out


class FluenceDialog(QDialog):
    """Fluence from the beam current"""
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Fluence from the beam current")
        f = QFormLayout(self)
        self.e = {}
        for key, text, start in (("I", "Beam current (µA)", "1"), ("t", "Time (s)", "600"), ("A", "Implanted area (cm²)", "1"), ("q", "Charge state of the ion", "1")):
            w = self.e[key] = QLineEdit(start)
            w.textChanged.connect(self.show_result)
            f.addRow(text, w)
        self.out = QLabel(textInteractionFlags=Qt.TextSelectableByMouse)
        f.addRow("Fluence", self.out)
        info = QLabel("Fluence = I · t / (q · e · A). Use the current on the sample, corrected for secondary electrons.", wordWrap=True)
        f.addRow(info)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        self.b = bb.addButton("Use for selected", QDialogButtonBox.AcceptRole)
        bb.accepted.connect(self.use)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.show_result()

    def value(self):
        v = {k: to_number(w.text()) for k, w in self.e.items()}
        return None if None in v.values() else v["I"] * 1e-6 * v["t"] / (v["q"] * 1.602176634e-19 * v["A"])

    def show_result(self, *_):
        v = self.value()
        self.out.setText(f"<b>{core.show_fluence(v)} ions/cm²</b>" if v else "Enter numbers greater than 0")
        self.b.setEnabled(bool(v) and bool(self.win.selected()))

    def use(self):
        self.win.fluence.setText(f"{self.value():.4g}".replace("e+", "e"))
        self.win.apply_fluence(False)
        self.accept()


class FilesDialog(QDialog):
    """Which files a run was read from, and their text"""
    def __init__(self, win, entry):
        super().__init__(win)
        self.setWindowTitle(f"Files of {entry.label}")
        self.resize(860, 640)
        v = QVBoxLayout(self)
        self.box = QComboBox()
        files = entry.run.files if entry.run else {"STOPPING": entry.table["path"]}
        for k, p in files.items():
            self.box.addItem(f"{p.name}  ({WHAT.get(k, 'stopping table')})", str(p))
        self.view = QTextBrowser()
        self.view.setStyleSheet("font-family: Consolas, 'Liberation Mono', monospace")
        v.addWidget(self.box)
        v.addWidget(self.view, 1)
        self.box.currentIndexChanged.connect(self.show_file)
        self.show_file()

    def show_file(self, *_):
        try:
            self.view.setPlainText(core.read_text(self.box.currentData(), 300_000))
        except OSError as e:
            self.view.setPlainText(f"The file could not be read again: {e}")


class ExportDialog(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.setWindowTitle("Export")
        self.win = win
        s = win.settings
        root = QHBoxLayout(self)
        left = QVBoxLayout()
        root.addLayout(left)
        rows = win.rows()
        box = QGroupBox(f"What to save ({len({id(r.entry) for r in rows})} calculations)")
        v = QVBoxLayout(box)
        v.setSpacing(2)
        self.views = {k: win.tab_views(k, win.saved_style(), every=True) for k, _ in TABS}
        self.checks = {}
        for key, text, on, can in (("xlsx", "Data over the whole depth for Origin, Excel (.xlsx)", True, True), ("txt", "Data over the whole depth for Origin, text (.txt)", False, True),
                                   ("results", "Results: runs, layers and method, Excel (.xlsx)", True, bool(rows)),
                                   ("both", "Ions and damage in one figure, for every run", True, None), ("ions", "Ion distribution", True, None), ("vac", "Vacancies", True, None),
                                   ("dpa", "NRT-dpa", True, None), ("loss", "Electronic and nuclear energy loss", True, None), ("lateral", "Lateral spread", False, None),
                                   ("recoils", "Recoils", False, None), ("3d", "3D ion distribution", False, None), ("stop", "Stopping power and range", True, None)):
            can = bool(self.views[key]) if can is None else can
            c = QCheckBox(text)
            c.setChecked(on and can)
            c.setEnabled(can)
            self.checks[key] = c
            v.addWidget(c)
        left.addWidget(box)

        box = QGroupBox("Figure format")
        f = QFormLayout(box)
        d = pp.Style()

        def spin(name, default, lo, hi, step, suffix):
            w = QDoubleSpinBox(decimals=1, minimum=lo, maximum=hi, singleStep=step, suffix=suffix)
            w.setValue(float(s.value(f"style/{name}", default)))
            w.valueChanged.connect(lambda *_: self.timer.start(200))
            return w
        self.width = spin("width_mm", d.width_mm, 30, 400, 5, " mm")
        self.height_ = spin("height_mm", d.height_mm, 30, 400, 5, " mm")
        self.label = spin("label_pt", d.label_pt, 4, 40, 1, " pt")
        self.tick = spin("tick_pt", d.tick_pt, 4, 40, 1, " pt")
        self.frame = spin("frame_lw", d.frame_lw, 0.5, 6, 0.5, " pt")
        self.line = spin("line_lw", d.line_lw, 0.5, 6, 0.5, " pt")
        self.symbols = spin("symbols", 100, 20, 400, 10, " %")
        self.symbols.setDecimals(0)
        self.symbols.setToolTip("100 %: the size that was set in Graph properties.")
        self.dpi = QSpinBox(minimum=72, maximum=1000, singleStep=100, suffix=" dpi")
        self.dpi.setValue(int(s.value("style/dpi", d.dpi)))
        saved = str(s.value("style/formats", d.fmt)).split(",")
        self.fmt = {}
        types = QWidget()
        tg = QGridLayout(types)
        tg.setContentsMargins(0, 0, 0, 0)
        for i, (name, key, tip) in enumerate((("TIFF", "tiff", ""), ("JPG", "jpg", ""), ("PNG", "png", ""), ("PDF", "pdf", "Vector, can be edited"),
                                              ("SVG", "svg", "Vector, can be edited"), ("PowerPoint", "pptx", "One .pptx file with all figures"))):
            c = QCheckBox(name)
            c.setToolTip(tip)
            c.setChecked(key in saved)
            self.fmt[key] = c
            tg.addWidget(c, i // 3, i % 3)

        def pair(a, b):
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            h.addWidget(a)
            h.addWidget(b)
            return w
        for name, w in (("Width, height", pair(self.width, self.height_)), ("Text: labels, numbers", pair(self.label, self.tick)),
                        ("Lines: frame, curves", pair(self.frame, self.line)), ("Size of the symbols", self.symbols), ("Resolution", self.dpi), ("File types", types)):
            f.addRow(name, w)
        b = QPushButton("Reset to defaults")
        b.clicked.connect(self.reset)
        f.addRow("", b)
        left.addWidget(box)

        box = QGroupBox("Save in")
        h = QHBoxLayout(box)
        first = (rows[0].entry if rows else win.entries[0])
        self.folder = QLineEdit(str(first.folder / "Results"))
        self.folder.setMinimumWidth(320)
        b = QPushButton("Browse…")
        b.clicked.connect(self.browse)
        h.addWidget(self.folder, 1)
        h.addWidget(b)
        left.addWidget(box)
        left.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        ok = bb.addButton("Export", QDialogButtonBox.AcceptRole)
        ok.setDefault(True)
        ok.setObjectName("primary")
        bb.accepted.connect(self.go)
        bb.rejected.connect(self.reject)
        left.addWidget(bb)

        right = QGroupBox("Preview")
        rv = QVBoxLayout(right)
        self.which = QComboBox()
        for key, name in TABS:
            for i, (title, *_) in enumerate(self.views[key]):
                self.which.addItem(title, (key, i))
        self.which.setCurrentIndex(max(0, next((i for i in range(self.which.count()) if self.which.itemData(i)[0] == win.tab()), 0)))
        self.which.currentIndexChanged.connect(lambda *_: self.preview())
        rv.addWidget(self.which)
        self.pic = QLabel(alignment=Qt.AlignCenter)
        self.pic.setMinimumSize(620, 420)
        self.pic.setStyleSheet("background:#E3E6EA")
        rv.addWidget(self.pic, 1)
        root.addWidget(right, 1)
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.preview)
        self.preview()

    def style_(self):
        return pp.Style(self.width.value(), self.height_.value(), self.label.value(), self.tick.value(), self.frame.value(), self.line.value(), self.dpi.value(),
                        small=self.symbols.value() / 100, **self.win.colors())

    def reset(self):
        d = pp.Style()
        for w, v in ((self.width, d.width_mm), (self.height_, d.height_mm), (self.label, d.label_pt), (self.tick, d.tick_pt), (self.frame, d.frame_lw), (self.line, d.line_lw), (self.symbols, 100), (self.dpi, d.dpi)):
            w.setValue(v)
        for k, c in self.fmt.items():
            c.setChecked(k == d.fmt)

    def preview(self):
        if self.which.currentData() is None:
            self.pic.setText("Nothing to draw yet")
            return
        key, i = self.which.currentData()
        _, _, view, looks = self.views[key][i]
        fig = pp.figure(view, self.style_(), looks)
        canvas = FigureCanvasAgg(fig)
        canvas.draw()
        buf = canvas.buffer_rgba()
        img = QImage(bytes(buf), buf.shape[1], buf.shape[0], buf.shape[1] * 4, QImage.Format_RGBA8888).copy()
        sheet = QPixmap(img.size())
        sheet.fill(Qt.white)
        p = QPainter(sheet)
        p.drawImage(0, 0, img)
        p.end()
        self.pic.setPixmap(sheet.scaled(600, 400, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def browse(self):
        d = QFileDialog.getExistingDirectory(self, "Save in", str(Path(self.folder.text()).parent))
        if d:
            self.folder.setText(d)

    def go(self):
        st, on = self.style_(), {k: c.isChecked() for k, c in self.checks.items()}
        formats = [k for k, c in self.fmt.items() if c.isChecked()]
        figures = [k for k, _ in TABS if on[k]]
        if not any(on.values()):
            QMessageBox.information(self, APP, "Tick at least one thing to save.")
            return
        if figures and not formats:
            QMessageBox.information(self, APP, "Tick at least one file type for the figures.")
            return
        if not self.folder.text().strip():
            QMessageBox.information(self, APP, "Choose the folder to save in.")
            return
        out = Path(self.folder.text().strip()).expanduser()
        jobs, used = [], set()                    # ([file names], function)
        slides = fx.Slides() if "pptx" in formats else None
        tables = vw.origin_tables(self.win.rows(), self.win.stop_rows())
        if on["xlsx"]:
            jobs.append((["Origin_data.xlsx"], lambda: fx.save_origin_xlsx(tables, out / "Origin_data.xlsx")))
        if on["txt"]:
            for sheet, columns in tables:
                name, n = f"Origin_{safe(sheet)}.txt", 2
                while name.lower() in used:
                    name, n = f"Origin_{safe(sheet)}_{n}.txt", n + 1
                used.add(name.lower())
                jobs.append(([name], lambda n=name, c=columns: fx.save_origin_txt(c, out / n)))
        if on["results"]:
            jobs.append((["Results.xlsx"], lambda: save_results(self.win, out / "Results.xlsx")))
        for key in figures:
            for title, name, view, looks in self.views[key]:
                base, n = safe(name), 2
                while base.lower() in used:
                    base, n = f"{safe(name)}_{n}", n + 1
                used.add(base.lower())
                files = [f"{base}.{x}" for x in formats if x != "pptx"]

                def job(view=view, looks=looks, files=files, title=title):
                    pic = fx.Picture(pp.figure(view, st, looks), st.dpi)
                    for f in files:
                        pic.save(out / f, f.rsplit(".", 1)[1])
                    if slides:
                        slides.add(title, pic)
                jobs.append((files, job))
        if slides and figures:
            jobs.append((["Figures.pptx"], lambda: slides.save(out / "Figures.pptx")))
        files = [f for fs, _ in jobs for f in fs]
        exist = [f for f in files if (out / f).exists()]
        if exist and QMessageBox.question(self, APP, f"{len(exist)} file(s) with the same name are already in this folder, for example {exist[0]}.\n\nReplace them?") != QMessageBox.Yes:
            return
        prog = QProgressDialog("Saving…", "Stop", 0, len(jobs), self)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(400)
        done = 0
        try:
            out.mkdir(parents=True, exist_ok=True)
            for i, (fs, job) in enumerate(jobs):
                prog.setLabelText(f"Saving {fs[0]}" if fs else "Drawing figures for PowerPoint")
                prog.setValue(i)
                QApplication.processEvents()
                if prog.wasCanceled():
                    break
                job()
                done += len(fs)
        except MemoryError:
            prog.close()
            QMessageBox.warning(self, APP, f"Saved {done} of {len(files)} files, then ran out of memory.\n\nChoose a lower resolution.")
            return
        except Exception as err:                  # whatever it is, the user must hear about it
            prog.close()
            QMessageBox.warning(self, APP, f"Saved {done} of {len(files)} files, then stopped:\n\n{err}\n\nIf the file is open in Excel or another program, close it and try again.")
            return
        prog.setValue(len(jobs))
        for k in ("width_mm", "height_mm", "label_pt", "tick_pt", "frame_lw", "line_lw", "dpi"):
            self.win.settings.setValue(f"style/{k}", getattr(st, k))
        self.win.settings.setValue("style/formats", ",".join(formats))
        self.win.settings.setValue("style/symbols", round(st.small * 100))
        self.win.exported(out, done)
        self.accept()


def safe(name):
    return re.sub(r'[<>:"/\\|?*\s]+', "_", name).strip("_.")[:90] or "Figure"


def save_results(win, path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    wb.remove(wb.active)
    rows = win.rows()
    how = [(["Run", "Setting", "Value"], [])]
    for e in dict.fromkeys(r.entry for r in rows):
        r = e.run
        how[0][1].extend([[e.label, "Files", ", ".join(p.name for p in r.files.values())], [e.label, "Folder", str(r.folder)],
                          [e.label, "Damage calculation of SRIM", "Ion distribution and quick calculation of damage (Kinchin-Pease)" if r.quick else "Detailed calculation with full damage cascades"],
                          [e.label, "NRT-dpa from", METHOD_TEXT[e.result.method]], *([e.label, "Note", n] for n in e.result.notes)])
    for name, (heads, body) in (("Runs", vw.run_rows(rows)), ("Layers", vw.layer_rows(rows)), ("Method", how[0])):
        ws = wb.create_sheet(name)
        ws.append([h.replace("\n", " ") for h in heads])
        for row in body:
            ws.append([float(f"{v:.8g}") if isinstance(v, (int, float)) or hasattr(v, "dtype") else v for v in row])
        for c in ws[1]:
            c.font, c.alignment = Font(bold=True), Alignment(wrap_text=True, vertical="center")
        for i in range(1, len(heads) + 1):
            ws.column_dimensions[get_column_letter(i)].width = 34 if i == 1 or name == "Method" and i == 2 else 90 if name == "Method" else 15
        for row in ws.iter_rows(min_row=2):
            for c in row:
                if isinstance(c.value, float) and c.value and not 1e-3 <= abs(c.value) < 1e5:
                    c.number_format = "0.000E+00"
        ws.freeze_panes = "B2"
    wb.save(path)


METHOD_TEXT = {"vac": "Sum of all vacancies in VACANCY.txt", "e2r": "NRT formula, 0.8 Tdam / (2 Ed), with Tdam = energy absorbed by the target (E2RECOIL.txt) - ionization by recoils (IONIZ.txt) + phonons by ions (PHONON.txt)",
               "bal": "NRT formula, 0.8 Tdam / (2 Ed), with Tdam = phonons by recoils (PHONON.txt) + vacancies x lattice binding energy (VACANCY.txt)", None: "not calculated"}


class Main(Base):
    def __init__(self, settings=None):
        super().__init__()
        self.net = None                       # connection for the update check, made when needed
        self.settings = settings or QSettings(APP, APP)
        self.entries: list[Entry] = []
        self.busy = False
        self.axis = {}
        self.marks = read_marks(self.settings.value("marks", ""))      # tab: pp.Mark, only the ones changed by the user
        self.two_colors = False                   # the visible plot is colored by c_a and c_b, not by the palette
        self.origin, self.origin_log = None, ""
        try:
            self.user_palettes = json.loads(self.settings.value("palettes", "") or "{}")
            ColorPopup.recent = json.loads(self.settings.value("recent", "") or "[]")
        except ValueError:
            self.user_palettes = {}
        self.setWindowTitle(f"{APP} {VERSION}")
        self.setAcceptDrops(True)
        self.setWindowIcon(QIcon(str(HERE / ICON)))
        room = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1480, room.width() - 20), min(860, room.height() - 50))
        hs = QSplitter()
        hs.addWidget(self.build_left())
        hs.addWidget(self.build_right())
        self.graph = GraphDialog(self)                      # takes the fields for the colors
        hs.setSizes([588, 892])
        hs.setStretchFactor(1, 1)
        hs.setCollapsible(0, False)
        self.setCentralWidget(hs)
        act = QAction(self, shortcut=QKeySequence.Delete)
        act.setShortcutContext(Qt.WidgetShortcut)
        act.triggered.connect(self.remove)
        self.files.addAction(act)
        self.statusBar()
        self.build_menus()
        self.rebuild()

    # ---- left: files, fluence, layers, analysis -------------------------
    def build_left(self):
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(10, 10, 6, 10)
        row = QHBoxLayout()
        b_open = QPushButton("Open files…")
        b_open.setToolTip("Choose the files of a calculation, for example RANGE.txt and VACANCY.txt.\nOnly the files you choose are read. Files you add later join their calculation.")
        b_open.clicked.connect(self.open_dialog)
        self.b_remove = QPushButton("Remove")
        self.b_remove.setToolTip("Take the selected rows off the list. The files themselves are not touched.")
        self.b_remove.clicked.connect(self.remove)
        self.b_export = QPushButton("Export…")
        self.b_export.setObjectName("primary")
        self.b_export.clicked.connect(self.export)
        self.b_origin = QPushButton("Open in Origin")
        self.b_origin.setToolTip("Draw the visible plot in Origin, with its data in a workbook.\nNeeds Origin 2021 or later on this computer.")
        self.b_origin.clicked.connect(self.open_in_origin)
        self.b_origin.setEnabled(False)
        self.b_origin.setVisible(WINDOWS)              # Origin exists only on Windows
        row.addWidget(b_open)
        row.addWidget(self.b_remove)
        row.addStretch(1)
        row.addWidget(self.b_origin)
        row.addWidget(self.b_export)
        lv.addLayout(row)

        self.files = QTableWidget(0, 5)
        self.files.setWordWrap(False)
        self.files.setHorizontalHeaderLabels(["Calculation", "Mode", "Fluence\n(ions/cm²)", "Status", "Color"])
        self.files.verticalHeader().hide()
        self.files.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.files.setAlternatingRowColors(True)
        self.files.setTextElideMode(Qt.ElideMiddle)
        hh = self.files.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Interactive)
        self.files.setColumnWidth(0, 200)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Interactive)
        self.files.setColumnWidth(2, 140)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.Fixed)
        self.files.setColumnWidth(4, 48)
        hh.moveSection(4, 1)            # shown next to the name
        self.files.setIconSize(QSize(28, 14))
        self.files.cellClicked.connect(lambda r, c: self.color_menu([r], r) if c == 4 else None)
        self.files.setContextMenuPolicy(Qt.CustomContextMenu)
        self.files.customContextMenuRequested.connect(self.row_menu)
        self.files.itemChanged.connect(self.cell_edited)
        self.files.itemSelectionChanged.connect(self.selection_changed)
        lv.addWidget(self.files, 3)

        # every file that was opened, and nothing else: only these are read
        self.imported_label = QLabel("Imported files")
        self.imported_label.setStyleSheet("font-weight: 600; padding-top: 4px")
        lv.addWidget(self.imported_label)
        self.imported = QTableWidget(0, 3)
        self.imported.setWordWrap(False)
        self.imported.setHorizontalHeaderLabels(["File", "Holds", "Calculation"])
        self.imported.verticalHeader().hide()
        self.imported.verticalHeader().setDefaultSectionSize(24)
        self.imported.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.imported.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.imported.setAlternatingRowColors(True)
        self.imported.setTextElideMode(Qt.ElideMiddle)
        ih = self.imported.horizontalHeader()
        ih.setSectionResizeMode(0, QHeaderView.Interactive)
        self.imported.setColumnWidth(0, 170)
        ih.setSectionResizeMode(1, QHeaderView.Interactive)
        self.imported.setColumnWidth(1, 130)
        ih.setStretchLastSection(True)
        self.imported.setToolTip("The files that were opened. Only these are read.\nRight-click a file to take it out of its calculation.")
        self.imported.cellClicked.connect(self.imported_clicked)
        self.imported.setContextMenuPolicy(Qt.CustomContextMenu)
        self.imported.customContextMenuRequested.connect(self.imported_menu)
        lv.addWidget(self.imported, 2)

        box = QGroupBox("Fluence")
        g = QGridLayout(box)
        self.fluence = QLineEdit(str(self.settings.value("fluence", "")))
        self.fluence.setPlaceholderText("1e16    or several: 1e12; 1e16; 1e18")
        self.fluence.setToolTip("Implanted ions per cm². SRIM calculates for one ion, so the fluence is not in its files.\n"
                                "Several values, separated by semicolons, give one curve each.")
        self.fluence.returnPressed.connect(lambda: self.apply_fluence(True))
        g.addWidget(QLabel("Fluence"), 0, 0)
        g.addWidget(self.fluence, 0, 1)
        g.addWidget(QLabel("ions/cm²"), 0, 2)
        h = QHBoxLayout()
        for text, fn, tip in (("Apply to all", lambda: self.apply_fluence(True), ""), ("Apply to selected", lambda: self.apply_fluence(False), ""),
                              ("From current…", lambda: FluenceDialog(self).exec(), "Beam current, time and area give the fluence.")):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            h.addWidget(b)
        g.addLayout(h, 1, 0, 1, 3)
        lv.addWidget(box)

        box = QGroupBox("Input of the selected calculation")
        v = QVBoxLayout(box)
        self.input = QLabel("Read from TDATA.txt", wordWrap=True)
        v.addWidget(self.input)
        self.layers = QTableWidget(0, 5)
        self.layers.setHorizontalHeaderLabels(["Layer", "Composition\n(at.%)", "Thickness\n(nm)", "Density\n(10²² at/cm³)", "Ed\n(eV)"])
        self.layers.horizontalHeaderItem(4).setToolTip("Displacement energy for the NRT formula. For a compound: 1 / Σ(fraction / Ed), after Ghoniem and Chou.")
        self.layers.verticalHeader().hide()
        self.layers.setAlternatingRowColors(True)
        self.layers.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.layers.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.layers.setFixedHeight(140)
        self.layers.itemChanged.connect(self.layer_edited)
        v.addWidget(self.layers)
        h = QHBoxLayout()
        self.b_same = QPushButton("Same for all calculations")
        self.b_same.setToolTip("Use these thicknesses, densities and Ed for every calculation with the same number of layers.")
        self.b_same.clicked.connect(self.layers_to_all)
        self.b_original = QPushButton("Use file values")
        self.b_original.clicked.connect(self.layers_from_file)
        h.addWidget(self.b_same)
        h.addWidget(self.b_original)
        v.addLayout(h)
        lv.addWidget(box)

        box = QGroupBox("Analysis")
        o = QFormLayout(box)
        self.method = QComboBox()
        for key, name in core.METHODS:
            self.method.addItem(name, key)
        self.method.setToolTip("Standard, for quick and full calculations (Lin et al. 2023):\n"
                               "Tdam = energy absorbed by the target (E2RECOIL) − ionization by recoils (IONIZ) + phonons by ion (PHONON)\n"
                               "dpa = 0.8 · Tdam / (2 · Ed) · fluence / atomic density")
        self.depth = QComboBox()
        for u in pp.DEPTH:
            self.depth.addItem(u, u)
        self.smooth = QSpinBox(minimum=1, maximum=15, singleStep=2)
        self.smooth.setSpecialValueText("Off")
        self.smooth.setSuffix(" bins")
        self.smooth.setToolTip("Moving average for the plots. It never mixes two layers. The tables and the exported data stay as calculated.")
        self.show_layers = QCheckBox("Show the layers in the plots")
        self.show_layers.setChecked(self.settings.value("show_layers", "true") in (True, "true"))
        o.addRow("NRT-dpa from", self.method)
        h = QHBoxLayout()
        for w in (self.depth, QLabel("   Smooth"), self.smooth):
            h.addWidget(w)
        h.addStretch(1)
        h.addWidget(self.show_layers)
        o.addRow("Depth in", h)
        self.method.currentIndexChanged.connect(self.recalculate)
        self.depth.currentIndexChanged.connect(self.depth_changed)
        self.smooth.valueChanged.connect(self.refresh_plot)
        self.show_layers.toggled.connect(lambda on: (self.settings.setValue("show_layers", on), self.refresh_plot()))
        lv.addWidget(box)
        return left

    # ---- right: plots over results --------------------------------------
    def build_right(self):
        self.box = {}

        def choice(name, options, tip=""):
            w = self.box[name] = QComboBox()
            for key, text in options:
                w.addItem(text, key)
            w.setToolTip(tip)
            w.currentIndexChanged.connect(self.refresh_plot)
            return w
        choice("ions", vw.IONS, "Without a fluence only “per ion” is possible.")
        choice("with", (("dpa", "with NRT-dpa"), ("vac", "with vacancies")))
        choice("at", (), "Fluence of the plot")
        choice("vac", vw.VACANCIES)
        choice("loss", vw.LOSS)
        choice("stop", vw.STOP)
        choice("unit", [(u, u) for u, _ in vw.LOSS_UNITS])
        choice("lateral", vw.LATERAL)
        choice("recoils", vw.RECOILS)
        choice("q3d", (), "What the 3D plot shows. TRIM saves these files from its 3D plots; RANGE_3D.txt has the final positions of the ions.")
        choice("lat3d", vw.LATERAL_3D, "The other lateral direction is summed up.")
        choice("style3d", vw.STYLE_3D, "Drag the plot with the mouse to turn it.")
        self.tabs = QTabWidget()
        self.plots = {}
        for key, name in TABS:
            self.plots[key] = Plot()
            self.tabs.addTab(self.plots[key], name)
            self.plots[key].canvas.mpl_connect("resize_event", lambda *_: self.fit.start())
            self.plots[key].bar.properties.connect(lambda: self.open_graph())
            if key == "3d":                              # turned with the mouse: the labels are fitted in again
                self.plots[key].canvas.mpl_connect("button_release_event", lambda *_: self.fit.start())
        self.fit = QTimer(self, singleShot=True, interval=150)
        self.fit.timeout.connect(self.refresh_plot)
        self.tabs.currentChanged.connect(self.tab_changed)
        corner = QWidget()
        ch = QHBoxLayout(corner)
        ch.setContentsMargins(0, 2, 6, 2)
        self.show_label = QLabel("Show")
        ch.addWidget(self.show_label)
        for w in self.box.values():
            ch.addWidget(w)
        row2 = QWidget()
        ch2 = QHBoxLayout(row2)
        ch2.setContentsMargins(0, 0, 6, 2)
        ch2.addStretch(1)
        self.pal = QComboBox()
        self.pal.setIconSize(QSize(76, 16))
        self.pal.setFixedWidth(165)
        self.pal.view().setMinimumWidth(220)
        self.pal.setMaxVisibleItems(32)
        self.pal.setToolTip("Colors for the curves in this plot, in the order of the file list.\nTo color one curve yourself, click its color in the file list.")
        self.spread = QCheckBox("Spread")
        self.spread.setToolTip("On: space the colors evenly over the whole palette (good for a series, e.g. fluence).\nOff: take the colors one after the other.")
        self.reverse = QCheckBox("Reverse")
        self.c_a = ColorButton(self, "a_color", "Ions", "Color of the ions")
        self.c_b = ColorButton(self, "b_color", "Damage", "Color of the damage")
        self.parts = QWidget()                            # what the file separates: elements, or ions and recoils
        self.parts_row = QHBoxLayout(self.parts)
        self.parts_row.setContentsMargins(10, 0, 0, 0)
        self.ticked, self.part_boxes = {"vac": {"Total"}, "ions": {"Ions"}}, None
        ch2.insertWidget(0, self.parts)
        self.fill_palettes(self.settings.value("palette", "Default"))
        self.spread.setChecked(self.settings.value("spread", "false") in (True, "true"))
        self.reverse.setChecked(self.settings.value("reverse", "false") in (True, "true"))
        self.pal.activated.connect(self.palette_chosen)
        for w in (self.spread, self.reverse):
            w.toggled.connect(self.colors_changed)
        self.controls, self.controls2 = corner, row2        # moved into the visible tab

        bottom = QWidget()
        bv = QVBoxLayout(bottom)
        bv.setContentsMargins(0, 4, 0, 0)
        self.note = QLabel(wordWrap=True, textInteractionFlags=Qt.TextSelectableByMouse)
        self.note.setObjectName("note")
        bv.addWidget(self.note)
        self.table = ResultsTable(0, 1)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        bv.addWidget(self.table, 1)
        cr = QHBoxLayout()
        self.which_table = {}
        for key, text in (("runs", "Whole target"), ("layers", "Layer by layer")):
            b = self.which_table[key] = QPushButton(text)
            b.setObjectName("choice")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.clicked.connect(self.fill_table)
            cr.addWidget(b)
        self.which_table["runs"].setChecked(True)
        b = QPushButton("Copy table")
        b.setToolTip("Copy all results, ready to paste into Origin or Excel.")
        b.clicked.connect(lambda: (self.table.copy(True), self.statusBar().showMessage("Results copied", 4000)))
        cr.addStretch(1)
        cr.addWidget(b)
        bv.addLayout(cr)
        vs = QSplitter(Qt.Vertical)
        vs.addWidget(self.tabs)
        vs.addWidget(bottom)
        vs.setSizes([590, 240])
        vs.setCollapsible(0, False)
        return vs

    # ---- menus ----------------------------------------------------------
    def build_menus(self):
        bar = QMenuBar()
        self.strip = TitleStrip(self.windowIcon())
        top = QWidget()
        v = QVBoxLayout(top)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self.strip)
        v.addWidget(bar)
        self.setMenuWidget(top)

        def add(menu, text, fn, key=None, tip=""):
            a = menu.addAction(text)
            a.triggered.connect(lambda *_: fn())
            if key:
                a.setShortcut(key)
            a.setStatusTip(tip)
            return a
        m = bar.addMenu("&File")
        self.a_export = add(m, "&Export…", self.export, QKeySequence.Save, "Figures, data for Origin, PowerPoint, results")
        self.a_origin = add(m, "Open in &Origin", self.open_in_origin, "Ctrl+Shift+G", "The visible plot as a graph in Origin, with its data in a workbook")
        self.a_origin.setVisible(WINDOWS)
        m.addSeparator()
        self.a_remove = add(m, "&Remove selected from list", self.remove, None, "The files themselves are not touched")
        self.a_clear = add(m, "Remove &all from list", self.remove_all, None, "The files themselves are not touched")
        m.addSeparator()
        add(m, "E&xit", self.close, QKeySequence.Quit)

        m = bar.addMenu("&Import")
        add(m, "&Files…", self.open_dialog, QKeySequence.Open, "Any output file of TRIM, or a table of stopping powers of SRIM")
        add(m, "F&older…", self.open_folder, "Ctrl+Shift+O", "All calculations in a folder and its subfolders")
        self.m_recent = m.addMenu("&Recent files")
        self.m_recent.aboutToShow.connect(self.fill_recent)

        m = bar.addMenu("&Edit")
        self.a_copy = add(m, "Copy results &table", lambda: self.table.copy(True), "Ctrl+Shift+C", "Ready to paste into Origin or Excel")
        add(m, "Copy &plot as picture", self.copy_plot, "Ctrl+Shift+P", "The visible plot, at 300 dpi")
        m.addSeparator()
        self.a_legend = add(m, "&Legend text…", lambda: self.edit_legend(self.selected()[0]))
        self.a_color = add(m, "&Color of selected…", lambda: self.color_menu(self.selected(), self.selected()[0]))
        add(m, "All colors from pale&tte", self.reset_colors)

        m = bar.addMenu("&View")
        group = QActionGroup(self)
        self.a_tabs = []
        for i in range(self.tabs.count()):
            a = add(m, self.tabs.tabText(i), lambda i=i: self.tabs.setCurrentIndex(i), f"Ctrl+{i + 1}")
            a.setCheckable(True)
            group.addAction(a)
            self.a_tabs.append(a)
        self.tabs.currentChanged.connect(lambda i: self.a_tabs[i].setChecked(True))
        self.a_tabs[0].setChecked(True)
        m.addSeparator()
        add(m, "&Graph properties…", self.open_graph, "Ctrl+G", "Line, scatter or line + symbol, the symbols and their size, colors and axes")
        add(m, "&Axes…", self.open_axes, "Ctrl+Shift+A", "Range, increment, minor ticks and scale")
        add(m, "All axes a&utomatic", self.reset_axes)
        add(m, "Reset &zoom", lambda: self.visible_plot().bar.home(), "Ctrl+0")

        m = bar.addMenu("&Calculations")
        self.a_join = add(m, "&Join a fine and a coarse calculation…", self.join_runs, None, "Same ion, energy and target: fine depth steps near the surface, coarse ones below")
        self.a_add = add(m, "&Add up several energies…", self.add_runs, None, "One profile from implantations with several energies, each with its own fluence")

        m = bar.addMenu("&Tools")
        add(m, "&Fluence from the beam current…", lambda: FluenceDialog(self).exec(), "Ctrl+K")
        self.a_files = add(m, "SRIM &files of the selected calculation…", lambda: FilesDialog(self, self.current()).exec(), "Ctrl+I", "The text of every file that was read")
        add(m, "My &palettes…", self.edit_palettes)
        m.addSeparator()
        add(m, "&Reset all settings…", self.reset_settings)

        m = bar.addMenu("&Help")
        add(m, "User &manual (PDF)", self.open_manual, None, "Step by step, with pictures and equations")
        add(m, "&User guide", lambda: self.open_guide(), QKeySequence.HelpContents)
        add(m, "How the &values are calculated", lambda: self.open_guide("Calculations"))
        add(m, "&Keyboard shortcuts", self.show_shortcuts)
        m.addSeparator()
        self.a_update = add(m, "&Check for updates…", self.check_updates)
        add(m, "&Report a problem", lambda: QDesktopServices.openUrl(QUrl(f"{SOURCE}/issues")))
        self.a_origin_log = add(m, "Details of the last plot in &Origin…", self.show_origin_log, None, f"What {APP} asked Origin to do. Useful when a plot looks wrong")
        self.a_origin_log.setVisible(WINDOWS)
        self.a_origin_log.setEnabled(False)
        add(m, "&Licenses", self.show_licenses)
        add(m, f"&About {APP}", self.about)
        self.menus = bar

    def show_title(self):
        cur = self.current()
        name = f"{APP} {VERSION} {'64' if sys.maxsize > 2 ** 32 else '32'}-bit"
        if cur is not None:
            name = f"{cur.label} - {cur.folder} - {name}"
        self.setWindowTitle(name)
        self.strip.set_text(name)

    def about_text(self):
        import PySide6
        return (f"<h2 style='margin-bottom:0'>{APP}</h2><p style='margin-top:2px'>Version {VERSION}</p>"
                "<p>Analysis and plotting of ion implantation simulated with SRIM/TRIM: ion distribution, vacancies, NRT-dpa, energy loss, lateral spread, recoils and stopping tables.</p>"
                "<p>Developed by <b>Shahbaz Afzal</b></p>"
                f"<p>{COPYRIGHT}</p><p>Free software under the GNU GPL, version 3. It comes with no warranty. <a href='{SOURCE}'>Source code</a></p>"
                f"<p style='color:#5B6470'>Python {sys.version.split()[0]}, Qt for Python {PySide6.__version__}, Matplotlib {matplotlib.__version__}<br>"
                "Independent software. It reads the files of SRIM, but is not a product of SRIM.com.</p>"
                f"<p>Website: <a href='{WEBSITE}'>{WEBSITE}</a><br>Email: <a href='mailto:{EMAIL}?subject={APP}%20{VERSION}'>{EMAIL}</a></p>")

    def reset_settings(self):
        if QMessageBox.question(self, APP, "Reset colors, axes, figure format and the recent file list to the defaults, and delete your own palettes?\n\n"
                                "The open calculations stay. This cannot be undone.") != QMessageBox.Yes:
            return
        self.settings.clear()
        self.user_palettes, self.axis, ColorPopup.recent = {}, {}, []
        for b in (self.c_a, self.c_b):
            b.set(None)
        self.fill_palettes("Default")
        self.spread.setChecked(False)
        self.reverse.setChecked(False)
        self.reset_colors()

    # ---- files ----------------------------------------------------------
    def dropEvent(self, e):
        paths, folders = [], []
        for u in e.mimeData().urls():
            if not u.toLocalFile():                      # a web address, for example
                continue
            p = Path(u.toLocalFile())
            (folders if p.is_dir() else paths).append(p)
        for d in folders:
            paths += self.srim_files(d)
        self.add_files(paths, folder=bool(folders))

    def open_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Open SRIM files", self.settings.value("dir", ""), "SRIM files (*.txt *.in);;All files (*)")
        self.add_files(files)

    @staticmethod
    def srim_files(folder):
        """Text files (and TRIM.IN) in the folder the user chose and three levels below it"""
        out, top = [], len(Path(folder).parts)
        for d, sub, names in os.walk(folder):
            if len(Path(d).parts) - top >= 3:
                sub.clear()
            out += [Path(d) / n for n in sorted(names) if n.lower().endswith(".txt") or n.lower() == "trim.in"]
        return out

    def open_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Import a folder", self.settings.value("dir", ""))
        if d:
            self.add_files(self.srim_files(d), folder=True)

    def add_files(self, paths, folder=False, remember=True):
        if not paths:
            if folder:
                QMessageBox.information(self, APP, "This folder has no text files.")
            return
        # Only the files picked here and those already in the list are read. A file picked later (VACANCY.txt after RANGE.txt)
        # joins the calculation it belongs to
        picked = list(dict.fromkeys(Path(p).resolve() for p in paths))
        listed = [e for e in self.entries if e.run and not e.run.made_from]
        near = [Path(f).resolve() for e in listed for f in e.run.files.values() if Path(f).resolve().parent in {p.parent for p in picked}]
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            runs, tables, failed = core.load(picked + [f for f in near if f not in picked])
        finally:
            QApplication.restoreOverrideCursor()
        grown = 0
        for r in list(runs):
            mine = {Path(f).resolve() for f in r.files.values()}
            old = next((e for e in listed if {Path(f).resolve() for f in e.run.files.values()} < mine), None)
            if old is not None:                          # more files of a calculation in the list: the same row, now complete
                fresh = copy.deepcopy(r.layers)
                if old.run.layers != old.original and len(old.run.layers) == len(r.layers):
                    r.layers = copy.deepcopy(old.run.layers)           # keep what was changed by hand
                old.original, old.run, old.label = fresh, r, r.label
                runs.remove(r)
                grown += 1
        have = {frozenset(e.run.files.values()) for e in self.entries if e.run and not e.run.made_from} | {e.table["path"] for e in self.entries if e.table}
        start = core.parse_fluences(self.fluence.text()) or []
        new = [Entry(run=r, fluences=start) for r in sorted(runs, key=lambda r: (r.folder, r.energy)) if frozenset(r.files.values()) not in have]
        new += [Entry(table=t) for t in tables if t["path"] not in have]
        same = len(runs) + len(tables) - len(new)
        mine = {p.name for p in picked}
        failed = [f for f in failed if f.split(": ")[0].split(", ")[0] in mine]        # not about the files already in the list
        self.entries = [e for e in self.entries if e.run] + [e for e in new if e.run] + [e for e in self.entries if e.table] + [e for e in new if e.table]
        if remember and (runs or tables or grown):
            self.settings.setValue("dir", str(picked[0].parent))
            them = [str(p) for p in picked]                    # the files picked together, opened together again
            recent = [them] + [x for x in self.recent_files() if x != them]
            self.settings.setValue("recent_files", json.dumps(recent[:10]))
        self.rebuild(select=self.entries.index(new[0]) if new else None)
        if folder:
            if not new and not same and not grown:
                QMessageBox.information(self, APP, "No SRIM or TRIM output files were found in this folder.")
            else:
                self.statusBar().showMessage(f"{len(new)} calculation(s) imported, {len(failed)} other file(s) skipped", 10000)
        elif failed:
            QMessageBox.warning(self, APP, f"{len(failed)} file(s) could not be used:\n\n" + "\n\n".join(failed[:12]))
        elif grown and not new:
            self.statusBar().showMessage(f"{', '.join(sorted(mine))} added to the calculation in the list.", 10000)
        elif same and not new:
            self.statusBar().showMessage("This calculation is already in the list.", 6000)

    def current(self):
        rows = self.selected()
        return self.entries[rows[0]] if rows and rows[0] < len(self.entries) else None

    def remove(self):
        rows = set(self.selected())
        if rows:
            self.entries = [e for i, e in enumerate(self.entries) if i not in rows]
            self.rebuild(select=min(min(rows), len(self.entries) - 1))

    def remove_all(self):
        self.entries = []
        self.rebuild()

    # ---- fluence and layers ---------------------------------------------
    def apply_fluence(self, everything):
        v = core.parse_fluences(self.fluence.text())
        if not v:
            QMessageBox.information(self, APP, "Enter the fluence first." if v == [] else "This is not a fluence. Write it like 1e16, and several values like 1e12; 1e16; 1e18.")
            return
        self.settings.setValue("fluence", self.fluence.text())
        for i in range(len(self.entries)) if everything else self.selected():
            if self.entries[i].run:
                self.entries[i].fluences = list(v)
        self.recalculate()

    def cell_edited(self, item):
        if self.busy:
            return
        e, c = self.entries[item.row()], item.column()
        if c == 0:
            e.use = item.checkState() == Qt.Checked
            self.refresh_view()
        elif c == 2 and e.run:
            v = core.parse_fluences(item.text())
            if v is None:
                self.statusBar().showMessage("Write the fluence like 1e16, and several values like 1e12; 1e16; 1e18.", 6000)
            else:
                e.fluences = v
            self.recalculate()

    def fill_layers(self):
        cur = self.current()
        run = cur.run if cur else None
        self.busy = True
        self.layers.setRowCount(len(run.layers) if run else 0)
        for i, x in enumerate(run.layers if run else ()):
            for c, v in enumerate((x.name, x.formula, show_number(float(f"{x.width / 10:.6g}")), f"{x.n / 1e22:.4g}", "" if x.ed is None else f"{x.ed:.4g}")):
                it = QTableWidgetItem(v)
                if c == 1:
                    it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
                if c > 1:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                it.setToolTip(v)
                self.layers.setItem(i, c, it)
        if run:
            where = "TDATA.txt" if "TDATA" in run.files else "TRIM.IN" if "TRIMIN" in run.files else "the other files, TDATA.txt is missing"
            self.input.setText(f"<b>{run.ion}</b>" + (f" ({run.mass:g} amu)" if run.mass else "") + f", <b>{core.show_energy(run.energy)}</b>" + (f", {run.angle:g}°" if run.angle is not None else "")
                               + f", {run.ions:,.0f} ions, {'quick calculation' if run.quick else 'full cascades'} <span style='color:#5B6470'>(from {where})</span>" if not run.made_from else run.made_from)
        else:
            self.input.setText("<span style='color:#5B6470'>Ion, energy, layers and Ed are read from TDATA.txt</span>")
        self.b_same.setEnabled(bool(run) and sum(bool(e.run) for e in self.entries) > 1)
        self.b_original.setEnabled(bool(run) and run.layers != cur.original)
        self.busy = False

    def layer_edited(self, item):
        if self.busy or not (cur := self.current()) or not cur.run:
            return
        x, c, text = cur.run.layers[item.row()], item.column(), item.text().strip()
        v = to_number(text)
        if c == 0:
            x.name = text or x.name
        elif v is None and not (c == 4 and not text):
            self.statusBar().showMessage("Enter a number greater than 0.", 5000)
        elif c == 2:
            x.width, x.digits = v * 10, 9
        elif c == 3:
            x.n = v * 1e22
        else:
            x.ed = v
        QTimer.singleShot(0, self.recalculate)            # not while the table is still being edited

    def layers_to_all(self):
        cur, n = self.current(), 0
        for e in self.entries:
            if e.run and e is not cur and len(e.run.layers) == len(cur.run.layers):
                e.run.layers = copy.deepcopy(cur.run.layers)
                n += 1
        self.recalculate()
        self.statusBar().showMessage(f"Used for {n} other calculation(s)", 6000)

    def layers_from_file(self):
        cur = self.current()
        cur.run.layers = copy.deepcopy(cur.original)
        self.recalculate()

    # ---- several runs as one --------------------------------------------
    def chosen_runs(self, n):
        rows = [self.entries[i] for i in self.selected() if self.entries[i].run]
        if len(rows) < 2:
            rows = [e for e in self.entries if e.use and e.run]
        if len(rows) < 2 or n and len(rows) != n:
            QMessageBox.information(self, APP, f"Select {'the two' if n else 'two or more'} calculations in the list first (hold Ctrl and click).")
            return None
        return rows

    def join_runs(self):
        if not (rows := self.chosen_runs(2)):
            return
        a, b = (e.run for e in rows)
        try:
            r = core.join(a, b)
            start = float(re.search(r"at ([\d.e+-]+) nm", r.made_from)[1])
            v, ok = QInputDialog.getText(self, APP, "Use the fine calculation down to this depth (nm):", text=f"{start:g}")
            if not ok:
                return
            if (v := to_number(v)) is None:
                raise DataError("The depth must be a number greater than 0.")
            r = core.join(a, b, v * 10)
        except DataError as e:
            QMessageBox.information(self, APP, f"These calculations cannot be joined.\n\n{e}")
            return
        self.insert(Entry(run=r, fluences=rows[0].fluences), rows)

    def add_runs(self):
        if not (rows := self.chosen_runs(None)):
            return
        if any(len(e.fluences) != 1 for e in rows):
            QMessageBox.information(self, APP, "Give each of these calculations exactly one fluence first, in the file list.")
            return
        try:
            r, total = core.add([e.run for e in rows], [e.fluences[0] for e in rows])
        except DataError as e:
            QMessageBox.information(self, APP, f"These calculations cannot be added up.\n\n{e}")
            return
        self.insert(Entry(run=r, fluences=[total]), ())

    def insert(self, e, replaced):
        """A new row for a combined calculation. The parts of a joined one are unticked"""
        for x in replaced:
            x.use = False
        at = sum(bool(x.run) for x in self.entries)
        self.entries.insert(at, e)
        self.rebuild(select=at)

    # ---- calculate and show ---------------------------------------------
    def rebuild(self, select=None):
        self.busy = True
        self.files.setRowCount(len(self.entries))
        for i, e in enumerate(self.entries):
            it = QTableWidgetItem(e.label)
            it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if e.use else Qt.Unchecked)
            files = [f"{p.name}: {WHAT.get(k, '')}" for k, p in e.run.files.items()] if e.run else [e.table["path"].name]
            it.setToolTip("\n".join([str(e.folder), *files, *([e.run.made_from] if e.run and e.run.made_from else [])]))
            self.files.setItem(i, 0, it)
            it = QTableWidgetItem(e.run.mode if e.run else "Stopping")
            it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
            it.setToolTip(("Ion distribution and quick calculation of damage (Kinchin-Pease)" if e.run.quick else "Detailed calculation with full damage cascades") if e.run else "Stopping / Range Tables")
            self.files.setItem(i, 1, it)
            it = QTableWidgetItem()
            if not e.run:
                it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
            self.files.setItem(i, 2, it)
            for c in (3, 4):
                it = QTableWidgetItem()
                it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
                self.files.setItem(i, c, it)
        if select is not None and self.entries:
            self.files.selectRow(max(0, select))
            self.follow()
        self.fill_imported()
        self.busy = False
        self.recalculate()

    def imported_files(self):
        """[(entry, kind, path), ...] in the order of the list of calculations"""
        out = []
        for e in self.entries:
            if e.table:
                out.append((e, "STOPPING", Path(e.table["path"])))
            elif e.run and not e.run.made_from:
                order = list(WHAT)
                out += [(e, k, Path(p)) for k, p in sorted(e.run.files.items(), key=lambda kp: order.index(kp[0]) if kp[0] in order else 99)]
        return out

    def fill_imported(self):
        rows = self.imported_files()
        self.imported.setRowCount(len(rows))
        for i, (e, kind, p) in enumerate(rows):
            for c, text in enumerate((p.name, "stopping table" if kind == "STOPPING" else WHAT.get(kind, kind.lower()), e.label)):
                it = QTableWidgetItem(text)
                it.setToolTip(str(p))
                self.imported.setItem(i, c, it)
        n = len(rows)
        self.imported_label.setText(f"Imported files ({n})" if n else "Imported files")

    def imported_clicked(self, row, _col):
        rows = self.imported_files()
        if row < len(rows) and rows[row][0] in self.entries:
            self.files.selectRow(self.entries.index(rows[row][0]))

    def imported_menu(self, pos):
        rows = self.imported_files()
        r = self.imported.rowAt(pos.y())
        if not 0 <= r < len(rows):
            return
        e, kind, p = rows[r]
        m = QMenu(self)
        m.addAction(f"Remove {p.name}", lambda: self.remove_file(e, kind))
        m.exec(self.imported.viewport().mapToGlobal(pos))

    def remove_file(self, e, kind):
        """Takes one file out of its calculation; the rest is read again from the remaining files only"""
        if e not in self.entries:
            return
        rest = [p for k, p in (e.run.files.items() if e.run else []) if k != kind]
        runs = core.load(rest)[0] if rest else []
        if len(runs) == 1:
            r = runs[0]
            e.original, e.run, e.label = copy.deepcopy(r.layers), r, r.label
            self.rebuild(select=self.entries.index(e))
        else:                                            # nothing left, or a stopping table: the whole row goes
            i = self.entries.index(e)
            self.entries.remove(e)
            self.rebuild(select=min(i, len(self.entries) - 1))

    def follow(self):
        """Stopping tables have a tab of their own"""
        cur = self.current()
        if cur and (cur.table is not None) != (self.tab() == "stop"):
            self.tabs.setCurrentIndex(len(TABS) - 1 if cur.table else 0)

    def recalculate(self, *_):
        self.busy = True
        for i, e in enumerate(self.entries):
            e.calculate(self.method.currentData())
            self.files.item(i, 2).setText("; ".join(core.e_fluence(v) for v in e.fluences) if e.run else "–")
            self.files.item(i, 2).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it = self.files.item(i, 3)
            if e.run and not e.result:
                text, color, tip = "Error", REDTXT, e.error
            elif e.run and not e.fluences:
                text, color, tip = "Needs fluence", AMBER, "Enter the fluence for concentrations and dpa."
            elif e.run and (notes := [n for n in e.result.notes if n != e.run.made_from]):
                text, color, tip = "Check note", AMBER, "\n".join(notes)
            else:
                text, color, tip = "OK", GREEN, ""
            it.setText(text)
            it.setForeground(color)
            it.setToolTip(tip)
        self.busy = False
        self.refresh_view()

    def rows(self):
        """One row per ticked calculation and fluence, with the names for the legend"""
        good, cur = [e for e in self.entries if e.use and e.result], self.current()
        self.name_entries(good)
        out = []
        for e in good:
            many = len(e.fluences) > 1
            for f in e.fluences or [None]:
                part = [e.auto_name] if len(good) > 1 or not many else []
                if many or f and len(good) > 1 and len({x.auto_name for x in good}) < len(good):
                    part.append(vw.tex_fluence(f))
                out.append(Row(e, f, e is cur, ", ".join(part), e.plain_name))
        if cur in good:                                     # the plots of a single run show the selected one
            out.sort(key=lambda r: good.index(r.entry))
        return out

    @staticmethod
    def name_entries(good):
        """The parts that differ: energy, target, mode, folder"""
        def parts(e):
            r = e.run
            target = r.label.partition(", ")[2]
            return [r.label.partition(", ")[0], target, "quick" if r.quick else "full cascades", r.folder.name if r.folder.name != "SRIM Outputs" else r.folder.parent.name]
        every = [parts(e) for e in good]
        keep = [k for k in range(3) if len({p[k] for p in every}) > 1] or [0, 1]
        names = [", ".join(p[k] for k in keep) for p in every]
        if len(set(names)) < len(names):                    # still the same: the folder tells them apart
            tails = [p[3] for p in every]
            names = [t if len(set(tails)) == len(tails) and keep == [0, 1] else f"{n}, {t}" for n, t in zip(names, tails)]
        for e, n in zip(good, names):
            e.auto_name = e.legend_text or pp.shorten(n, 44)
            e.plain_name = e.legend_text or (n if len(good) > 1 else e.label)
            if len(good) == 1 and not e.legend_text:
                e.auto_name = pp.shorten(e.label, 44)

    def stop_rows(self):
        cur = self.current()
        out = []
        for e in self.entries:
            if e.table and e.use:
                r = Row(e, None, e is cur, e.legend_text or pp.shorten(e.label, 34), e.label)
                out.append(r)
        return out

    def tab(self):
        return TABS[self.tabs.currentIndex()][0]

    def options(self, st):
        return {"depth": self.depth.currentData(), "smooth": self.smooth.value(), "a_color": st.a_color, "b_color": st.b_color}

    def colors(self):
        """Colors and axis settings, as arguments for pp.Style."""
        return {"a_color": self.c_a.color, "b_color": self.c_b.color, "axes": self.axis, "marks": self.marks, "depth": self.depth.currentData(),
                "layers": self.show_layers.isChecked()}

    def looks(self, items):
        """(color, line style) of every row"""
        auto = fc.curve_colors(self.palette_now()[1], len(items), self.spread.isChecked(), self.reverse.isChecked())
        alone = [sum(x.entry is i.entry for x in items) == 1 for i in items]
        return [((i.entry.color, "-") if i.entry.color and one else a) + (i.entry.mark,) for i, one, a in zip(items, alone, auto)]

    def pick(self, name):
        return self.box[name].currentData()

    def tab_views(self, tab, st, every=False):
        """[(title, file name, view, looks), ...] of a tab. every: all the figures for the export, not only the visible one"""
        o, rows = self.options(st), self.rows()
        chosen = next((r for r in rows if r.selected), rows[0] if rows else None)
        if chosen:
            chosen = next((r for r in rows if r.entry is chosen.entry and r.fluence == self.pick("at")), chosen)
            chosen.chosen = True
        found = []

        def put(got, title, name):
            if got:
                view, items = got
                view.kind = tab
                free = sum(c.color is None for c in view.curves)         # total and ions are black, the elements take the palette
                auto = iter(fc.curve_colors(self.palette_now()[1], max(1, free), self.spread.isChecked(), self.reverse.isChecked()))
                looks = self.looks(items) if len(view.curves) == len(items) else [(c.color, "-") if c.color else next(auto) for c in view.curves]
                if tab == "stop" and len(view.curves) == 2 * len(items):                            # electronic and nuclear of one table in one color
                    looks = [x for a in self.looks(items) for x in (a, a)]
                found.append((title, name, view, looks))
        if tab == "both":
            for r in rows if every else [chosen] if chosen else []:
                tail = f" {r.label_plain}" * (len({x.entry for x in rows}) > 1) + (f" {core.e_fluence(r.fluence)}" if r.fluence and len(r.entry.fluences) > 1 else "")
                put(vw.overview(r, self.pick("ions"), self.pick("with"), o), f"Ions and damage{tail}", f"Ions_and_damage{tail}")
        elif tab == "ions":
            put(vw.ions_view(rows, self.pick("ions"), o, self.ticked["ions"]), "Ion distribution", "Ion_distribution")
        elif tab == "vac":
            put(vw.vacancy_view(rows, self.pick("vac"), o, self.ticked["vac"]), "Vacancies", "Vacancies")
        elif tab == "dpa":
            put(vw.dpa_view(rows, o), "NRT-dpa", "NRT_dpa")
        elif tab == "loss":
            put(vw.loss_view(rows, self.pick("loss"), self.pick("unit"), o), "Energy loss", "Energy_loss")
        elif tab == "lateral":
            put(vw.lateral_view(rows, self.pick("lateral"), o), dict(vw.LATERAL)[self.pick("lateral")], "Lateral")
        elif tab == "recoils":
            self.read_recoils(rows)
            put(vw.recoil_view(rows, self.pick("recoils"), o), "Recoils", "Recoils")
        elif tab == "3d":
            for r in rows if every else [chosen] if chosen else []:
                tail = f" {r.label_plain}" * (len({x.entry for x in rows}) > 1) + (f" {core.e_fluence(r.fluence)}" if r.fluence and len(r.entry.fluences) > 1 else "")
                for key, name in vw.sources_3d(r.entry.run, r.fluence) if every else [(self.pick("q3d"), "")]:
                    if key:
                        got = vw.surface_view(r, key, self.pick("lat3d"), self.pick("style3d"), getattr(self, "angle_3d", None), o)
                        what = got[0].title if got else ""
                        put(got, f"{what}{tail}", f"{what.replace(' ', '_')}{tail}")
        else:
            for key in [k for k, _ in vw.STOP if k != ("stop" if self.pick("stop") != "stop" else "two")] if every else [self.pick("stop")]:
                title = "Projected range" if key == "range" else "Stopping power"
                put(vw.stopping_view(self.stop_rows(), key, self.pick("unit"), o), title, title.replace(" ", "_"))
        return found

    def read_recoils(self, rows):
        for e in dict.fromkeys(r.entry for r in rows):
            q = e.run.recoils
            if q and "E" not in q and "error" not in q:
                QApplication.setOverrideCursor(Qt.WaitCursor)
                self.statusBar().showMessage(f"Reading {q['path'].name}…")
                try:
                    e.run.recoils = core.read_recoils(q["path"])
                    if e.run.recoils["cut"]:
                        e.result.notes.append(core.cut_note(e.run.recoils))
                except (DataError, OSError) as err:
                    e.run.recoils = {**q, "error": str(err)}
                finally:
                    QApplication.restoreOverrideCursor()
                    self.statusBar().clearMessage()

    def fill_fluences(self):
        """The list of fluences of the run in the overview"""
        rows = self.rows()
        e = next((r.entry for r in rows if r.selected), rows[0].entry if rows else None)
        have, w = e.fluences if e else [], self.box["at"]
        if [w.itemData(i) for i in range(w.count())] != have:
            old = w.currentData()
            w.blockSignals(True)
            w.clear()
            for f in have:
                w.addItem(f"{core.show_fluence(f)} cm⁻²", f)
            w.setCurrentIndex(max(0, have.index(old) if old in have else 0))
            w.blockSignals(False)

    def fill_parts(self, tab):
        """Tick boxes for the elements of the selected calculation. Returns how many curves are ticked"""
        rows = self.rows()
        e = next((r.entry for r in rows if r.selected), rows[0].entry if rows else None)
        if tab not in self.ticked or e is None:
            return 0
        names = [n for n, _ in (vw.vacancy_parts if tab == "vac" else vw.ion_parts)(e.run)]
        now = [n for n in names if n in self.ticked[tab]] or names[:1]
        if self.part_boxes != (tab, names, e.run.ion):
            self.part_boxes = tab, names, e.run.ion
            while self.parts_row.count():
                w = self.parts_row.takeAt(0).widget()
                w.hide()
                w.setParent(None)
                w.deleteLater()
            if len(names) > 1:
                elements = tab == "ions" or not e.run.quick
                self.parts_row.addWidget(QLabel("Vacancies" if not elements else "Elements" if tab == "vac" else "Show"))
                for n in names:
                    c = QCheckBox(n.replace("Displaced ", "").replace("Ions", f"{e.run.ion} ions"))
                    c.setProperty("part", n)
                    c.setToolTip({"Total": "All vacancies", "Ions": "The implanted ions"}.get(n, f"Where the {n[10:]} atoms stopped that were knocked out of their places" if n.startswith("Displaced")
                                 else n if e.run.quick else f"Vacancies that {n} atoms left behind, in all layers"))
                    c.toggled.connect(lambda on, n=n, names=names, tab=tab: self.part_ticked(tab, names, n, on))
                    self.parts_row.addWidget(c)
        for i in range(self.parts_row.count()):
            if isinstance(c := self.parts_row.itemAt(i).widget(), QCheckBox):
                c.blockSignals(True)
                c.setChecked(c.property("part") in now)
                c.blockSignals(False)
        return len(now)

    def part_ticked(self, tab, names, name, on):
        now = {n for n in names if n in self.ticked[tab]} or {names[0]}
        now = now | {name} if on else now - {name}
        self.ticked[tab] = now or {names[0]}                     # one curve always stays
        QTimer.singleShot(0, self.refresh_plot)

    def fill_3d(self):
        """What the 3D tab can show for the calculation chosen in the list; the choice is kept where it can be"""
        rows = self.rows()
        chosen = next((r for r in rows if r.selected), rows[0] if rows else None)
        have = vw.sources_3d(chosen.entry.run, chosen.fluence or (chosen.entry.fluences or [None])[0]) if chosen and chosen.entry.run else []
        w = self.box["q3d"]
        if [w.itemData(i) for i in range(w.count())] == [k for k, _ in have]:
            return
        keep = w.currentData()
        w.blockSignals(True)
        w.clear()
        for k, text in have:
            w.addItem(text, k)
        w.setCurrentIndex(max(0, w.findData(keep)))
        w.blockSignals(False)

    def message(self, tab):
        """Why a tab is empty"""
        if tab == "stop":
            return "Open a table that was saved with “Stopping / Range Tables” in SRIM, or drop it here."
        rows = self.rows()
        if not self.entries:
            return "Open the output files of a TRIM calculation, or drop them here.\nOnly the files you choose are read: pick all that you need.\n\nVACANCY.txt   RANGE.txt   IONIZ.txt   PHONON.txt\nE2RECOIL.txt   NOVAC.txt   LATERAL.txt   TDATA.txt\nRANGE_3D.txt   COLLISON.txt"
        if not rows:
            return "Tick a calculation in the list."
        if tab == "dpa" and not any(r.fluence for r in rows):
            return "Enter the fluence on the left to see the dpa."
        if tab == "dpa":
            return next((n for r in rows for n in r.result.notes if n.startswith("No dpa")), "No dpa for these files.")
        if tab == "recoils":
            why = next((r.entry.run.recoils["error"] for r in rows if r.entry.run.recoils and "error" in r.entry.run.recoils), "")
            return why or "The recoils are in COLLISON.txt. Tick “Collision Details” in the TRIM window before the calculation,\nthen open COLLISON.txt as well."
        if tab == "3d":
            return ("Open the files that TRIM saves from its 3D plots: Range-3D.txt, Vacancy-3D.txt, Displace-3D.txt,\n"
                    "Replace-3D.txt, Recoil-3D.txt, Ioniz-3D.txt or Phonon-3D.txt. RANGE_3D.txt (final positions of the ions) works too.")
        if tab == "lateral" and self.pick("lateral") == "map":
            return "The positions are in RANGE_3D.txt. Tick “Ion Ranges” in the TRIM setup before the calculation,\nthen open RANGE_3D.txt as well."
        need = {"ions": "RANGE.txt", "vac": "VACANCY.txt", "loss": "IONIZ.txt and E2RECOIL.txt", "lateral": "LATERAL.txt", "both": "RANGE.txt and VACANCY.txt"}[tab]
        return f"This plot needs {need}. Open it too: it joins the calculation in the list."

    def selection_changed(self):
        if self.busy:
            return
        self.busy = True
        self.follow()
        self.busy = False
        self.refresh_view()

    def tab_changed(self, *_):
        if not self.busy:
            self.refresh_view()

    def depth_changed(self, *_):
        self.axis = {k: a for k, a in self.axis.items() if k not in ("x", "y3", "lateral", "range")}      # numbers of the old unit
        self.refresh_view()

    def refresh_view(self):
        if self.busy:
            return
        cur, rows = self.current(), self.rows()
        self.fill_layers()
        self.b_export.setEnabled(bool(rows or self.stop_rows()))
        self.b_remove.setEnabled(cur is not None)
        self.busy = True
        used = {}
        for group in (rows, self.stop_rows()):
            for i, (c, *_) in zip(group, self.looks(group)):
                used.setdefault(id(i.entry), []).append(c)
        for i, e in enumerate(self.entries):
            c = used.get(id(e)) or ([e.color] if e.color else [])
            self.files.item(i, 4).setIcon(strip_icon(c[:7], 28, 14) if c else QIcon())
            self.files.item(i, 4).setToolTip("Color when several calculations are plotted together. Click to change.")
        self.busy = False
        self.fill_table()
        notes = [] if cur is None or cur.table else list(cur.result.notes) if cur.result else [cur.error]
        if cur is not None and cur.result:
            if cur.use and self.tab() == "vac" and len({r.entry.run.quick for r in rows}) > 1:
                notes.append("Quick and full calculations are plotted together. Their vacancies are counted in different ways; compare the NRT-dpa instead.")
            top = cur.result.p.get("vac_peak", 0) * max(cur.fluences, default=0)
            if self.tab() in ("both", "vac") and top > 0.1 * cur.result.n.min():
                notes.append(f"Up to {core.show_fluence(top)} vacancies/cm³ in a target with {core.show_fluence(float(cur.result.n.max()))} atoms/cm³: SRIM counts every vacancy ever made "
                             "and ignores recombination. Report it as produced vacancies or as dpa, not as remaining defects.")
            if not cur.fluences:
                notes.insert(0, "Enter the fluence on the left for concentrations in cm⁻³ and dpa. Until then the plots show values for one ion.")
        self.note.setVisible(bool(notes))
        self.note.setText("" if cur is None else f"<b>{cur.label}</b>: " + "<br>".join(notes))
        self.show_title()
        self.refresh_plot()
        for a in (self.a_remove, self.a_legend, self.a_color, self.a_files):
            a.setEnabled(cur is not None)
        self.a_export.setEnabled(self.b_export.isEnabled())
        self.a_clear.setEnabled(bool(self.entries))
        self.a_copy.setEnabled(self.table.rowCount() > 0)
        two = sum(bool(e.run) for e in self.entries) > 1
        self.a_join.setEnabled(two)
        self.a_add.setEnabled(two)

    def fill_table(self, *_):
        make = vw.layer_rows if self.which_table["layers"].isChecked() else vw.run_rows
        heads, rows = make(self.rows(), self.depth.currentData())
        self.table.setColumnCount(len(heads))
        self.table.setHorizontalHeaderLabels(heads)
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, v in enumerate(row):
                it = QTableWidgetItem(vw.show(v))
                if not isinstance(v, str):
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(r, c, it)

    SHOWN = {"both": ("at", "ions", "with"), "ions": ("at", "ions"), "vac": ("at", "vac"), "dpa": (), "loss": ("loss", "unit"), "lateral": ("lateral",), "recoils": ("recoils",), "3d": ("at", "q3d", "lat3d", "style3d"), "stop": ("stop", "unit")}

    def refresh_plot(self, *_):
        if self.busy:
            return
        tab, plot = self.tab(), self.visible_plot()
        self.fill_fluences()
        plot.top.addWidget(self.controls)
        plot.second.addWidget(self.controls2)
        two = tab == "both" or tab == "loss" and self.pick("loss") in ("both", "two") or tab == "stop" and self.pick("stop") == "two" and len(self.stop_rows()) == 1 or tab == "lateral" and self.pick("lateral") == "map" or tab == "3d"
        if tab == "3d":
            self.fill_3d()
        for k, w in self.box.items():
            w.setVisible(k in self.SHOWN[tab] and not (k == "at" and w.count() < 2) and not (k == "unit" and tab == "stop" and self.pick("stop") == "range")
                         and not (k == "lat3d" and self.pick("q3d") != "positions") and not (k == "q3d" and w.count() < 1))
        self.show_label.setVisible(bool(self.SHOWN[tab]))
        ticked = self.fill_parts(tab)                  # also with one fluence, when the "at" box stays hidden
        self.box["at"].setVisible(self.box["at"].count() > 1 and (tab in ("both", "3d") or ticked > 1))
        self.parts.setVisible(tab in self.ticked and self.parts_row.count() > 1)
        self.two_colors = two
        self.c_a.setVisible(two)
        self.c_b.setVisible(two and tab != "lateral")
        self.c_a.setText("Electronic" if tab in ("loss", "stop") else "Surface" if tab == "3d" else "Ions")
        self.c_b.setText("Nuclear" if tab in ("loss", "stop") else "Profile" if tab == "3d" else "Damage")
        st = pp.Style(**{**{k: getattr(pp.SCREEN, k) for k in ("label_pt", "tick_pt", "frame_lw", "line_lw")}, **self.colors()})
        for ax in plot.fig.axes:                       # a 3D plot keeps the angle it was turned to
            if ax.name == "3d":
                self.angle_3d = (ax.elev, ax.azim)
        views = self.tab_views(tab, st)

        def draw(fig):
            _, _, view, looks = views[0]
            pp.draw(fig.add_subplot(), view, st, looks)
            size = plot.scroll.viewport().size()
            points = 72 * plot.canvas.device_pixel_ratio / fig.dpi      # the viewport is in screen units: with display scaling, several pixels each
            pp.finish(fig, st, *(max(150, v) * points for v in (size.width(), size.height())))
            for ax in fig.axes:
                ax.fv_home = ax.get_xlim(), ax.get_ylim()
        plot.fig.set_layout_engine("none")
        plot.redraw(draw, "" if views else self.message(tab), logo=not self.entries)
        self.sync_origin()
        plot.bar.show_state(bool(views), self.graph.axes.set_by_hand())
        if self.graph.isVisible():
            self.graph.sync()

    def files_of(self, kind):
        """The rows of the file list whose curves the visible plot shows"""
        if kind == "stop":
            rows = self.stop_rows()
        elif kind == "both":
            rows = [r for r in self.rows() if getattr(r, "chosen", False)][:1]
        else:
            rows = self.rows()
        return list(dict.fromkeys(r.entry for r in rows))

    def curve_names(self, files):
        return [e.legend_text or e.label for e in files]

    # ---- colors and names -----------------------------------------------
    def edit_legend(self, row):
        e = self.entries[row]
        text, ok = QInputDialog.getText(self, "Legend text", f"Legend text for {e.label}\n(leave empty for automatic):", text=e.legend_text)
        if ok:
            e.legend_text = text.strip()
            self.refresh_view()

    def color_menu(self, rows, at):
        if any(len(self.entries[r].fluences) > 1 for r in rows):
            self.statusBar().showMessage("A calculation with several fluences takes its colors from the palette above the plot.", 6000)
            return

        def pick(c):
            for r in rows:
                self.entries[r].color = c
            self.settings.setValue("recent", json.dumps(ColorPopup.recent))
            self.refresh_view()
        p = ColorPopup(self, self.palette_now(), pick, "From palette")
        rect = self.files.visualItemRect(self.files.item(at, 4))
        p.move(self.files.viewport().mapToGlobal(rect.bottomLeft() + QPoint(0, 2)))
        p.show()

    def row_menu(self, pos):
        rows = self.selected()
        if not rows:
            return
        m = QMenu(self)
        m.addAction("Set color…", lambda: self.color_menu(rows, rows[0]))
        m.addAction("Legend text…", lambda: self.edit_legend(rows[0]))
        m.addAction("SRIM files…", lambda: FilesDialog(self, self.entries[rows[0]]).exec())
        m.addSeparator()
        if len(rows) == 2:
            m.addAction("Join a fine and a coarse calculation…", self.join_runs)
        if len(rows) > 1:
            m.addAction("Add up several energies…", self.add_runs)
            m.addSeparator()
        m.addAction("Remove", self.remove)
        m.exec(self.files.viewport().mapToGlobal(pos))

    # ---- output ---------------------------------------------------------
    def export(self):
        if self.rows() or self.stop_rows():
            ExportDialog(self).exec()

    def origin_style(self):
        """Every graph opens in Origin with the same format: frame of the axes 80 x 60 mm, names 18 pt, numbers 12 pt, frame 2 pt"""
        return pp.Style(frame=True, **self.colors())

    def origin_job(self):
        """The visible plot in plain numbers, in the range that is visible now, always in the same format (origin_style)"""
        st = self.origin_style()
        title, _, view, looks = self.tab_views(self.tab(), st)[0]
        axes = self.visible_plot().fig.axes
        zoom = [None if (ax.get_xlim(), ax.get_ylim()) == getattr(ax, "fv_home", None) else (ax.get_xlim(), ax.get_ylim()) for ax in axes]
        if self.tab() == "stop":
            data = vw.origin_tables([], self.stop_rows())
        else:
            data = vw.origin_tables(self.rows())
        names = [c.label for c in view.curves[:1]] + ([view.right.curves[0].label] if view.right else [])
        page = fo.describe(pp.figure(view, st, looks), title, title.replace("-", " ")[:31], names, zoom)
        return {"name": f"{APP}: {title}", "pages": [page], "sheets": fo.sheets(data)}


def self_test(folder=None):
    """--selftest [FOLDER]: checks the parts of the program, opens the files of tests/made_up.py in this folder and saves every kind of output."""
    import tempfile
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication(sys.argv[:1])
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "out"
        win = Main(QSettings(str(Path(d) / "test.ini"), QSettings.IniFormat))
        for name in ("GUIDE.md", MANUAL, "LICENSE", "THIRD_PARTY_NOTICES.txt", ICON, "assets/start.png", "assets/ionimplantview_logo.png"):
            assert (HERE / name).exists(), f"{name} is missing"
        import ii_send
        if sys.platform == "win32":
            import originpro
            assert originpro.oext and ii_send.installed() in (True, False), "package for Origin"
        assert QSslSocket.supportsSsl(), "no secure connection for the update check"
        import ii_start
        screen = ii_start.StartScreen(app, APP, VERSION, HERE / ICON)
        assert screen.isVisible() and not screen.pixmap().isNull(), "start screen"
        screen.clicked = True
        screen.open(win)
        app.processEvents()

        def fail(*args):
            raise RuntimeError(args[-1])     # no window to click on during a test
        QMessageBox.warning = QMessageBox.information = QMessageBox.question = fail
        files = []
        if folder:
            win.add_files(win.srim_files(folder), folder=True, remember=False)
            assert win.entries, "no calculation found"
            win.fluence.setText("5e15; 1e16")
            win.apply_fluence(True)
            assert {e.run.quick for e in win.entries if e.run} == {True, False} and any(e.table for e in win.entries), "kinds of files"
            sent = 0
            for row in range(len(win.entries)):
                win.files.selectRow(row)
                for i in range(win.tabs.count()):
                    win.tabs.setCurrentIndex(i)
                    app.processEvents()
                    if win.b_origin.isEnabled():
                        json.dumps(win.origin_job(), allow_nan=False)
                        sent += 1
            assert sent > 10, f"only {sent} plots for Origin"
            box = ExportDialog(win)
            for c in (*box.checks.values(), *box.fmt.values()):
                c.setChecked(c.isEnabled())
            box.dpi.setValue(100)
            box.folder.setText(str(out))
            win.exported = lambda *_: None
            box.go()
            files = list(out.iterdir())
            assert len(files) > 40 and all(f.stat().st_size for f in files), f"only {len(files)} files saved"
            assert {f.suffix for f in files} == {".xlsx", ".txt", ".tiff", ".jpg", ".png", ".pdf", ".svg", ".pptx"}
        if sys.stdout:                      # None in a windowed .exe
            print(f"{APP} {VERSION}: self test passed, {len(files)} files")


def main():
    if "--selftest" in sys.argv:
        try:
            self_test(*sys.argv[sys.argv.index("--selftest") + 1:][:1])
        except Exception:                   # a windowed .exe has no console, so keep the reason in a file
            import traceback
            Path(f"{APP.lower()}_selftest.log").write_text(traceback.format_exc(), encoding="utf-8")
            sys.exit(1)
        sys.exit(0)
    app = START.app if START else QApplication(sys.argv)
    app.setApplicationName(APP)
    app.setDesktopFileName("ionimplantview")      # Linux: the menu entry, so the window shows the right icon
    app.setStyle("Fusion")
    app.setPalette(light_palette())
    app.setStyleSheet(QSS)
    win = Main()
    if START:
        START.open(win)
    else:
        win.show()
    if len(sys.argv) > 1:
        win.add_files([p for p in sys.argv[1:] if Path(p).is_file()])
    if "--try-window" in sys.argv:          # for the build: does the window open on this system's real display?
        def done():
            ok = win.isVisible() and win.windowHandle() is not None and win.windowHandle().isExposed()
            print(f"{APP} {VERSION}: window {'shown' if ok else 'NOT shown'} on {app.platformName()}", flush=True)
            app.exit(0 if ok else 1)
        QTimer.singleShot(3000, done)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
