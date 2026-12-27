# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Shahbaz Afzal and the IonImplantView contributors
"""From calculated runs to plots and tables: which curves, names and units belong together."""
from __future__ import annotations

import numpy as np

import ii_core as core
from ii_plots import DEPTH, Curve, View

IONS = (("conc", "Concentration (cm⁻³)"), ("at", "Atomic percent (at.%)"), ("ppm", "Parts per million (ppm)"), ("raw", "Per ion (% per nm)"))
VACANCIES = (("cm", "Concentration (cm⁻³)"), ("nm", "Per ion and nm"))
LOSS = (("two", "Electronic and nuclear, 2 Y axes"), ("both", "Electronic and nuclear, 1 Y axis"), ("se", "Electronic (ions)"), ("sn", "Nuclear (to recoils)"), ("rec", "Ionization by recoils"), ("ph", "Phonons"), ("tdam", "Damage energy"))
LOSS_UNITS = (("keV/nm", 0.01), ("eV/nm", 10.0), ("eV/Å", 1.0), ("keV/µm", 10.0))          # from eV/Å
LATERAL = (("range", "Lateral range"), ("straggle", "Lateral straggling"), ("radial", "Radial range"), ("map", "Final positions of the ions"))
RECOILS = (("pka", "Energy spectrum"), ("number", "Share of recoils above T"), ("vac", "Share of vacancies from recoils above T"))
STOP = (("two", "Electronic and nuclear, 2 Y axes"), ("stop", "Electronic and nuclear, 1 Y axis"), ("range", "Projected range"))
LATERAL_3D = (("y", "Lateral Y"), ("z", "Lateral Z"))
STYLE_3D = (("surface", "Surface"), ("wire", "Wire frame"))
CELLS_3D = (60, 40)                    # depth and lateral cells for the final positions of RANGE_3D.txt
# what the 3D tab can show: key, name, file it needs. "dpa" needs the fluence
SOURCES_3D = (("MAP_IONS", "Ions", "Range-3D.txt"), ("MAP_VACANCIES", "Vacancies", "Vacancy-3D.txt"), ("MAP_VACANCIES:dpa", "dpa from vacancies", "Vacancy-3D.txt"),
              ("MAP_DISPLACEMENTS", "Displacements", "Displace-3D.txt"), ("MAP_DISPLACEMENTS:dpa", "dpa from displacements", "Displace-3D.txt"),
              ("MAP_REPLACEMENTS", "Replacements", "Replace-3D.txt"), ("MAP_RECOILS", "Recoils", "Recoil-3D.txt"),
              ("MAP_IONIZATION", "Ionization", "Ioniz-3D.txt"), ("MAP_PHONONS", "Phonons", "Phonon-3D.txt"), ("positions", "Ions, from final positions", "RANGE_3D.txt"))


def tex_fluence(v):
    e = int(np.floor(np.log10(v) + 1e-9))
    m = f"{v / 10.0 ** e:.4g}"
    if m == "10":
        m, e = "1", e + 1
    return ("" if m == "1" else f"{m} × ") + f"10$^{{{e}}}$ cm$^{{-2}}$"


def groups(r):
    """Number of the layer that fills most of each bin"""
    return core.shares(r).argmax(axis=0)


def end_of(items):
    """The depth (Å) up to which there is something to see"""
    far = 0
    for r in items:
        for k in ("RANGE", "VACANCY", "IONIZ"):
            if k in r.t:
                y = np.cumsum(r.t[k].sum(axis=1) * r.width)
                if y[-1] > 0:
                    last = r.edges[1:][np.searchsorted(y, 0.9995 * y[-1])]
                    far = max(far, r.edges[-1] if last > 0.85 * r.edges[-1] else last * 1.12)
    return far or max(r.edges[-1] for r in items)


def _layers(r, unit):
    b = r.borders.copy()
    b[-1] = max(b[-1], r.edges[-1])
    k = DEPTH[unit]
    return [(x.name, b[i] * k, b[i + 1] * k) for i, x in enumerate(r.layers)]


def _same_target(runs):
    key = {tuple((x.name, round(x.width, 1)) for x in r.layers[:-1]) + (r.layers[-1].name,) for r in runs}
    return len(key) == 1


