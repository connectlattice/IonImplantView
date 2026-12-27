# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Shahbaz Afzal and the IonImplantView contributors
"""Reads the output files of SRIM/TRIM and calculates concentration, dpa and energy loss. No interface code in here.

Lengths are in Å and energies in eV unless a name says otherwise, because SRIM uses them.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

NRT = 0.8                                  # displacement efficiency of the NRT model
FLUENCE = 1e5, 1e25                        # ions/cm² that can be a fluence
# kind: (text that identifies the file, name shown to the user)
KINDS = {"VACANCY": (r"Ion and Target VACANCY", "vacancies"), "RANGE": (r"ION and final RECOIL ATOM", "ion range"),
         "IONIZ": (r"Ion and Recoil IONIZATION", "ionization"), "PHONON": (r"Ion and Recoil PHONONS", "phonons"),
         "E2RECOIL": (r"Energy transferred to RECOILS", "energy to recoils"), "NOVAC": (r"Replacement Collisions\s*\n", "replacements"),
         "LATERAL": (r"LATERAL SPREAD OF IONS", "lateral spread"), "TDATA": (r"Data\s+of\s+TRIM\s+Calculation", "calculation data"),
         "COLLISON": (r"COLLISION HISTORY", "collisions"), "RANGE_3D": (r"File of Final Ion Positions", "ion positions"),
         "TRIMIN": (r"This file controls TRIM Calculations", "TRIM input"), "STOPPING": (r"Stopping Units =|SRIM version --->", "stopping table")}
TABLES = ("VACANCY", "RANGE", "IONIZ", "PHONON", "E2RECOIL", "NOVAC", "LATERAL")
# the files that TRIM saves from its 3D plots: kind: (title, what it holds, unit as SRIM writes it, name of the file)
MAPS = {"MAP_IONS": (r"Final ION DISTRIBUTION", "ions", r"\(Atoms/cm3\)\s*/\s*\(Atoms/cm2\)", "Range-3D"),
        "MAP_RECOILS": (r"Final RECOIL DISTRIBUTION", "recoils", r"\(Atoms/cm3\)\s*/\s*\(Atoms/cm2\)", "Recoil-3D"),
        "MAP_REPLACEMENTS": (r"REPLACEMENT COLLISIONS", "replacements", r"Replacements\s*/\s*\(Angstrom-Ion\)", "Replace-3D"),
        "MAP_VACANCIES": (r"Target Atom VACANCIES", "vacancies", r"Vacancies\s*/\s*\(Angstrom-Ion\)", "Vacancy-3D"),
        "MAP_DISPLACEMENTS": (r"Target Atom DISPLACEMENTS", "displacements", r"Displacements\s*/\s*\(Angstrom-Ion\)", "Displace-3D"),
        "MAP_IONIZATION": (r"IONIZATION", "ionization", r"eV\s*/\s*\(Angstrom-Ion\)", "Ioniz-3D"),
        "MAP_PHONONS": (r"PHONONS", "phonons", r"eV\s*/\s*\(Angstrom-Ion\)", "Phonon-3D")}
NOT_READ = {"TRANSMIT": r"TRANSMITted|TRANSMIT\.txt", "BACKSCAT": r"BACKSCATtered|BACKSCAT\.txt", "SPUTTER": r"SPUTTERED|SPUTTER\.txt", "EXYZ": r"EXYZ\.txt"}
METHODS = (("auto", "Damage energy (standard)"), ("bal", "Damage energy, from phonons (check)"), ("vac", "Vacancies of VACANCY.txt"))
_NUM = r"[-+]?\d+\.?\d*(?:[eE][-+]?\d+)?"


class DataError(Exception):
    """A reason that can be shown to the user as it is"""


@dataclass
class Layer:
    name: str
    width: float                            # Å
    n: float                                # atoms/cm³
    rho: float | None = None                # g/cm³
    elements: list = field(default_factory=list)     # [(symbol, fraction), ...], fractions add up to 1
    ed: float | None = None                 # displacement energy, eV (effective value of a compound)
    digits: int = 9                         # digits of the thickness in the file: SRIM rounds it in some files

    @property
    def formula(self):
        return " ".join(f"{s}{f * 100:.3g}" for s, f in self.elements)


@dataclass
class Run:
    """One TRIM calculation, put together from its files."""
    folder: Path
    title: str = ""
    ion: str = ""
    energy: float = 0.0                     # keV
    angle: float | None = None
    mass: float | None = None               # amu
    quick: bool | None = None               # True: Kinchin-Pease, False: full cascades
    ions: float = 0                         # number of calculated ions
    layers: list = field(default_factory=list)
    atoms: list = field(default_factory=list)        # [(symbol, Ed, lattice binding), ...] in the order of the columns
    edges: np.ndarray = None                # borders of the depth bins, one more than there are bins
    t: dict = field(default_factory=dict)            # kind: columns after the depth, shape (bins, columns)
    back: float | None = None               # backscattered ions
    through: float | None = None            # transmitted ions
    binding: float | None = None            # average lattice binding energy, eV per vacancy
    vacancies: float | None = None          # SRIM's own total per ion
    srim: dict = field(default_factory=dict)         # range statistics printed by SRIM
    positions: np.ndarray = None            # RANGE_3D.txt: depth, y, z of every ion
    recoils: dict = None                    # COLLISON.txt
    maps: dict = field(default_factory=dict)         # the 3D files of TRIM: kind: {"z", "y", "step", "beam"}
    files: dict = field(default_factory=dict)
    label: str = ""
    warnings: list = field(default_factory=list)
    made_from: str = ""                     # for joined and added runs

    @property
    def mode(self):
        return "Quick" if self.quick else "Full" if self.quick is False else "3D plots"

    @property
    def width(self):
        return np.diff(self.edges)

    @property
    def centre(self):
        return (self.edges[1:] + self.edges[:-1]) / 2

    def total(self, y, a=None, b=None):
        """Integral of a profile over depth (Å), between a and b"""
        return float((np.asarray(y) * self.overlap(a, b)).sum())

    def overlap(self, a=None, b=None):
        """Å of every bin that lie between a and b"""
        a, b = self.edges[0] if a is None else a, self.edges[-1] if b is None else b
        return np.clip(np.minimum(self.edges[1:], b) - np.maximum(self.edges[:-1], a), 0, None)

    @property
    def borders(self):
        """Depths where the layers begin and end"""
        return np.concatenate([[0], np.cumsum([x.width for x in self.layers])])


# --------------------------------------------------------------------------
# Reading
# --------------------------------------------------------------------------
def kind_of(text):
    head = text[:6000].replace("\r\n", "\n")
    if re.search(r"special 3-D array", head):           # before the others: Ioniz-3D.txt has the title of IONIZ.txt
        title = "\n".join(head.split("\n")[:6])
        return next((k for k, (mark, *_) in MAPS.items() if re.search(mark, title, re.I)), None)
    for k, (mark, _) in KINDS.items():
        if re.search(mark, head):
            return k
    return None


def read_text(path, limit=None):
    with open(path, "rb") as f:
        raw = f.read(limit) if limit else f.read()
    return raw.decode("latin-1")            # SRIM writes the characters of old DOS programs


def _f(s):
    return float(s.replace(",", "."))


def _digits(s):
    """How many digits of a number are given: 8.E+03 has one, 25000.E+00 has five"""
    m = re.match(r"0*(\d*)[.,]?(\d*)", s)
    return len(m[1] + m[2])


def table(text):
    """Rows that start with a depth in SRIM's notation, as an array. None if there are none"""
    rows = []
    for line in text.splitlines():
        if re.match(r"\s*\d[\d.,]*E[-+]\d+\s", line + " "):
            rows.append([float(x) for x in re.findall(_NUM, line.replace(",", "."))])
    if len(rows) < 3:
        return None
    n = max(len(r) for r in rows)
    if any(len(r) != n for r in rows):
        raise DataError("The table is damaged: some rows have fewer columns than others. Was SRIM still saving the file?")
    return np.array(rows)


