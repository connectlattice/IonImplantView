# SPDX-License-Identifier: GPL-3.0-only
"""Makes ../IonImplantView_Manual.pdf from manual.tex, with fresh pictures of the made-up data in tests/made_up.py.
Needs XeLaTeX (TeX Live). Run it on Linux:  python manual/make_manual.py"""
import datetime
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR="2")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
os.chdir(HERE)
Path("img").mkdir(exist_ok=True)
sys.argv = sys.argv[:1]
import app as A
import ii_start
import made_up

q = A.QApplication([])
q.setStyle("Fusion")
q.setPalette(A.light_palette())
q.setStyleSheet(A.QSS)
D = Path(tempfile.mkdtemp()) / "Data"
made_up.write_all(D)
A.QMessageBox.warning = A.QMessageBox.information = lambda *a: print("MESSAGE", a[-1])


def new(*names, fluence="5e15; 1e16; 2e16"):
    w = A.Main(A.QSettings(tempfile.mktemp(".ini"), A.QSettings.IniFormat))
    w.resize(1400, 820)
    old = w.show_title

    def title():
        old()
        w.strip.set_text(w.windowTitle().replace(str(D), r"C:\Data").replace("/", "\\"))
    w.show_title = title
    w.add_files([f for n in names for f in sorted((D / n).parent.iterdir()) if f.is_file()], remember=False)     # every file of the calculation, picked together
    if names and fluence:
        w.fluence.setText(fluence)
        w.apply_fluence(True)
    w.show()
    return w


def shot(name, x):
    for _ in range(12):
        q.processEvents()
        A.QTimer.singleShot(30, (loop := __import__("PySide6.QtCore", fromlist=["QEventLoop"]).QEventLoop()).quit)
        loop.exec()
    x.grab().save(f"img/{name}.png")


ii_start.picture(A.APP, A.VERSION, ROOT / A.ICON, 2.0).save("img/start.png")
shutil.copy(ROOT / "assets/ionimplantview_logo.png", "img/logo.png")
w = new("Ne_60keV_full/VACANCY.txt")
shot("main", w)
w.tabs.setCurrentIndex(1)
shot("ions", w.tabs)
w.tabs.setCurrentIndex(2)
w.ticked["vac"] = {"Total", "Zn", "O"}
w.refresh_plot()
shot("elements", w.tabs)
w.tabs.setCurrentIndex(3)
shot("dpa", w.tabs)
w.tabs.setCurrentIndex(4)
shot("loss", w.tabs)
w.tabs.setCurrentIndex(6)
shot("recoils", w.tabs)
w.tabs.setCurrentIndex([k for k, _ in A.TABS].index("3d"))
w.box["q3d"].setCurrentIndex(w.box["q3d"].findData("MAP_IONS"))
w.refresh_plot()
shot("map3d", w.tabs)
w.tabs.setCurrentIndex(3)
w.open_graph()
w.graph.type_buttons["both"].click()
w.graph.each.click()
shot("symbols", w.tabs)
shot("graph", w.graph)
w.graph.reset()
w.graph.close()
d = A.ExportDialog(w)
d.folder.setText(r"C:\Data\Ne_60keV_full\Results")
d.show()
shot("export", d)
d.close()
w.close()
w = new("Ne_30keV_full/VACANCY.txt", "Ne_60keV_full/VACANCY.txt", "Ne_100keV_full/VACANCY.txt", fluence="1e15")
for i, f in enumerate((1.2e15, 2.4e15, 5e15)):
    w.entries[i].fluences = [f]
w.recalculate()
w.files.clearSelection()
w.add_runs()
w.tabs.setCurrentIndex(1)
shot("add", w)
w.close()

d = datetime.date.today()
for _ in range(3):                      # contents and references need several runs
    out = subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", "-jobname=IonImplantView_Manual", rf"\def\ver{{{A.VERSION}}}\def\when{{{d:%B %Y}}}\input{{manual.tex}}"],
                         capture_output=True, text=True, errors="replace")
    if out.returncode:
        sys.exit(out.stdout[-3000:])
print([x for x in out.stdout.splitlines() if "Overfull" in x or "undefined" in x or "Missing character" in x], out.stdout.split("Output written")[-1][:60])
shutil.move("IonImplantView_Manual.pdf", ROOT / "IonImplantView_Manual.pdf")
for x in ("aux", "log", "out", "toc"):
    Path(f"IonImplantView_Manual.{x}").unlink(missing_ok=True)
shutil.rmtree("img")