def _depth_view(items, curves, y, ylabel, yunit, o):
    runs = [i.result.run for i in items]
    return View(curves, "x", "Depth", y, ylabel, o["depth"], yunit, _layers(runs[0], o["depth"]) if _same_target(runs) else [],
                xlim=(min(r.edges[0] for r in runs) * DEPTH[o["depth"]], end_of(runs) * DEPTH[o["depth"]]))


def ion_values(res, what, fluence, y=None):
    y = res.run.t["RANGE"][:, 0] if y is None else y
    if what == "raw":
        return y * 1e-8 * 10 * 100
    c = y * fluence
    return c if what == "conc" else core.percent(c, res.n) * (1 if what == "at" else 1e4)


def vacancy_values(res, what, fluence, v=None):
    v = core.vacancies(res.run) if v is None else v
    return v * 1e8 * fluence if what == "cm" else v * 10


def vacancy_parts(r):
    """[(name, vacancies per Å and ion), ...]: everything that VACANCY.txt separates"""
    if "VACANCY" not in r.t:
        return []
    v = r.t["VACANCY"]
    return [("Total", core.vacancies(r)), *([("By ions", v[:, 0]), ("By recoils", v[:, 1])] if r.quick else combine(atom_names(r), v[:, 1:]))]


def ion_parts(r):
    """[(name, (atoms/cm³)/(ions/cm²)), ...]: the ions, and for full cascades where the displaced atoms of every element stopped"""
    if "RANGE" not in r.t:
        return []
    t = r.t["RANGE"]
    out = [("Ions", t[:, 0])]
    names = atom_names(r, t.shape[1] - 1)
    if not r.quick and t.shape[1] > 1 and t[:, 1:].any():
        out += [(f"Displaced {n}", y) for n, y in combine(names, t[:, 1:])]
    return out


def choose_parts(items, find, ticked):
    """Rows and names to draw. One name: a curve for every run and fluence. Several names: the chosen run at one fluence"""
    first = next((i for i in items if i.chosen), next((i for i in items if i.selected), items[0]))
    have = [n for n, _ in find(first.result.run)]
    names = [n for n in have if n in ticked] or have[:1]
    if len(names) > 1:
        return [first], names
    return [i for i in items if names[0] in dict(find(i.result.run))], names


def atom_names(r, n=None):
    n = r.t["VACANCY"].shape[1] - 1 if n is None else n
    by_layer = [s for x in r.layers for s, _ in x.elements]
    names = by_layer if len(by_layer) == n else [a[0] for a in r.atoms] if len(r.atoms) == n else [f"Atom {i + 1}" for i in range(n)]
    return names


def combine(names, columns):
    """An element that is in several layers has several columns: one curve"""
    out = {}
    for n, c in zip(names, columns.T):
        out[n] = out.get(n, 0) + c
    return list(out.items())


def loss_values(res, key):
    t = res.run.t
    if key == "tdam":
        d = core.damage_energy(res.run)
        return d if d is not None else core.damage_energy(res.run, "bal")
    kind, col = {"se": ("IONIZ", 0), "rec": ("IONIZ", 1), "sn": ("E2RECOIL", 0), "ph": ("PHONON", None)}[key]
    if kind not in t:
        return None
    return t[kind].sum(axis=1) if col is None else t[kind][:, col]


def _smooth(y, res, o):
    return core.smooth(y, o["smooth"], groups(res.run))


def _symbol(items):
    ions = {i.result.run.ion for i in items}
    return ions.pop() if len(ions) == 1 else "Ions"


def _part_curves(items, find, ticked, value, o):
    """(rows, curves, names)"""
    items, names = choose_parts(items, find, ticked)
    k, curves = DEPTH[o["depth"]], []
    for i in items:
        got = dict(find(i.result.run))
        for n in names:
            label = i.label if len(names) == 1 else n
            curves.append(Curve(label, i.result.run.centre * k, _smooth(value(i, got[n]), i.result, o), "#1E2329" if len(names) > 1 and n in ("Total", "Ions") else None))
    return items, curves, names