def _layers(text):
    out = []
    head = re.split(r"\n[^\n]*(?:-{5,}[ \t]+){2,}", text)[0]
    parts = re.split(r"\n\s*Layer\s+(\d+)\s*:\s*", head)
    for name_and_rest in parts[2::2]:
        name, _, rest = name_and_rest.partition("\n")
        w = re.search(r"Layer Width\s*=\s*(\d[\d.,]*(?:E[-+]?\d+)?)", rest)
        out.append(_layer(name, w and w[1], rest))
    if not out:                             # TDATA.txt
        parts = re.split(r"\n\s*Layer #\s*\d+\s*- (?!Bottom|Density)", head)
        last = 0.0
        for rest in parts[1:]:
            if not (w := re.search(r"Bottom Depth\s*=\s*(\d[\d.,]*(?:E[-+]?\d+)?)", rest)):
                continue
            x = _layer(rest.partition("\n")[0], w[1], rest)
            x.width, last = x.width - last, x.width
            x.digits = min(x.digits, 2)
            out.append(x)
    return out


def _layer(name, width, rest):
    d = re.search(r"Density\s*=\s*([\d.,]+(?:E[-+]?\d+)?)\s*atoms/cm3(?:\s*=\s*([\d.,]+))?", rest)
    if not width or not d:
        raise DataError("The description of the layers at the top of the file could not be read.")
    el = [(s, _f(p)) for s, p in re.findall(r"-\s*([A-Z][a-z]?)\s*=\s*([\d.,]+)\s*Atomic Percent", rest)]
    total = sum(p for _, p in el) or 1
    return Layer(name.strip().replace("@", ""), _f(width), _f(d[1]), _f(d[2]) if d[2] else None, [(s, p / total) for s, p in el], None, _digits(width))


def _search(pattern, text, cast=_f):
    m = re.search(pattern, text)
    return cast(m[1]) if m else None


