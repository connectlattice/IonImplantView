# SPDX-License-Identifier: GPL-3.0-only
"""python -m unittest discover -s tests"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import numpy as np

import ii_core as core
import made_up

TMP = Path(tempfile.mkdtemp(prefix="ionimplantview_"))
made_up.write_all(TMP)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def one(folder, name="VACANCY.txt"):
    runs, _, failed = core.load([Path(folder) / name])
    assert len(runs) == 1 and not failed, failed
    return runs[0]


class Reading(unittest.TestCase):
    def test_one_file_brings_the_others(self):
        r = one(TMP / "Ne_60keV_full")
        self.assertEqual(set(r.files), {"VACANCY", "RANGE", "IONIZ", "PHONON", "E2RECOIL", "NOVAC", "LATERAL", "TDATA", "COLLISON", "RANGE_3D"})
        self.assertEqual((r.ion, r.energy, r.quick, r.ions, r.angle, r.mass), ("Ne", 60, False, 20000, 7, 20))
        self.assertEqual([x.name for x in r.layers], ["Film A", "Buffer B", "Wafer C"])
        self.assertEqual([round(x.width) for x in r.layers], [600, 300, 3000])          # not the rounded values
        self.assertEqual(len(r.positions), 1500)
        self.assertTrue(one(TMP / "Ne_60keV_quick").quick)

    def test_displacement_energy(self):
        r = one(TMP / "Ne_60keV_full")
        self.assertAlmostEqual(r.layers[0].ed, 1 / (0.5 / 30 + 0.5 / 28))
        self.assertAlmostEqual(r.layers[2].ed, 1 / (0.4 / 25 + 0.6 / 28))

    def test_several_runs_in_one_folder(self):
        d = TMP / "mixed"
        d.mkdir()
        for src, tag in (("Ne_60keV_full", "S1"), ("Ne_30keV_full", "S2")):
            for k in ("VACANCY", "RANGE", "IONIZ", "TDATA"):
                shutil.copy(TMP / src / f"{k}.txt", d / f"{k}_{tag}.txt")
        runs, _, failed = core.load(sorted(d.iterdir()))
        self.assertEqual((sorted(r.energy for r in runs), failed), ([30, 60], []))
        self.assertTrue(all(len(r.files) == 4 for r in runs))

    def test_same_header_twice(self):
        d = TMP / "twice"
        made_up.calculation(d, seed=1)
        for p in list(d.glob("*.txt")):
            p.rename(d / f"{p.stem}_A.txt")
        made_up.calculation(TMP / "other", seed=2)
        for p in (TMP / "other").glob("*.txt"):
            shutil.copy(p, d / f"{p.stem}_B.txt")
        runs, _, failed = core.load([*d.iterdir()])
        self.assertEqual((len(runs), failed), (2, []))
        for r in runs:
            self.assertEqual(len({p.stem[-1] for p in r.files.values()}), 1, r.files)

    def test_decimal_comma_and_names(self):
        d = TMP / "comma"
        d.mkdir()
        for p in (TMP / "Ne_60keV_quick").glob("*.txt"):
            (d / f"ab12-{p.name}").write_bytes(p.read_bytes().replace(b"0.", b"0,").replace(b"5.", b"5,") if p.stem == "RANGE" else p.read_bytes())
        r = one(d, "ab12-VACANCY.txt")
        np.testing.assert_allclose(r.t["RANGE"], one(TMP / "Ne_60keV_quick").t["RANGE"])

    def test_bad_files_are_explained(self):
        d = TMP / "bad"
        d.mkdir()
        (d / "notes.txt").write_text("hello")
        good = (TMP / "Ne_60keV_full" / "VACANCY.txt").read_bytes()
        (d / "VACANCY.txt").write_bytes(good[:len(good) - 1500] + b"\r\n100010.E-03  1.0")
        (d / "TRANSMIT.txt").write_text("=== SRIM-2013.00 ===\n File of TRANSMITted Ions \n")
        runs, _, failed = core.load([*d.iterdir()])
        self.assertEqual((len(runs), len(failed)), (0, 3), failed)

    def test_stopping(self):
        _, tables, failed = core.load([TMP / "Neon in Film A.txt"])
        t = tables[0]
        self.assertEqual((t["ion"], t["label"], t["rows"].shape, failed), ("Ne", "Film A", (40, 6), []))
        self.assertAlmostEqual(t["rows"][0, 0], 10)
        self.assertAlmostEqual(t["rows"][-1, 0], 10000)
        self.assertAlmostEqual(t["rows"][0, 1], 0.6 * 10 ** 0.5 / (1 + 10 / 9000) * 55, delta=0.1)

    def test_recoils(self):
        for quick in (False, True):
            p = TMP / f"c{quick}.txt"
            per_ion = made_up.collisions(p, quick=quick)
            q = core.read_recoils(p)
            self.assertEqual((len(q["E"]), q["ions"], set(q["atom"])), (3600, 300, {"Zn", "O"}))
            self.assertAlmostEqual(q["vac"].sum() / q["ions"], per_ion)


class Building(unittest.TestCase):
    def test_build_script_finds_the_version(self):
        import re
        import ii_about
        root = Path(__file__).resolve().parent.parent
        line = (root / "tools/build_windows.ps1").read_text(encoding="utf-8")
        file, pattern = re.search(r"Select-String -Path (\S+) -Pattern '([^']+)'", line).groups()
        found = re.search(pattern, (root / file).read_text(encoding="utf-8"), re.M)
        self.assertIsNotNone(found, f"{file} holds no version number")
        self.assertEqual(found[1], ii_about.VERSION)


class Calculating(unittest.TestCase):
    def test_nrt_by_hand(self):
        """One bin, every step written out"""
        r = core.Run(None, quick=False, edges=np.array([0.0, 10.0]), binding=2.0, layers=[core.Layer("F", 10, 8e22, None, [("Zn", 0.5), ("O", 0.5)])], atoms=[("Zn", 30, 2), ("O", 20, 2)])
        r.t = {"E2RECOIL": np.array([[2.0, 0.9, 1.1]]), "IONIZ": np.array([[10.0, 0.6]]), "PHONON": np.array([[0.2, 1.4]]), "VACANCY": np.array([[0.01, 0.03, 0.04]])}
        core.set_displacement(r)
        self.assertAlmostEqual(r.layers[0].ed, 24)                             # 1 / (0.5/30 + 0.5/20)
        q = core.process(r)
        self.assertEqual(q.method, "e2r")
        self.assertAlmostEqual(core.damage_energy(r)[0], 0.9 + 1.1 - 0.6 + 0.2)
        self.assertAlmostEqual(q.dpa1[0] * 1e16 / (0.8 * 1.6 / 48 * 1e8 * 1e16 / 8e22), 1)
        self.assertAlmostEqual(core.damage_energy(r, "bal")[0], 1.4 + 0.07 * 2)
        self.assertAlmostEqual(core.vacancies(r)[0], 0.07)                     # without the knock-ons
        r.quick = True
        self.assertAlmostEqual(core.vacancies(r)[0], 0.08)

    def test_whole_profiles(self):
        for quick in (False, True):
            made = made_up.calculation(TMP / f"p{quick}", quick=quick, seed=9)
            r = one(TMP / f"p{quick}")
            q = core.process(r)
            self.assertEqual((q.method, q.notes), ("e2r", []))
            inside = np.ones(100, bool)
            np.testing.assert_allclose(q.dpa1[inside], (made["nrt"] * 1e8 / made["n"])[inside], rtol=2e-3)
            np.testing.assert_allclose(r.centre, made["x"], atol=0.02)
            np.testing.assert_allclose(r.t["RANGE"][:, 0], made["range"], rtol=1e-3)
            self.assertAlmostEqual(q.p["Rp"], 900, delta=25)
            self.assertAlmostEqual(q.p["stopped"] + q.p["back"] + q.p["through"], 100, delta=1.5)

    def test_layers_add_up(self):
        q = core.process(one(TMP / "Ne_60keV_full"))
        self.assertAlmostEqual(sum(d["stopped"] for d in q.layers), q.p["stopped"], 6)
        self.assertAlmostEqual(sum(d["vac"] for d in q.layers), q.p["displaced"], 6)
        self.assertAlmostEqual(sum(d["file_vac"] for d in q.layers), q.p["vacancies"], 6)

    def test_bin_across_a_border(self):
        r = one(TMP / "Ne_60keV_full")
        r.layers[0].width, r.layers[1].width = 610, 290                       # 10 Å into a bin of 25 Å
        s = core.shares(r)
        np.testing.assert_allclose(s.sum(axis=0), 1)
        self.assertAlmostEqual(s[0][24], 0.4, 3)
        q = core.process(r)
        self.assertAlmostEqual(q.n[24], 0.4 * r.layers[0].n + 0.6 * r.layers[1].n, delta=1e19)
        self.assertAlmostEqual(sum(d["vac"] for d in q.layers), q.p["displaced"], 6)

    def test_missing_files(self):
        d = TMP / "less"
        made_up.calculation(d, skip=("TDATA", "E2RECOIL"))
        q = core.process(one(d))
        self.assertEqual(q.method, "vac")
        self.assertTrue(any("TDATA" in n for n in q.notes) and any("too high" in n for n in q.notes))
        d = TMP / "least"
        made_up.calculation(d, skip=("TDATA", "VACANCY", "IONIZ", "PHONON", "E2RECOIL", "LATERAL", "NOVAC"))
        q = core.process(one(d, "RANGE.txt"))
        self.assertIsNone(q.dpa1)
        self.assertTrue(any(n.startswith("No dpa") for n in q.notes))

    def test_join(self):
        fine, coarse = one(TMP / "Fine"), one(TMP / "Ne_60keV_full")
        r = core.join(coarse, fine)
        self.assertEqual(r.made_from[:16], "Joined at 90 nm:")
        self.assertTrue((np.diff(r.edges) > 0).all())
        a, b = core.process(fine), core.process(r)
        self.assertAlmostEqual(b.layers[0]["mean_dpa"] / a.layers[0]["mean_dpa"], 1, 6)
        self.assertAlmostEqual(r.total(r.t["RANGE"][:, 0], 900.1), coarse.total(coarse.t["RANGE"][:, 0], 900.1), delta=1e-3 * coarse.total(coarse.t["RANGE"][:, 0]))
        with self.assertRaises(core.DataError):
            core.join(coarse, one(TMP / "Ne_30keV_full"))
        with self.assertRaises(core.DataError):
            core.join(coarse, one(TMP / "Ne_60keV_quick"))

    def test_add(self):
        runs = [one(TMP / f"Ne_{k}keV_full") for k in (30, 60, 100)]
        r, total = core.add(runs, [1e15, 2e15, 3e15])
        self.assertAlmostEqual(total, 6e15)
        for col in ("RANGE", "VACANCY", "IONIZ"):
            want = sum(f * x.total(x.t[col][:, 0]) for f, x in zip((1e15, 2e15, 3e15), runs))
            self.assertAlmostEqual(r.total(r.t[col][:, 0]) * total / want, 1, 6)
        self.assertAlmostEqual(core.process(r).p["displaced"] * total / sum(f * core.process(x).p["displaced"] for f, x in zip((1e15, 2e15, 3e15), runs)), 1, 2)

    def test_fluences(self):
        self.assertEqual(core.parse_fluences("5e15; 1.78×10^16, 5*10¹⁶ ions/cm²"), [5e15, 1.78e16, 5e16])
        self.assertEqual((core.parse_fluences(""), core.parse_fluences("5e15 x"), core.parse_fluences("-1")), ([], None, None))
        self.assertEqual(core.parse_fluences("1e12, 1E16; 1e+18"), [1e12, 1e16, 1e18])
        for v in (1e12, 1e16, 1.78e16, 1e18):
            self.assertEqual(core.parse_fluences(core.e_fluence(v)), [v])
        self.assertEqual(core.e_fluence(1.78e16), "1.78e16")
        self.assertEqual([core.show_fluence(v) for v in (1e15, 1.78e16)], ["10¹⁵", "1.78 × 10¹⁶"])
        for v in (5e15, 1.78e17):
            self.assertEqual(core.parse_fluences(core.show_fluence(v)), [v])

    def test_smoothing_keeps_layers_apart(self):
        y = np.r_[np.ones(10), 5 * np.ones(10)]
        np.testing.assert_allclose(core.smooth(y, 5, np.r_[np.zeros(10), np.ones(10)]), y)


class Window(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app
        cls.app = app
        cls.q = app.QApplication.instance() or app.QApplication([])
        cls.said = []
        app.QMessageBox.warning = app.QMessageBox.information = lambda *a: cls.said.append(a[-1])

    def window(self, *names, fluence="5e15"):
        w = self.app.Main(self.app.QSettings(tempfile.mktemp(".ini", dir=TMP), self.app.QSettings.IniFormat))
        self.said.clear()
        w.add_files([TMP / n for n in names], remember=False)
        if fluence:
            w.fluence.setText(fluence)
            w.apply_fluence(True)
        w.show()
        self.q.processEvents()
        return w

    def test_plots_show_the_numbers(self):
        w = self.window("Ne_60keV_full/VACANCY.txt", fluence="5e15; 1e16")
        r, res = w.entries[0].run, w.entries[0].result
        st = w.saved_style()
        ions, vac, dpa = (w.tab_views(k, st)[0][2] for k in ("ions", "vac", "dpa"))
        np.testing.assert_allclose(ions.curves[1].y, r.t["RANGE"][:, 0] * 1e16)
        np.testing.assert_allclose(vac.curves[0].y, core.vacancies(r) * 1e8 * 5e15)
        np.testing.assert_allclose(dpa.curves[1].y, res.dpa1 * 1e16)
        np.testing.assert_allclose(dpa.curves[0].x, r.centre / 10)
        self.assertEqual((ions.ylabel, ions.yunit, dpa.ylabel), ("[Ne]", "cm⁻³", "NRT-dpa"))

    def test_elements_can_be_ticked(self):
        w = self.window("Ne_60keV_full/VACANCY.txt", fluence="5e15; 1e16")
        r, st = w.entries[0].run, w.saved_style()
        w.tabs.setCurrentIndex(2)
        boxes = lambda: {c.text(): c for c in w.parts.findChildren(self.app.QCheckBox)}

        def click(name):
            boxes()[name].click()
            self.q.processEvents()
        self.assertEqual(list(boxes()), ["Total", "Zn", "O", "Mg", "Ga"])
        for name in ("O", "Ga"):
            click(name)
        v = w.tab_views("vac", st)[0][2]
        self.assertEqual([c.label for c in v.curves], ["Total", "O", "Ga"])                      # one fluence, several elements
        np.testing.assert_allclose(v.curves[1].y, r.t["VACANCY"][:, [2, 4, 6]].sum(axis=1) * 1e8 * 5e15)      # oxygen of all layers
        w.box["at"].setCurrentIndex(1)
        np.testing.assert_allclose(w.tab_views("vac", st)[0][2].curves[2].y, r.t["VACANCY"][:, 5] * 1e8 * 1e16)
        click("Total")
        click("Ga")
        v = w.tab_views("vac", st)[0][2]
        self.assertEqual((len(v.curves), v.ylabel), (2, "V$_{O}$"))                              # one element, every fluence
        click("O")
        self.assertTrue(boxes()["Total"].isChecked())                                             # never empty
        self.assertAlmostEqual(sum(y.sum() for _, y in __import__("ii_views").vacancy_parts(r)[1:]) / core.vacancies(r).sum(), 1)
        w.tabs.setCurrentIndex(1)
        self.assertEqual(list(boxes()), ["Ne ions", "Zn", "O", "Mg", "Ga"])
        click("Zn")
        self.assertEqual([c.label for c in w.tab_views("ions", st)[0][2].curves], ["Ne ions", "Displaced Zn"])
        w = self.window("Ne_60keV_quick/VACANCY.txt")                                           # one fluence: the boxes are there too
        w.tabs.setCurrentIndex(2)
        self.assertEqual(w.box["at"].count(), 1)
        self.assertEqual([c.text() for c in w.parts.findChildren(self.app.QCheckBox)], ["Total", "By ions", "By recoils"])

    def test_two_axes_for_the_energy_loss(self):
        w = self.window("Ne_60keV_full/VACANCY.txt", "Neon in Film A.txt")
        r = w.entries[0].run
        for tab, left, right in (("loss", r.t["IONIZ"][:, 0] * 0.01, r.t["E2RECOIL"][:, 0] * 0.01), ("stop", *(w.entries[1].table["rows"][:, k] * 0.01 for k in (1, 2)))):
            v = w.tab_views(tab, w.saved_style())[0][2]
            self.assertEqual((v.ylabel, v.right.ylabel, v.yunit), ("S$_{e}$", "S$_{n}$", "keV/nm"))
            np.testing.assert_allclose(v.curves[0].y, left)
            np.testing.assert_allclose(v.right.curves[0].y, right)

    def test_without_fluence(self):
        w = self.window("Ne_60keV_quick/RANGE.txt", fluence="")
        self.assertEqual(w.files.item(0, 3).text(), "Needs fluence")
        self.assertFalse(w.tab_views("dpa", w.saved_style()))
        self.assertEqual(w.tab_views("ions", w.saved_style())[0][2].yunit, "% nm⁻¹")
        for i in range(w.tabs.count()):
            w.tabs.setCurrentIndex(i)

    def test_editing(self):
        w = self.window("Ne_60keV_full/VACANCY.txt")
        before = w.entries[0].result.p["dpa_peak"]
        w.layers.item(0, 4).setText("58")
        w.layers.item(1, 4).setText("55")
        self.q.processEvents()
        self.assertAlmostEqual(w.entries[0].run.layers[0].ed, 58)
        self.assertLess(w.entries[0].result.p["dpa_peak"], before)
        w.layers_from_file()
        self.assertAlmostEqual(w.entries[0].result.p["dpa_peak"], before)
        w.files.item(0, 2).setText("2e15; 4e15")
        self.assertEqual(w.entries[0].fluences, [2e15, 4e15])
        self.assertEqual(w.table.rowCount(), 2)
        w.which_table["layers"].click()
        self.assertEqual(w.table.rowCount(), 6)

    def test_combining(self):
        w = self.window("Ne_30keV_full/VACANCY.txt", "Ne_60keV_full/VACANCY.txt", "Ne_100keV_full/VACANCY.txt")
        w.files.clearSelection()
        w.add_runs()
        self.assertEqual((len(w.entries), w.entries[-1].fluences), (4, [1.5e16]))
        w = self.window("Fine/VACANCY.txt", "Ne_60keV_full/VACANCY.txt")
        self.app.QInputDialog.getText = lambda *a, text="", **k: (text, True)
        w.join_runs()
        self.assertEqual((len(w.entries), [e.use for e in w.entries]), (3, [False, False, True]))
        w = self.window("Ne_60keV_quick/VACANCY.txt", "Ne_60keV_full/VACANCY.txt")
        w.add_runs()
        self.assertIn("quick", self.said[-1])

    def test_export(self):
        from openpyxl import load_workbook
        from PIL import Image
        w = self.window("Ne_60keV_full/VACANCY.txt", "Ne_60keV_quick/VACANCY.txt", "Neon in Film A.txt", fluence="5e15; 1e16")
        d = self.app.ExportDialog(w)
        for c in d.checks.values():
            c.setChecked(c.isEnabled())
        d.folder.setText(str(TMP / "out"))
        w.exported = lambda *a: None
        d.go()
        out = TMP / "out"
        for name in ("Ion_distribution.tiff", "Vacancies.tiff", "NRT_dpa.tiff"):
            with Image.open(out / name) as im:
                im.load()
            self.assertEqual((im.size, tuple(round(float(v)) for v in im.info["dpi"])), ((1889, 1417), (600, 600)))
        import ii_export
        import ii_plots as pp
        st = w.saved_style()
        st.dpi = 72                                                                  # drawn fine, then reduced
        _, _, view, looks = w.tab_views("dpa", st)[0]
        self.assertEqual(ii_export.Picture(pp.figure(view, st, looks), st.dpi).pixels().size, (226, 170))
        wb = load_workbook(out / "Origin_data.xlsx")
        ws = wb.worksheets[0]
        self.assertEqual(ws.max_row, 103)                                          # the whole depth, 100 bins and 3 rows of names
        heads = [c.value for c in ws[1]]
        k = [i for i, h in enumerate(heads) if h == "NRT-dpa"][0]
        self.assertAlmostEqual(ws.cell(50, k + 1).value / (w.entries[0].result.dpa1[46] * 5e15), 1, 6)
        rb = load_workbook(out / "Results.xlsx")
        self.assertEqual(rb.sheetnames, ["Runs", "Layers", "Method"])
        self.assertEqual((rb["Runs"].max_row, rb["Layers"].max_row), (5, 13))

    def test_plot_size_with_display_scaling(self):
        import ii_plots as pp
        w = self.window("Ne_60keV_full/VACANCY.txt", "Ne_30keV_full/VACANCY.txt", fluence="5e15; 1e16")
        plot, seen, finish = w.visible_plot(), [], pp.finish
        plot.canvas._set_device_pixel_ratio(1.5)                    # what Windows does at 150 %
        pp.finish = lambda fig, st, wide, high: (seen.append((wide, high)), finish(fig, st, wide, high))
        try:
            w.refresh_plot()
        finally:
            pp.finish = finish
        size = plot.scroll.viewport().size()
        self.assertEqual(plot.fig.dpi, 150)
        self.assertAlmostEqual(seen[-1][0], max(150, size.width()) * 72 / 100)      # not two thirds of it
        self.assertAlmostEqual(seen[-1][1], max(150, size.height()) * 72 / 100)

    def test_legend_never_covers_anything(self):
        import ii_plots as pp
        from legends import problems
        from matplotlib.figure import Figure
        w = self.window("Ne_60keV_full/VACANCY.txt", "Ne_30keV_full/VACANCY.txt")
        checked = 0
        for ticked in (True, False):
            w.entries[1].use = ticked
            for n in (2, 5, 8):
                w.fluence.setText("; ".join(f"{(k + 1) * 1.11e15:.3g}" for k in range(n)))
                w.apply_fluence(True)
                for log in (False, True):
                    w.axis = {k: pp.Axis(alt=True) for k in ("ions", "vacancies", "dpa")} if log else {}
                    for tab in ("ions", "vac", "dpa"):
                        for wide in (80, 160):
                            st = w.saved_style()
                            st.width_mm, st.height_mm = wide, wide * 0.75
                            _, _, view, looks = w.tab_views(tab, st)[0]
                            self.assertEqual(problems(pp.figure(view, st, looks)), [], (ticked, n, log, tab, wide))
                            checked += 1
        self.assertEqual(checked, 72)

        # the same on the screen, whose few pixels round small letters up
        w.entries[1].use = True
        for dpi in (96, 100, 150):
            for n in (2, 5, 8):
                w.fluence.setText("; ".join(f"{(k + 1) * 1.11e15:.3g}" for k in range(n)))
                w.apply_fluence(True)
                for tab in ("ions", "vac", "dpa"):
                    for wide in (80, 160):
                        st = w.saved_style()
                        _, _, view, looks = w.tab_views(tab, st)[0]
                        fig = Figure(figsize=(wide / 25.4, wide * 0.75 / 25.4), dpi=dpi)
                        pp.draw(fig.add_subplot(), view, st, looks)
                        pp.finish(fig, st, wide / 25.4 * 72, wide * 0.75 / 25.4 * 72)
                        self.assertEqual(problems(fig), [], ("screen", dpi, n, tab, wide))
                        fig.set_dpi(300)                                             # "Copy plot as picture"
                        self.assertEqual(problems(fig), [], ("copied", dpi, n, tab, wide))

    def test_origin(self):
        import ii_send
        import pretend_origin
        op = pretend_origin.load()
        if op is None:
            self.skipTest("originpro is not installed")
        op.po.Attach()
        pretend_origin.APP.version = 10.15
        w = self.window("Ne_60keV_full/VACANCY.txt", "Neon in Film A.txt", fluence="5e15; 1e16")
        for i, (key, _) in enumerate(self.app.TABS):
            w.files.selectRow(1 if key == "stop" else 0)
            w.tabs.setCurrentIndex(i)
            self.q.processEvents()
            job = json.loads(json.dumps(w.origin_job(), allow_nan=False))
            out = ii_send.send(job, op)
            self.assertEqual((out["ok"], out["failed"]), (True, []), f"{key}: {out['error']}{out['log']}")
        w.tabs.setCurrentIndex(3)
        job = w.origin_job()
        out = ii_send.send(job, op)
        layer = pretend_origin.APP.Pages[-1].Layers[0]
        np.testing.assert_allclose(layer.DataPlots[-1].y, w.entries[0].result.dpa1 * 1e16, rtol=1e-9)
        self.assertEqual({t.name: t.Text for t in layer.GraphObjects}["YL"], "NRT-dpa")


if __name__ == "__main__":
    unittest.main()