def ions_view(items, what, o, ticked=("Ions",)):
    """items: rows with .result, .fluence and .label. ticked: names of ion_parts"""
    items = [i for i in items if "RANGE" in i.result.run.t]
    if not any(i.fluence for i in items):
        what = "raw"
    items = [i for i in items if what == "raw" or i.fluence]
    if what == "raw":
        items = _once(items)
    if not items:
        return None
    items, curves, names = _part_curves(items, ion_parts, ticked, lambda i, y: ion_values(i.result, what, i.fluence, y), o)
    s = _symbol(items) if names == ["Ions"] else names[0].split()[-1] if len(names) == 1 else "C" if what == "conc" else "Atoms"
    label, unit = {"conc": (f"[{s}]" if len(names) == 1 else "Atoms", "cm⁻³"), "at": (s, "at.%"), "ppm": (s, "ppm"), "raw": (s, "% nm⁻¹")}[what]
    for c, n in zip(curves, names if len(names) > 1 else ()):
        c.label = f"{items[0].result.run.ion} ions" if n == "Ions" else n
    v = _depth_view(items, curves, "ions", label, unit, o)
    v.title = "Implanted ions"
    return v, items


def _once(items):
    """Without fluence all rows of one run are the same curve"""
    out = {}
    for i in items:
        out.setdefault(id(i.entry), i)
    return [i.plain() for i in out.values()]


def vacancy_view(items, what, o, ticked=("Total",)):
    """ticked: names of vacancy_parts"""
    items = [i for i in items if "VACANCY" in i.result.run.t]
    if not any(i.fluence for i in items):
        what = "nm"
    items = [i for i in items if what == "nm" or i.fluence]
    if what == "nm":
        items = _once(items)
    if not items:
        return None
    items, curves, names = _part_curves(items, vacancy_parts, ticked, lambda i, y: vacancy_values(i.result, what, i.fluence, y), o)
    one = names[0] if len(names) == 1 and names[0] not in ("Total", "By ions", "By recoils") else ""
    v = _depth_view(items, curves, "vacancies", f"V$_{{{one}}}$" if one else "N$_{v}$", "cm⁻³" if what == "cm" else "ion⁻¹ nm⁻¹", o)
    v.title = f"Vacancies {names[0]}" if len(names) == 1 and names[0] != "Total" else "Vacancies"
    return v, items


def dpa_view(items, o):
    items = [i for i in items if i.result.dpa1 is not None and i.fluence]
    if not items:
        return None
    k = DEPTH[o["depth"]]
    v = _depth_view(items, [Curve(i.label, i.result.run.centre * k, _smooth(i.result.dpa1 * i.fluence, i.result, o)) for i in items], "dpa", "NRT-dpa", "", o)
    v.title = "NRT-dpa"
    return v, items


def overview(item, ions, damage, o):
    """Ions, and dpa or vacancies, of one run in one plot"""
    a = ions_view([item], ions, o)
    b = dpa_view([item], o) if damage == "dpa" else None
    b = b or vacancy_view([item], "cm", o)
    if not a or not b:
        return a or b
    a, b = a[0], b[0]
    a.curves[0].label, b.curves[0].label = f"{item.result.run.ion} ions", b.title
    a.curves[0].color = o["a_color"]
    b.curves[0].color = o["b_color"]
    a.right = b
    a.title = "Ions and damage"
    return a, [item]


def loss_view(items, key, unit, o):
    items = _once(items)
    k, f = DEPTH[o["depth"]], dict(LOSS_UNITS)[unit]
    if key in ("both", "two"):
        i = next((i for i in items if i.selected), items[0] if items else None)
        have = [(q, loss_values(i.result, q)) for q in ("se", "sn")] if i else []
        curves = [Curve({"se": "Electronic", "sn": "Nuclear"}[q], i.result.run.centre * k, _smooth(y * f, i.result, o), o["a_color"] if q == "se" else o["b_color"])
                  for q, y in have if y is not None]
        items = [i]
    else:
        have = [(i, loss_values(i.result, key)) for i in items]
        items = [i for i, y in have if y is not None]
        curves = [Curve(i.label, i.result.run.centre * k, _smooth(y * f, i.result, o)) for i, y in have if y is not None]
    if not curves:
        return None
    if key == "two" and len(curves) == 2:
        v = _depth_view(items, curves[:1], "loss", "S$_{e}$", unit, o)
        v.right = _depth_view(items, curves[1:], "nuclear", "S$_{n}$", unit, o)
        v.title = "Energy loss"
        return v, items
    label = {"two": "S", "both": "S", "se": "S$_{e}$", "sn": "S$_{n}$", "rec": "S$_{e}$, recoils", "ph": "Phonons", "tdam": "T$_{dam}$"}[key]
    v = _depth_view(items, curves, "loss", label, unit, o)
    v.title = "Energy loss"
    return v, items