def read_file(path):
    """(kind, facts) of one SRIM file. Raises DataError when it is not one"""
    path = Path(path)
    head = read_text(path, 6000)
    kind = kind_of(head)
    if kind is None:
        if "SRIM" in head and (other := next((k for k, m in NOT_READ.items() if re.search(m, head, re.I)), None)):
            raise DataError(f"This is a {other} file. It is not used in this version. The numbers of backscattered and transmitted ions are taken from TDATA.txt or RANGE.txt.")
        raise DataError("This is not an output file of SRIM or TRIM.")
    if kind == "COLLISON":
        return kind, {"ion": _search(r"Ion Name\s*=\s*([A-Z][a-z]?)", head, str), "energy": _search(r"Ion Energy\s*=\s*([\d.,]+)\s*keV", head), "path": path}
    text = read_text(path)
    if kind == "STOPPING":
        return kind, read_stopping(text, path)
    if kind == "TRIMIN":
        return kind, read_input(text, path)
    f = {"path": path, "title": _search(r"^=+ (.*?)\s*=+\s*$", text.replace("\r", "").split("\n")[0], str) or "",
         "ion": _search(r"Ion\s*=\s*([A-Z][a-z]?)\b", text, str), "energy": _search(r"Energy\s*=\s*([\d.,]+(?:E[-+]?\d+)?)\s*keV", text),
         "quick": bool(re.search(r"Kinchin-Pease Estimates", text)), "ions": _search(r"Total Ions calculated\s*=\s*([\d.,]+)", text) or 0}
    if kind in MAPS:
        f["layers"] = _layers(text.replace("\r", ""))
        f["quick"] = None                    # these files do not say
        return kind, {**f, **read_map(kind, text)}
    if kind == "RANGE_3D":
        rows = [re.findall(_NUM, x)[1:4] for x in text.splitlines() if re.match(r"\s*\d{5,}\s+[-\d]", x)]
        xyz = np.array([r for r in rows if len(r) == 3], float).reshape(-1, 3)
        if not len(xyz):
            raise DataError("The file has no ion positions.")
        return kind, {**f, "xyz": xyz}
    f["layers"] = _layers(text.replace("\r", ""))
    for key, name in (("Rp", "Average Range"), ("lateral", "Lateral Range"), ("radial", r"Radial\s+Range")):
        if m := re.search(rf"Ion {name}\s*=\s*([\d.,]+E[-+]\d+) A\s+Straggling\s*=\s*([\d.,]+E[-+]\d+)", text):
            f.setdefault("srim", {})[key] = (_f(m[1]), _f(m[2]))
    f["vacancies"] = _search(r"Total Target Vacancies\s*=\s*([\d.,]+)", text)
    f["binding"] = _search(r"Average Binding Energy\s*=\s*([\d.,]+)", text)
    if kind == "TDATA":
        f["mass"] = _search(r"Ion Mass\s*=\s*([\d.,]+)", text)
        f["angle"] = _search(r"Angle to Surface\s*=\s*([\d.,]+)", text)
        f["atoms"] = [(s, _f(d), _f(b)) for s, d, b in re.findall(
            r"target atom\s*=\s*([A-Z][a-z]?)\s*\n\s*Displacement\s*=\s*([\d.,]+) eV, Binding\s*=\s*([\d.,]+) eV", text.replace("\r", ""))]
        f["vacancies"] = _search(r"Average Vacancy/Ion\s*=\s*([\d.,]+(?:E[-+]\d+)?)", text)
        f["back"], f["through"] = (_search(rf"Total {x}\s+Ions\s*=\s*(\d+)", text) for x in ("Backscattered", "Transmitted"))
        f["depth"] = _search(r"Depth Range of Tabulated Data\s*=.*?-\s+([\d.,]+E[-+]\d+)", text)
        return kind, f
    if kind == "RANGE":
        f["back"], f["through"] = (_search(rf"{x} Ions\s*=\s*;?\s*(\d+)", text) for x in ("Backscattered", "Transmitted"))
    rows = table(text)
    if rows is None:
        if kind == "NOVAC" and "NO Replacement" in text:
            return kind, f                  # normal for a Kinchin-Pease calculation
        raise DataError("The file has no table. Was the calculation stopped before SRIM saved it?")
    d = rows[:, 0]
    step = (d[-1] - d[0]) / (len(d) - 1)
    start = d[0] - step
    if step <= 0 or np.abs(np.diff(d) - step).max() > 0.05 * step:
        raise DataError("The depths in the table do not rise evenly.")
    start = 0.0 if abs(start) < 0.05 * step else start
    f["edges"], f["table"] = np.concatenate([[start], d]), rows[:, 1:]        # the depth of a row is the lower border of its bin
    if kind == "VACANCY" and not f["quick"] and rows.shape[1] < 3 or rows.shape[1] < 2:
        raise DataError("The table has too few columns.")
    return kind, f


def read_map(kind, text):
    """The grid of a 3D file of TRIM: depth in the first column, then the cells across the beam"""
    _, what, unit, name = MAPS[kind]
    if not re.search(unit, text):
        raise DataError(f"The unit of this {name} file is not the one SRIM writes. Save it again from the 3D plot of TRIM.")
    m = re.search(r"spaced at intervals of\s*>*\s*([\d.,]+)\s*(nm|A|Ang|um|µm)\b", text)
    beam = _search(r"Beam enters the target at column\s*#\s*(\d+)", text)
    rows = table(text)
    if m is None or beam is None or rows is None or rows.shape[1] < 3:
        raise DataError(f"This {name} file has no grid of values. Was it saved before the 3D plot was finished?")
    spacing = _f(m[1]) * {"nm": 10, "A": 1, "Ang": 1, "um": 1e4, "µm": 1e4}[m[2]]
    d = rows[:, 0]
    step = (d[-1] - d[0]) / (len(d) - 1)
    if step <= 0 or np.abs(np.diff(d) - step).max() > 0.05 * step:
        raise DataError("The depths in the table do not rise evenly.")
    start = d[0] - step
    start = 0.0 if abs(start) < 0.05 * step else start
    z = rows[:, 1:]
    y = (np.arange(1, z.shape[1] + 1) - beam) * spacing                 # across the beam, 0 where it enters
    edges = np.concatenate([[start], d])                                # the depth of a row is the lower border of its cell
    return {"map3d": {"z": z, "x": (edges[1:] + edges[:-1]) / 2, "edges": edges, "y": y, "spacing": spacing, "what": what, "name": name}}