def lateral_view(items, key, o):
    items = _once(items)
    k = DEPTH[o["depth"]]
    if key == "map":
        i = next((i for i in items if i.selected and i.result.run.positions is not None), next((i for i in items if i.result.run.positions is not None), None))
        if i is None:
            return None
        p = i.result.run.positions * k
        p = p[:20000]
        v = _depth_view([i], [Curve(i.label, p[:, 0], p[:, 1], o["a_color"], marker=True)], "y3", "y", o["depth"], o)
        v.xlim, v.zero = (min(0, p[:, 0].min()), p[:, 0].max() * 1.05), False
        v.title = "Final positions"
        return v, [i]
    items = [i for i in items if "LATERAL" in i.result.run.t]
    if not items:
        return None
    col = {"range": 0, "straggle": 1, "radial": 2}[key]
    curves = []
    for i in items:
        r = i.result.run
        y = r.t["LATERAL"][:, col]
        ok = y > 0                                       # 0 means that no ion stopped there
        curves.append(Curve(i.label, r.centre[ok] * k, y[ok] * k))
    v = _depth_view(items, curves, "lateral", {"range": "Lateral range", "straggle": "Lat. straggling", "radial": "Radial range"}[key], o["depth"], o)
    v.title = "Lateral spread"
    return v, items


def moments(x):
    """Range, straggle, skewness and kurtosis of the depths x, as TRIM gives them (kurtosis 3 for a Gaussian)"""
    x = np.asarray(x, float)
    m = x.mean()
    s = x.std()
    return {"range": m, "straggle": s, "skewness": float(((x - m) ** 3).mean() / s ** 3) if s else 0.0,
            "kurtosis": float(((x - m) ** 4).mean() / s ** 4) if s else 0.0}


def sources_3d(run, fluence=None):
    """[(key, name shown), ...] that the 3D tab can show for this run"""
    have = set(run.maps) | ({"positions"} if run.positions is not None and len(run.positions) else set())
    return [(k, f"{name} ({file})") for k, name, file in SOURCES_3D if k.split(":")[0] in have and (fluence or not k.endswith(":dpa"))]


def _weighted_moments(x, w):
    w = np.clip(np.asarray(w, float), 0, None)
    if w.sum() <= 0:
        return {"range": 0.0, "straggle": 0.0, "skewness": 0.0, "kurtosis": 0.0}
    m = (x * w).sum() / w.sum()
    s = np.sqrt(((x - m) ** 2 * w).sum() / w.sum())
    return {"range": m, "straggle": s, "skewness": float(((x - m) ** 3 * w).sum() / w.sum() / s ** 3) if s else 0.0,
            "kurtosis": float(((x - m) ** 4 * w).sum() / w.sum() / s ** 4) if s else 0.0}


def density_at(run, x):
    """Atoms/cm³ of the layer at the depths x (Å)"""
    tops = np.cumsum([0.0] + [lay.width for lay in run.layers]) + (run.edges[0] if run.edges is not None else 0)
    n = np.array([lay.n for lay in run.layers] or [np.nan])
    return n[np.clip(np.searchsorted(tops, x, side="right") - 1, 0, len(n) - 1)]


def surface_numbers(run, source="positions", fluence=None, lateral="y"):
    """Cells of depth and position across the beam, and what they hold. Lengths in Å.

    From a 3D file of TRIM, the numbers are those of the file; from RANGE_3D.txt, the final positions are counted in cells.
    Either way the cells of one depth add up to the depth profile. With a fluence they become concentrations (or dpa).
    Returns None if the run does not have it.
    """
    key, _, dpa = source.partition(":")
    if key == "positions":
        p = run.positions
        if p is None or not len(p) or not run.ions:
            return None
        x, y = p[:, 0], p[:, 1 if lateral == "y" else 2]
        lo, hi = min(0.0, float(x.min())), float(x.max()) * 1.02 or 1.0
        wide = float(np.percentile(np.abs(y), 99.5)) * 1.1 or (hi - lo) / 4
        nx, ny = CELLS_3D
        xe, ye = np.linspace(lo, hi, nx + 1), np.linspace(-wide, wide, ny + 1)
        per = 1 / (run.ions * (xe[1] - xe[0]) * 1e-8)                    # count to (atoms/cm³)/(atoms/cm²)
        z, profile = np.histogram2d(x, y, [xe, ye])[0] * per, np.histogram(x, xe)[0] * per
        xc, yc, what, cell = (xe[:-1] + xe[1:]) / 2, (ye[:-1] + ye[1:]) / 2, "ions", (xe[1] - xe[0], ye[1] - ye[0])
        stats, count, total = moments(x), len(x), None
    else:
        m = run.maps.get(key)
        if m is None:
            return None
        xc = np.asarray(m["x"], float)
        z, yc, what = np.asarray(m["z"], float), np.asarray(m["y"], float), m["what"]
        profile = z.sum(axis=1)
        cell = (xc[1] - xc[0] if len(xc) > 1 else m["spacing"], m["spacing"])
        stats, count = (_weighted_moments(xc, profile) if what in ("ions", "recoils") else None), None
        total = float(profile.sum() * cell[0])               # per ion, over the whole target
    per_ion = what in ("vacancies", "displacements", "replacements", "ionization", "phonons")       # per Å and ion
    if dpa and fluence:
        k = 1e8 * fluence / density_at(run, xc)
        z, profile, unit = z * k[:, None], profile * k, ""
    elif fluence:
        f = fluence * (1e8 if per_ion else 1)
        z, profile = z * f, profile * f
        unit = "eV cm⁻³" if what in ("ionization", "phonons") else "cm⁻³"
    else:
        unit = "eV Å⁻¹ ion⁻¹" if what in ("ionization", "phonons") else "Å⁻¹ ion⁻¹" if per_ion else "(atoms/cm³)/(atoms/cm²)"
    return {"x": xc, "y": yc, "z": z, "profile": profile, "cell": cell, "moments": stats, "n": count, "what": what, "unit": unit,
            "dpa": bool(dpa and fluence), "total": total}


def surface_view(item, source, lateral, style, angle, o):
    """3D plot of one run, like the ones TRIM shows"""
    r = item.result.run
    s = surface_numbers(r, source, item.fluence, lateral)
    if s is None:
        return None
    k, unit = DEPTH[o["depth"]], o["depth"]
    what = s["what"]
    name = ("dpa" if s["dpa"] else f"[{r.ion}]" if what == "ions" and item.fluence else f"{r.ion} ions" if what == "ions"
            else what.capitalize())
    v = View([Curve(f"{name}, depth profile", s["x"] * k, s["profile"], o["b_color"])], "x", "Depth", "ions", name, unit, s["unit"])
    v.title = "3D " + ("dpa" if s["dpa"] else what)
    lines = []
    if s["moments"]:
        m = s["moments"]
        lines += [f"{'Ion range' if what == 'ions' else 'Mean depth'} = {m['range'] * k:.4g} {unit}", f"Straggle = {m['straggle'] * k:.4g} {unit}",
                  f"Skewness = {m['skewness']:.3f}", f"Kurtosis = {m['kurtosis']:.3f}"]
    if s["total"] is not None and what not in ("ions", "recoils"):
        lines.append(f"{what.capitalize()} per ion = {s['total']:.4g}" + (" eV" if what in ("ionization", "phonons") else ""))
    lines.append(f"Cells: {s['cell'][0] * k:.3g} × {s['cell'][1] * k:.3g} {unit}" + (f", {s['n']:,} ions" if s["n"] else ""))
    v.surface = {"x": s["x"] * k, "y": s["y"] * k, "z": s["z"], "style": style, "angle": angle, "color": o["a_color"], "line": o["b_color"],
                 "ylabel": f"Lateral {lateral.upper()}" if source == "positions" else "Lateral", "note": "\n".join(lines)}
    return v, [item]