def read_input(text, path):
    """TRIM.IN has the exact thickness and the displacement energies"""
    lines = text.replace("\r", "").split("\n")
    out = {"path": path, "layers": [], "atoms": []}
    try:
        v = re.findall(_NUM, lines[2].replace(",", "."))
        out["energy"], out["angle"] = float(v[2]), float(v[3])
        out["quick"] = {1: True, 2: False, 3: False, 4: True, 5: False, 6: False, 7: False, 8: True}.get(int(re.findall(r"\d+", lines[4])[0]))
        out["title"] = re.search(r'"(.*?)"', lines[8])[1].strip()
        n_atoms, n_layers = map(int, re.findall(r"\d+", lines[8].split('"')[2])[:2])
        names = [re.match(r"Atom\s+\d+\s*=\s*([A-Z][a-z]?)", x)[1] for x in lines if x.startswith("Atom ")][:n_atoms]
        at = next(i for i, x in enumerate(lines) if re.match(r"Numb(er|\.)\s+Description", x))
        for x in lines[at + 1:at + 1 + n_layers]:
            name = re.search(r'"(.*?)"', x)[1].strip().replace("@", "")
            v = [float(k) for k in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", x.split('"')[2].replace(",", "."))]
            total = sum(v[2:]) or 1
            out["layers"].append(Layer(name, v[0], 0, v[1], [(s, k / total) for s, k in zip(names, v[2:]) if k]))

        def row(mark):
            i = next(i for i, x in enumerate(lines) if x.startswith(mark)) + 1
            out = []
            while re.fullmatch(r"[\s\d.,]+", lines[i]):               # in one line, or one line per atom
                out += [float(k) for k in re.findall(r"\d*\.?\d+", lines[i].replace(",", "."))]
                i += 1
            return out
        out["atoms"] = list(zip(names, row("Individual target atom displacement"), row("Individual target atom lattice")))
    except (IndexError, TypeError, StopIteration, ValueError) as e:
        raise DataError("This TRIM.IN could not be understood.") from e
    return out


ELEMENTS = ("H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe "
            "Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U").split()
LENGTH = {"A": 1.0, "um": 1e4, "mm": 1e7, "m": 1e10, "km": 1e13}
ENERGY = {"eV": 1e-3, "keV": 1.0, "MeV": 1e3, "GeV": 1e6}


def read_stopping(text, path):
    """The table "Ion stopping and range" of SRIM: energy (keV), electronic and nuclear stopping (eV/Å), range, straggling, lateral (Å)"""
    rows = []
    for x in text.replace(",", ".").splitlines():
        m = re.match(rf"\s*({_NUM})\s+(eV|keV|MeV|GeV)\s+({_NUM})\s+({_NUM})\s+" + r"\s+".join([rf"({_NUM})\s+(A|um|mm|km|m)"] * 3), x)
        if m:
            g = m.groups()
            rows.append([float(g[0]) * ENERGY[g[1]], float(g[2]), float(g[3]), *(float(g[i]) * LENGTH[g[i + 1]] for i in (4, 6, 8))])
    k = _search(rf"({_NUM})\s+eV\s*/\s*Angstrom", text)
    if not rows or not k:
        raise DataError("The table of stopping and range could not be read.")
    rows = np.array(rows)
    rows[:, 1:3] *= k
    ion = _search(r"Ion\s*=\s*(\w+)", text, str) or "Ion"
    z = _search(r"Ion\s*=\s*\w+\s*\[(\d+)\]", text, int)
    symbol = ELEMENTS[z - 1] if z and z <= len(ELEMENTS) else ion
    target = re.sub(r"\.txt$", "", (_search(r"Disk File Name\s*=\s*(.+)", text.replace("\r", ""), str) or path.stem).strip(), flags=re.I)
    target = re.sub(rf"^{ion}\s+in\s+", "", target)
    return {"path": path, "rows": rows, "ion": symbol, "label": target.strip(), "density": _search(rf"Density\s*=\s*({_NUM})\s*g/cm3", text)}


def cut_note(q):
    return f"COLLISON.txt is very large. The recoils of the first {q['ions']} ions were read."


def read_recoils(path, limit=600_000_000):
    """The first recoils of COLLISON.txt: energy (eV), depth (Å), element, and the vacancies of their cascades"""
    E, depth, atom, vac, ion, size = [], [], [], [], b"", 0
    with open(path, "rb") as f:
        for line in f:
            size += len(line)
            if size > limit:
                break
            if line[:1] != b"\xb3":
                continue
            p = line.strip().strip(b"\xb3").split(b"\xb3")
            if b"Summary" in p[0]:
                if E and len(p) > 3 and p[3].strip().isdigit():
                    vac[-1] = float(p[3])                      # one line per cascade with more than one displaced atom
                continue
            if len(p) < 8 or not p[0].strip().isdigit():
                continue
            try:
                e, x = float(p[7].replace(b",", b".")), float(p[2].replace(b",", b"."))
            except ValueError:
                continue
            tail = p[8].split(b"<")[0].strip().replace(b",", b".") if len(p) > 8 else b""
            try:
                v = float(tail)                                # Kinchin-Pease: the number stands in the same line
            except ValueError:
                v = 1.0
            if not (0 < e < 1e12 and np.isfinite(x)):          # a damaged line
                continue
            E.append(e), depth.append(x), atom.append(p[6].strip().decode("latin-1")), vac.append(v)
            ion = p[0]
    if not E:
        raise DataError("No collisions were found in this COLLISON.txt.")
    return {"E": np.array(E), "depth": np.array(depth), "atom": np.array(atom), "vac": np.array(vac), "ions": int(ion), "cut": size > limit, "path": Path(path)}


# --------------------------------------------------------------------------
# From files to runs
# --------------------------------------------------------------------------
def _same(a, b, tol=0.02):
    return a is None or b is None or abs(a - b) <= tol * max(abs(a), abs(b))


def _fits(run, f):
    """Does this file belong to the calculation?"""
    if f.get("ion") and run["ion"] and f["ion"] != run["ion"] or not _same(f.get("energy"), run["energy"], 0.001):
        return False
    if "quick" in f and f["quick"] is not None and run["quick"] is not None and f["quick"] != run["quick"] and "xyz" not in f:
        return False
    if "xyz" not in f and f.get("title") and run["title"] and f["title"][:36].strip() != run["title"][:36].strip():
        return False
    if f.get("layers"):
        a, b = f["layers"], run["layers"]
        if len(a) != len(b) or any(not _same(x.n or None, y.n, 0.002) or not _same(x.width, y.width, 0.5 / 10 ** (min(x.digits, y.digits) - 1) + 0.002) for x, y in zip(a, b)):
            return False
    if "edges" in f and run.get("edges") is not None and (len(f["edges"]) != len(run["edges"]) or not _same(f["edges"][-1], run["edges"][-1], 0.001)):
        return False
    return not (f.get("depth") and run.get("edges") is not None and not _same(f["depth"], run["edges"][-1], 0.002))


def load(paths):
    """Runs and stopping tables of exactly these files, nothing else: (runs, stopping, failed).

    The files of one calculation (RANGE.txt, VACANCY.txt, ...) that are given together become one run.
    failed: ["name: reason", ...]
    """
    wanted = list(dict.fromkeys(Path(p).resolve() for p in paths))
    everything = list(wanted)
    groups, stopping, loose, failed = [], [], [], []
    for p in everything:
        try:
            kind, f = read_file(p)
        except (DataError, OSError) as e:
            if p in wanted:
                failed.append(f"{p.name}: {e}")
            continue
        except (ValueError, IndexError, TypeError, KeyError) as e:
            if p in wanted:
                failed.append(f"{p.name}: the file could not be read ({type(e).__name__}: {e}).")
            continue
        f["wanted"] = p in wanted
        if kind == "STOPPING":
            if p in wanted:
                stopping.append(f)
        elif "table" in f:
            stem = re.sub(kind, "", p.stem, flags=re.I).strip(" _-.").lower()
            f["stem"] = stem
            fit = [g for g in groups if g["folder"] == p.parent and kind not in g["files"] and _fits(g, f)]
            fit.sort(key=lambda g: g["stem"] != stem)                # VACANCY_S1 goes with RANGE_S1
            if fit and (fit[0]["stem"] == stem or not any(kind == k and s == fit[0]["stem"] for k, s in _names(everything, p.parent))):
                fit[0]["files"][kind] = f
                if fit[0]["quick"] is None:                  # begun with a 3D file, which does not say
                    fit[0]["quick"] = f.get("quick")
            else:
                groups.append({"folder": p.parent, "stem": stem, "files": {kind: f}, **{k: f[k] for k in ("ion", "energy", "quick", "title", "layers", "edges")}})
        else:
            loose.append((kind, f))
    loose.sort(key=lambda kf: "map3d" not in kf[1])    # 3D files first: alone, they make the calculation that TDATA.txt then joins
    for kind, f in loose:                   # files without a depth table: to every calculation they fit
        near = [g for g in groups if g["folder"] in (f["path"].parent, f["path"].parent / "SRIM Outputs")
                or kind == "TRIMIN" and g["folder"].parent == f["path"].parent]
        stem = re.sub(kind, "", f["path"].stem, flags=re.I).strip(" _-.").lower()
        hit = [g for g in near if _fits(g, f)]
        for g in [g for g in hit if g["stem"] == stem] or hit:        # TDATA_S1 goes with VACANCY_S1
            if kind not in g["files"] or g["stem"] == stem:
                g["files"][kind] = f
        if not hit and "map3d" in f:                     # only 3D files of this calculation: they make it
            g = next((g for g in groups if g["folder"] == f["path"].parent and g.get("maps_only") and _fits(g, f)), None)
            if g is None:
                g = {"folder": f["path"].parent, "stem": "", "files": {}, "maps_only": True, "edges": f["map3d"]["edges"],
                     **{k: f[k] for k in ("ion", "energy", "quick", "title", "layers")}}
                groups.append(g)
            g["files"][kind] = f
            continue
        if not hit and f["wanted"] and kind != "NOVAC":
            failed.append(f"{f['path'].name}: " + ("this file has no depth profile. Open it together with VACANCY.txt, RANGE.txt or the other files of the same calculation."
                                                   if not near else "this file belongs to another calculation than the ones beside it."))
    runs = []
    for g in groups:
        if any(f["wanted"] for f in g["files"].values()):
            try:
                runs.append(build(g))
            except (DataError, ValueError, IndexError, TypeError, KeyError, ZeroDivisionError) as e:
                names = ", ".join(f["path"].name for f in g["files"].values())
                failed.append(f"{names}: these files do not fit together or are damaged ({type(e).__name__}: {e}).")
    return runs, stopping, failed


def _names(paths, folder):
    for p in paths:
        if p.parent == folder:
            for k in TABLES:
                if k in p.stem.upper():
                    yield k, re.sub(k, "", p.stem, flags=re.I).strip(" _-.").lower()


def build(g):
    fs = g["files"]
    tables = [f for f in fs.values() if "table" in f]
    r = Run(g["folder"], g["title"], g["ion"], g["energy"], quick=g["quick"], edges=g["edges"], files={k: f["path"] for k, f in fs.items()})
    r.t = {k: f["table"] for k, f in fs.items() if "table" in f}
    counts = [f["ions"] for f in [*tables, *(f for f in fs.values() if "map3d" in f)] if f["ions"]]
    r.ions = max(counts, default=0)
    if counts and min(counts) < 0.98 * max(counts):
        r.warnings.append(f"The files were saved at different moments of the calculation ({min(counts):.0f} to {max(counts):.0f} ions). Save them again at the end.")
    # layers: the thickness from the file that gives the most digits
    r.layers = copy.deepcopy(g["layers"])
    for f in [*tables, *(fs[k] for k in ("TDATA", "TRIMIN") if k in fs)]:
        for mine, other in zip(r.layers, f["layers"]):
            if other.digits > mine.digits:
                mine.width, mine.digits = other.width, other.digits
            if len(other.elements) == len(mine.elements) and "TRIMIN" in fs and f is fs["TRIMIN"]:
                mine.elements = other.elements
    one_digit = [x.name for x in r.layers if x.digits < 3 and abs(x.width - r.edges[-1]) > 1]
    if len(r.layers) == 1 and r.layers[0].digits < 3 and r.edges[0] == 0:
        r.layers[0].width = max(r.layers[0].width, r.edges[-1])
        one_digit = []
    if len(r.layers) > 1 and one_digit:
        r.warnings.append("These files give the thickness of the layers with only one or two digits. Add IONIZ.txt, E2RECOIL.txt or TRIM.IN, or type the thickness in the table of layers.")
    for f in (fs.get(k, {}) for k in ("TDATA", "RANGE")):
        r.back = r.back if r.back is not None else f.get("back")
        r.through = r.through if r.through is not None else f.get("through")
    r.angle = next((f["angle"] for f in fs.values() if f.get("angle") is not None), None)
    r.mass = fs.get("TDATA", {}).get("mass")
    r.binding = fs.get("VACANCY", {}).get("binding")
    r.vacancies = fs.get("TDATA", {}).get("vacancies") or fs.get("VACANCY", {}).get("vacancies")
    r.srim = next((fs[k]["srim"] for k in ("LATERAL", "RANGE") if k in fs and fs[k].get("srim")), {})
    r.atoms = next((fs[k]["atoms"] for k in ("TDATA", "TRIMIN") if k in fs and fs[k].get("atoms")), [])
    if r.atoms:
        set_displacement(r)
    if "RANGE_3D" in fs:
        r.positions = fs["RANGE_3D"]["xyz"]
    r.maps = {k: f["map3d"] for k, f in fs.items() if "map3d" in f}
    if "COLLISON" in fs:
        r.recoils = {"path": fs["COLLISON"]["path"]}                 # read when it is needed: these files can be huge
    if "TDATA" not in fs and "TRIMIN" not in fs:
        r.warnings.append("TDATA.txt is missing. It holds the displacement energies for the NRT-dpa. Open it too, or type Ed in the table of layers.")
    if 0 < r.ions < 2000:
        r.warnings.append(f"Only {r.ions:.0f} ions were calculated, so the curves are noisy. 10,000 ions or more give smooth profiles.")
    written = re.search(r"\((\d[\d.]*)\)", r.title)
    if written and abs(float(written[1]) - r.energy) > 0.01 * r.energy:
        r.warnings.append(f"The title of this calculation says {written[1]} keV, but SRIM used {r.energy:g} keV. The values here are for {r.energy:g} keV.")
    into = re.sub(r"^\s*[A-Z][a-z]?\s*(?:\([\d.]+\))?\s*into\s*", "", r.title).strip() or " / ".join(x.name for x in r.layers)
    r.label = f"{r.ion} {show_energy(r.energy)}, {into}"
    return r


def show_energy(kev):
    return f"{kev / 1000:.4g} MeV" if kev >= 1000 else f"{kev:.4g} keV" if kev >= 1 else f"{kev * 1000:.4g} eV"


def effective_ed(elements, ed):
    """Ghoniem and Chou: 1 / sum of fraction / Ed. elements: [(symbol, fraction)], ed: list in the same order"""
    return 1 / sum(f / e for (_, f), e in zip(elements, ed)) if elements and all(e > 0 for e in ed) else None


def set_displacement(r):
    counts = [len(x.elements) for x in r.layers]
    at = 0
    by_name = {}
    for s, e, _ in r.atoms:
        by_name.setdefault(s, e)
    for x, n in zip(r.layers, counts):
        own = r.atoms[at:at + n]
        at += n
        if sum(counts) == len(r.atoms) and [s for s, *_ in own] == [s for s, _ in x.elements]:       # usual: every layer has its own atoms
            x.ed = effective_ed(x.elements, [e for _, e, _ in own])
        elif all(s in by_name for s, _ in x.elements):
            x.ed = effective_ed(x.elements, [by_name[s] for s, _ in x.elements])


# --------------------------------------------------------------------------
# Several calculations as one
# --------------------------------------------------------------------------
def rebin(edges, y, new):
    """Average of a profile in new bins. The integral is kept"""
    y = np.asarray(y, float)
    flat = y.reshape(len(y), -1)
    total = np.vstack([np.zeros(flat.shape[1]), np.cumsum(flat * np.diff(edges)[:, None], axis=0)])
    at = np.column_stack([np.interp(new, edges, c) for c in total.T])
    return (np.diff(at, axis=0) / np.diff(new)[:, None]).reshape(len(new) - 1, *y.shape[1:])


def _alike(runs):
    first = runs[0]
    for r in runs[1:]:
        if r.ion != first.ion:
            raise DataError("These calculations use different ions.")
        if len(r.layers) != len(first.layers) or any(not _same(a.n, b.n, 0.01) or not _same(a.width, b.width, 0.02) for a, b in zip(r.layers[:-1], first.layers[:-1])) \
                or not _same(r.layers[-1].n, first.layers[-1].n, 0.01):
            raise DataError("These calculations have different targets. The layers must be the same.")
        if r.quick != first.quick:
            raise DataError("One calculation is Kinchin-Pease (quick) and the other full cascades. Their damage is not comparable.")
    kinds = [k for k in TABLES if k != "LATERAL" and all(k in r.t and r.t[k].shape[1] == first.t.get(k, r.t[k]).shape[1] for r in runs)]
    if not kinds:
        raise DataError("These calculations have no file in common, for example VACANCY.txt.")
    return kinds


def join(fine, coarse, depth=None):
    """One profile from a fine calculation near the surface and a coarse one below it"""
    if fine.width[0] > coarse.width[0]:
        fine, coarse = coarse, fine
    kinds = _alike([fine, coarse])
    if fine.energy != coarse.energy:
        raise DataError("These calculations have different ion energies.")
    lo, hi = max(fine.edges[0], coarse.edges[0]), min(fine.edges[-1], coarse.edges[-1])
    if hi < coarse.edges[0] - 0.01 * coarse.width[0]:
        raise DataError("There is a gap between the two depth ranges.")
    if depth is None:                       # the last border between two layers that both ranges contain, else the end of the fine one
        inside = [b for b in fine.borders[1:-1] if lo <= b <= hi]
        depth = inside[-1] if inside else hi
    if not coarse.edges[0] - 1 <= depth <= fine.edges[-1] + 1:
        raise DataError(f"The depth must lie between {coarse.edges[0] / 10:.4g} and {fine.edges[-1] / 10:.4g} nm, where both calculations have values.")
    r = copy.deepcopy(coarse)
    a = np.append(fine.edges[fine.edges < depth - 1e-6], depth)
    b = np.append(depth, coarse.edges[coarse.edges > depth + 1e-6])
    r.edges = np.concatenate([a, b[1:]])
    r.t = {k: np.concatenate([rebin(fine.edges, fine.t[k], a), rebin(coarse.edges, coarse.t[k], b)]) for k in kinds}
    r.layers = copy.deepcopy(max((fine.layers, coarse.layers), key=lambda v: sum(x.digits for x in v)))
    r.layers[-1].width = max(fine.layers[-1].width, coarse.layers[-1].width)
    r.positions = r.recoils = None
    r.srim, r.vacancies = {}, None          # SRIM's own numbers are for one of the two only
    r.label = f"{coarse.label}, joined"
    r.warnings = [w for w in coarse.warnings if "title" in w]
    r.made_from = f"Joined at {depth / 10:.4g} nm: fine above ({fine.width[0] / 10:.3g} nm steps), coarse below ({coarse.width[0] / 10:.3g} nm steps)."
    return r


def add(runs, fluences):
    """Implantation with several energies: the profiles added up, each with its own fluence. Returns (run, total fluence)"""
    kinds = _alike(runs)
    total = sum(fluences)
    step = min(r.width.min() for r in runs)
    end = max(r.edges[-1] for r in runs)
    new = np.linspace(0, end, min(2000, int(round(end / step))) + 1)
    r = copy.deepcopy(max(runs, key=lambda x: x.edges[-1]))
    r.t = {k: sum(f / total * rebin(x.edges, x.t[k], new) for x, f in zip(runs, fluences)) for k in kinds}
    r.edges = new
    r.energy = sum(f / total * x.energy for x, f in zip(runs, fluences))      # average energy that one ion brings in
    r.back, r.through = (sum(f / total * getattr(x, k) / x.ions for x, f in zip(runs, fluences)) if all(getattr(x, k) is not None and x.ions for x in runs) else None
                         for k in ("back", "through"))
    r.ions = 1
    r.srim, r.vacancies, r.positions, r.recoils = {}, None, None, None
    r.warnings = []
    r.label = f"{r.ion} " + " + ".join(show_energy(x.energy) for x in runs)
    r.made_from = "Sum of " + ", ".join(f"{show_energy(x.energy)} with {f:.3g} cm⁻²" for x, f in zip(runs, fluences)) + "."
    return r, total


# --------------------------------------------------------------------------
# Calculation
# --------------------------------------------------------------------------
def shares(r):
    """Share of every layer in every bin, shape (layers, bins). Below the last layer the last one goes on"""
    b = r.borders.copy()
    b[-1] = max(b[-1], r.edges[-1])
    return np.array([r.overlap(b[i], b[i + 1]) for i in range(len(r.layers))]) / r.width


def damage_energy(r, how="e2r"):
    """Energy for damage in eV/(Å ion), None when a file is missing. The two forms recommended by Lin et al. 2023:
    e2r: energy absorbed by the target - ionization by recoils + phonons by the ion
    bal: phonons by recoils + vacancies x lattice binding energy"""
    t = r.t
    if how == "e2r" and all(k in t for k in ("E2RECOIL", "IONIZ", "PHONON")):
        return np.clip(t["E2RECOIL"][:, 1:].sum(axis=1) - t["IONIZ"][:, 1] + t["PHONON"][:, 0], 0, None)
    if how == "bal" and "PHONON" in t and "VACANCY" in t and r.binding is not None:
        return t["PHONON"][:, 1] + vacancies(r) * r.binding
    return None


def vacancies(r):
    """Vacancies per Å and ion, all atoms together"""
    if "VACANCY" not in r.t:
        return None
    v = r.t["VACANCY"]
    return v.sum(axis=1) if r.quick else v[:, 1:].sum(axis=1)        # full cascades: the first column counts knock-ons, not vacancies


def choose(r, method):
    """The method for dpa that is used, and why another one is not possible"""
    ed = all(x.ed for x in r.layers)
    can = {"vac": vacancies(r) is not None, "e2r": damage_energy(r) is not None and ed, "bal": damage_energy(r, "bal") is not None and ed}
    if method == "auto":
        return next((m for m in ("e2r", "bal", "vac") if can[m]), None), ""
    if can[method]:
        return method, ""
    if method == "vac":
        return None, "add VACANCY.txt."
    need = {"e2r": ("E2RECOIL", "IONIZ", "PHONON"), "bal": ("PHONON", "VACANCY")}[method]
    missing = [f"{k}.txt" for k in need if k not in r.t]
    return None, f"add {', '.join(missing)}." if missing else "enter the displacement energy Ed of every layer, or add TDATA.txt."


@dataclass
class Result:
    run: Run
    method: str | None = None
    dpa1: np.ndarray = None                 # dpa for 1 ion/cm²
    vac: np.ndarray = None                  # displacements per Å and ion used for the dpa
    n: np.ndarray = None                    # atoms/cm³ in every bin
    p: dict = field(default_factory=dict)   # numbers for the results table
    layers: list = field(default_factory=list)       # per layer
    notes: list = field(default_factory=list)


def process(r, method="auto"):
    if not all(x.n and x.width for x in r.layers):
        raise DataError("Enter the thickness and the atomic density of every layer.")
    s = shares(r)
    out = Result(r, n=(s * np.array([[x.n] for x in r.layers])).sum(axis=0))
    out.notes = [r.made_from] * bool(r.made_from) + list(r.warnings)
    if r.recoils and r.recoils.get("cut"):
        out.notes.append(cut_note(r.recoils))
    out.method, why = choose(r, method)
    per_layer = None
    if out.method == "vac":
        per_layer = s * vacancies(r)
    elif out.method:
        per_layer = NRT * damage_energy(r, out.method) * s / (2 * np.array([[x.ed] for x in r.layers]))
    if per_layer is not None:
        out.vac = per_layer.sum(axis=0)
        out.dpa1 = out.vac * 1e8 / out.n
    p = out.p
    c, w = r.centre, r.width
    if "RANGE" in r.t:
        y = r.t["RANGE"][:, 0]
        stopped = r.total(y) * 1e-8
        p["stopped"] = 100 * stopped
        if stopped > 0:
            m = (c * y * w).sum() / (y * w).sum()
            sd = np.sqrt(((c - m) ** 2 * y * w).sum() / (y * w).sum())
            p["Rp"], p["dRp"] = m, sd
            if sd:
                p["skew"], p["kurt"] = (((c - m) ** k * y * w).sum() / (y * w).sum() / sd ** k for k in (3, 4))
            p["ion_peak"], p["ion_at"] = y.max(), c[y.argmax()]
            if (srim := r.srim.get("Rp")) and abs(srim[0] - m) > max(0.02 * srim[0], 0.6 * w.max()):
                out.notes.append(f"SRIM gives a mean range of {srim[0] / 10:.4g} nm, the table {m / 10:.4g} nm: part of the ions stops outside the depth range of the table.")
    for k in ("back", "through"):
        if getattr(r, k) is not None and r.ions:
            p[k] = 100 * getattr(r, k) / r.ions
    if "stopped" in p and "back" in p and "through" in p and 100 - p["stopped"] - p["back"] - p["through"] > 1:
        out.notes.append(f"{100 - p['stopped'] - p['back'] - p['through']:.1f} % of the ions stop outside the depth range of the table (0 to {r.edges[-1] / 10:.4g} nm).")
    if out.dpa1 is not None:
        k = int(out.dpa1.argmax())
        p["dpa_peak"], p["dpa_at"] = out.dpa1[k], c[k]
        p["displaced"] = float((out.vac * w).sum())
    v = vacancies(r)
    if v is not None:
        p["vacancies"] = r.total(v)
        p["vac_peak"] = float(v.max()) * 1e8                      # cm⁻³ for 1 ion/cm²
        if r.vacancies and abs(p["vacancies"] - r.vacancies) > max(0.03 * r.vacancies, 0.6):
            out.notes.append(f"SRIM counted {r.vacancies:.4g} vacancies per ion, the table holds {p['vacancies']:.4g}: part of the damage lies outside its depth range.")
    if all(k in r.t for k in ("IONIZ", "PHONON", "VACANCY")) and r.binding is not None:
        first = r.t["VACANCY"][:, 0]
        parts = {"ion_el": r.t["IONIZ"][:, 0], "rec_el": r.t["IONIZ"][:, 1], "ion_ph": r.t["PHONON"][:, 0], "rec_ph": r.t["PHONON"][:, 1],
                 "ion_vac": first * r.binding, "rec_vac": (v - first if r.quick else v) * r.binding}
        parts = {k: r.total(y) for k, y in parts.items()}
        p.update({k: 100 * x / sum(parts.values()) for k, x in parts.items()})        # SRIM's window shows them with a sum of 100 %
    if method == "auto" and out.method in ("vac", "bal"):
        out.notes.append(f"NRT-dpa comes from {'VACANCY.txt' if out.method == 'vac' else 'the phonons'} for now. For the standard damage energy, {choose(r, 'e2r')[1]}")
    if out.method == "vac" and not r.quick:
        out.notes.append("VACANCY.txt of a full-cascade calculation counts too many vacancies: the dpa is about 1.5 to 3 times too high.")
    if out.method is None:
        out.notes.append(f"No dpa: {why or choose(r, 'vac')[1]}")
    b = r.borders
    for i, x in enumerate(r.layers):
        lo, hi = max(b[i], r.edges[0]), min(b[i + 1], r.edges[-1])
        d = {"layer": x, "from": b[i], "to": b[i + 1], "covered": max(0, hi - lo)}
        if hi - lo > 1e-6:
            if "RANGE" in r.t:
                d["stopped"] = 100 * r.total(r.t["RANGE"][:, 0] * s[i]) * 1e-8
                d["mean_ion"] = d["stopped"] / 100 / ((hi - lo) * 1e-8)                    # cm⁻³ for 1 ion/cm²
            if per_layer is not None:
                d["vac"] = float((per_layer[i] * w).sum())
                d["mean_dpa"] = d["vac"] / (hi - lo) * 1e8 / x.n
                inside = s[i] > 0.5
                d["max_dpa"] = float(out.dpa1[inside].max()) if inside.any() else d["mean_dpa"]
            if "VACANCY" in r.t:
                d["file_vac"] = float((vacancies(r) * s[i] * w).sum())
                d["mean_vac"] = d["file_vac"] / (hi - lo) * 1e8
            for key, kind in (("se", "IONIZ"), ("sn", "E2RECOIL")):
                if kind in r.t:
                    d[key] = float((r.t[kind][:, 0] * s[i] * w).sum() / (hi - lo))
        out.layers.append(d)
    return out


def percent(c, n):
    """Atomic percent of the implanted ions: their share of all atoms"""
    return 100 * c / (c + n)


def parse_fluences(text):
    """'5e15; 1.78×10^16' gives [5e15, 1.78e16]. None if something is not a fluence"""
    s = re.sub("[⁰¹²³⁴⁵⁶⁷⁸⁹]+", lambda m: "^" + m[0].translate(str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")), str(text)).lower()
    s = re.sub(r"/\s*cm\s*\^?\s*\+?2|cm\s*\^?\s*[-−⁻]\s*\^?\s*2|ions?|at", " ", s)                 # units
    s = re.sub(r"\s*[×x*]\s*10\s*\^?\s*\+?(\d+)", r"e\1", s)                                        # 5 × 10^15
    s = re.sub(r"(?<![\d.e])10\s*\^\s*\+?(\d+)", r"1e\1", s)                                           # 10^15
    if not s.strip():
        return []
    out = []
    for x in re.split(r"[;,\s]+", s.strip(" ;,")):
        try:
            v = float(x)
        except ValueError:
            return None
        if not FLUENCE[0] <= v < FLUENCE[1]:               # also catches "1,5e15", which would be 1 and 5e15
            return None
        if v not in out:                                    # the same curve twice is no use
            out.append(v)
    return out


def show_fluence(v):
    """'5 × 10¹⁵'"""
    if not v:
        return ""
    e = int(np.floor(np.log10(v) + 1e-9))
    m = f"{v / 10.0 ** e:.4g}"
    if m == "10":
        m, e = "1", e + 1
    power = "10" + str(e).translate(str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻"))
    return power if m == "1" else f"{m} × {power}"


def e_fluence(v):
    """'1.78e16', the way it is typed"""
    m, e = f"{v:.6e}".split("e")
    return f"{m.rstrip('0').rstrip('.')}e{int(e)}"


def smooth(y, bins, groups):
    """Moving average that never mixes two layers. groups: number of the layer of every bin"""
    if bins < 2:
        return y
    y, out = np.asarray(y, float), np.array(y, float)
    for g in np.unique(groups):
        i = np.flatnonzero(groups == g)
        k = np.ones(bins)
        out[i] = np.convolve(y[i], k, "same") / np.convolve(np.ones(len(i)), k, "same") if len(i) >= bins else y[i].mean()
    return out