def surface_table(run, source="positions", lateral="y"):
    """The cells of a 3D plot for Origin, per ion as in the file: depth, the depth profile, then one column for every lateral cell (nm)"""
    s = surface_numbers(run, source, None, lateral)
    if s is None:
        return []
    zunit = s["unit"].replace("³", "^3").replace("²", "^2").replace("⁻¹", "^-1")
    cols = [("Depth", "nm", "middle of the cell", s["x"] / 10), ("Depth profile", zunit, "sum across the beam", s["profile"])]
    cols += [(f"Lateral = {y / 10:.4g} nm", zunit, "", s["z"][:, j]) for j, y in enumerate(s["y"])]
    return cols


def recoil_view(items, key, o):
    items = [i for i in _once(items) if i.result.run.recoils and "E" in i.result.run.recoils]
    if not items:
        return None
    curves = []
    if key == "pka":
        i = next((i for i in items if i.selected), items[0])
        q = i.result.run.recoils
        lo, hi = np.floor(np.log10(q["E"].min()) * 10) / 10, np.ceil(np.log10(q["E"].max()) * 10) / 10
        bins = np.logspace(lo, hi, max(2, int(round((hi - lo) * 10)) + 1))
        x = np.sqrt(bins[1:] * bins[:-1])
        for name in dict.fromkeys(["", *sorted(set(q["atom"]))]):
            e = q["E"] if not name else q["E"][q["atom"] == name]
            y = np.histogram(e, bins)[0] / q["ions"]
            if name and len(set(q["atom"])) == 1:
                continue
            curves.append(Curve(name or "All recoils", x[y > 0], y[y > 0], None if name else "#1E2329"))
        items = [i]
    else:
        for i in items:
            q = i.result.run.recoils
            at = np.argsort(q["E"])[::-1]
            w = q["vac"][at] if key == "vac" else np.ones(len(at))
            y = 100 * np.cumsum(w) / w.sum()
            pick = np.unique(np.linspace(0, len(at) - 1, 600).astype(int))
            curves.append(Curve(i.label, q["E"][at][pick], y[pick]))
    v = View(curves, "T", "T", "pka" if key == "pka" else "share", {"pka": "Recoils per ion", "number": "Recoils above T", "vac": "Vacancies above T"}[key], "eV",
             "" if key == "pka" else "%", title="Recoils")
    return v, items


def stopping_view(tables, key, unit, o):
    """tables: rows with .label and .entry.table"""
    if not tables:
        return None
    curves = []
    for i in tables:
        q = i.entry.table["rows"]
        many = len(tables) > 1
        if key in ("stop", "two"):
            f = dict(LOSS_UNITS)[unit]
            curves += [Curve(f"{i.label}, electronic" if many else "Electronic", q[:, 0], q[:, 1] * f), Curve(f"{i.label}, nuclear" if many else "Nuclear", q[:, 0], q[:, 2] * f, ls=(0, (4, 1.5)))]
        else:
            k = DEPTH[o["depth"]]
            curves += [Curve(i.label if many else "Range", q[:, 0], q[:, 3] * k)]
            if not many:
                curves += [Curve("Straggling", q[:, 0], q[:, 4] * k, ls=(0, (4, 1.5))), Curve("Lateral straggling", q[:, 0], q[:, 5] * k, ls=(0, (1.2, 1.2)))]
    if key == "two":
        def side(part, y, label, color):
            if len(tables) == 1:
                part[0].color, part[0].ls = o[color], "-"
            for c, t in zip(part, tables):
                c.label = t.label
            return View(part, "E", "Ion energy", y, label, "keV", unit, title="Stopping")
        v = side(curves[::2], "stop", "S$_{e}$", "a_color")
        v.right = side(curves[1::2], "nstop", "S$_{n}$", "b_color")
        return v, tables
    v = View(curves, "E", "Ion energy", key, "S" if key == "stop" else "R$_{p}$", "keV", unit if key == "stop" else o["depth"], title="Stopping and range")
    return v, tables


# --------------------------------------------------------------------------
# Tables
# --------------------------------------------------------------------------
def run_rows(items, unit="nm"):
    """(headers, rows) of the results table: one row per run and fluence"""
    k = DEPTH[unit]
    heads = ["Run", "Fluence\n(cm⁻²)", "Peak ions\n(cm⁻³)", "Peak ions\n(at.%)", f"at depth\n({unit})", "Peak vacancies\n(cm⁻³)", "Peak\nNRT-dpa", f"at depth\n({unit})",
             f"Range Rp\n({unit})", f"Straggling ΔRp\n({unit})", "Vacancies\nper ion", "Backscattered\n(%)", "Transmitted\n(%)", "Skewness", "Kurtosis", "Mode", "Ions\ncalculated", "NRT-dpa from",
             "Ionization, ions\n(%)", "Ionization, recoils\n(%)", "Vacancies, ions\n(%)", "Vacancies, recoils\n(%)", "Phonons, ions\n(%)", "Phonons, recoils\n(%)"]
    rows = []
    for i in items:
        r, p, f = i.result.run, i.result.p, i.fluence
        peak = None
        if f and "RANGE" in r.t:
            peak = float(core.percent(r.t["RANGE"][:, 0] * f, i.result.n).max())

        def g(key, scale=1.0):
            return p[key] * scale if key in p else None
        rows.append([i.label_plain, f, g("ion_peak", f) if f else None, peak, g("ion_at", k), g("vac_peak", f) if f else None, g("dpa_peak", f) if f else None, g("dpa_at", k),
                     g("Rp", k), g("dRp", k), g("vacancies"), g("back"), g("through"), g("skew"), g("kurt"), r.mode, None if r.made_from.startswith("Sum") else r.ions,
                     {"vac": "VACANCY.txt", "e2r": "Damage energy", "bal": "Phonons", None: ""}[i.result.method],
                     *(g(x) for x in ("ion_el", "rec_el", "ion_vac", "rec_vac", "ion_ph", "rec_ph"))])
    return heads, rows


def layer_rows(items, unit="nm"):
    k = DEPTH[unit]
    heads = ["Run", "Layer", f"From\n({unit})", f"To\n({unit})", "Atomic density\n(cm⁻³)", "Ed\n(eV)", "Ions stopped\n(%)", "Vacancies\nper ion", "Se, average\n(keV/nm)", "Sn, average\n(keV/nm)",
             "Fluence\n(cm⁻²)", "Ions in layer\n(cm⁻²)", "Ions, average\n(at.%)", "Vacancies, average\n(cm⁻³)", "NRT-dpa,\naverage", "NRT-dpa,\nhighest"]
    rows = []
    for i in items:
        f = i.fluence
        for d in i.result.layers:
            x = d["layer"]

            def g(key, scale=1.0):
                return d[key] * scale if key in d else None
            rows.append([i.label_plain, x.name, d["from"] * k, d["to"] * k, x.n, x.ed, g("stopped"), g("file_vac"), g("se", 0.01), g("sn", 0.01), f, g("stopped", 0.01 * f) if f else None,
                         core.percent(d["mean_ion"] * f, x.n) if f and "mean_ion" in d else None, g("mean_vac", f) if f else None, g("mean_dpa", f) if f else None, g("max_dpa", f) if f else None])
    return heads, rows


def show(v):
    """A number for the table on the screen"""
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    a = abs(v)
    return "0" if a == 0 else core.show_fluence(v) if a >= 1e6 else f"{v:.0f}" if a >= 1000 else f"{v:.4g}" if a >= 1e-3 else f"{v:.3e}"


def origin_tables(items, stops=()):
    """[(sheet, [(long name, unit, comment, values), ...]), ...]: everything over the whole depth, one sheet per run"""
    out, names = [], set()
    runs = {}
    for i in items:
        runs.setdefault(id(i.entry), []).append(i)
    for rows in runs.values():
        res = rows[0].result
        r = res.run
        c = [("Depth", "nm", "middle of the bin", r.centre / 10)]
        with_f = [i for i in rows if i.fluence]
        if "RANGE" in r.t:
            c.append((f"{r.ion} per ion", "%/nm", "", ion_values(res, "raw", 0)))
            for q, unit in (("conc", "cm^-3"), ("at", "at.%")):
                c += [(r.ion, unit, f"{i.fluence:g} cm^-2", ion_values(res, q, i.fluence)) for i in with_f]
            c += [(n, "cm^-3", f"{i.fluence:g} cm^-2", y * i.fluence) for i in with_f for n, y in ion_parts(r)[1:]]
        if res.vac is not None:
            c.append(("NRT displacements", "1/(nm ion)", {"vac": "from VACANCY.txt", "e2r": "from the damage energy", "bal": "from phonons and binding energy"}[res.method], res.vac * 10))
            c += [("NRT-dpa", "", f"{i.fluence:g} cm^-2", res.dpa1 * i.fluence) for i in with_f]
        if "VACANCY" in r.t:
            v = r.t["VACANCY"]
            if r.quick:
                c += [("Vacancies by ions", "1/(nm ion)", "", v[:, 0] * 10), ("Vacancies by recoils", "1/(nm ion)", "", v[:, 1] * 10)]
            else:
                c += [(f"Vacancies {n}", "1/(nm ion)", "", y * 10) for n, y in combine(atom_names(r), v[:, 1:])]
                c.append(("Knock-ons", "1/(nm ion)", "", v[:, 0] * 10))
            if not r.quick:
                c += [(f"Vacancies {n}", "cm^-3", f"{i.fluence:g} cm^-2", vacancy_values(res, "cm", i.fluence, y)) for i in with_f for n, y in combine(atom_names(r), v[:, 1:])]
            c.append(("Vacancies, total", "1/(nm ion)", "", core.vacancies(r) * 10))
            c += [("Vacancies", "cm^-3", f"{i.fluence:g} cm^-2", vacancy_values(res, "cm", i.fluence)) for i in with_f]
        if "NOVAC" in r.t:
            c.append(("Replacements", "1/(nm ion)", "", r.t["NOVAC"][:, 0] * 10))
        for key, name in (("se", "Se, electronic"), ("sn", "Sn, nuclear"), ("rec", "Ionization by recoils"), ("ph", "Phonons"), ("tdam", "Damage energy")):
            if (y := loss_values(res, key)) is not None:
                c.append((name, "keV/nm", "", y * 0.01))
        if "LATERAL" in r.t:
            c += [(n, "nm", "0: no ion stopped here", r.t["LATERAL"][:, j] / 10) for j, n in enumerate(("Lateral range", "Lateral straggling", "Radial range", "Radial straggling")) if j < r.t["LATERAL"].shape[1]]
        out.append((sheet_name(rows[0].label_plain if len(runs) > 1 else "Profiles", names), c))
        q = r.recoils
        if q and "E" in q and (got := recoil_view([rows[0]], "pka", {})):
            v = got[0]
            cc = []
            for x in v.curves:
                cc += [("Recoil energy", "eV", x.label, x.x), ("Recoils per ion", "", x.label, x.y)]
            out.append((sheet_name("Recoils" if len(runs) == 1 else f"Recoils {rows[0].label_plain}", names), cc))
        for key, _ in sources_3d(r):                       # the cells of the 3D plots, per ion as in the files
            name = dict((k, n) for k, n, _ in SOURCES_3D)[key]
            out.append((sheet_name(f"3D {name}" if len(runs) == 1 else f"3D {name} {rows[0].label_plain}", names), surface_table(r, key)))
    for i in stops:
        q = i.entry.table["rows"]
        out.append((sheet_name(f"Stopping {i.label_plain}", names), [("Ion energy", "keV", "", q[:, 0]), ("Se, electronic", "keV/nm", "", q[:, 1] * 0.01), ("Sn, nuclear", "keV/nm", "", q[:, 2] * 0.01),
                    ("Projected range", "nm", "", q[:, 3] / 10), ("Straggling", "nm", "", q[:, 4] / 10), ("Lateral straggling", "nm", "", q[:, 5] / 10)]))
    return out


def sheet_name(text, used):
    """At most 31 characters, without the ones Excel does not allow, and only once"""
    base = "".join("_" if c in r'[]:*?/\\' else c for c in text)[:31].strip("' ") or "Sheet"
    name, n = base, 2
    while name.lower() in used:
        name, n = f"{base[:27]} {n}", n + 1
    used.add(name.lower())
    return name
