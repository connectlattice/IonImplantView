# SPDX-License-Identifier: GPL-3.0-only
"""Writes made-up files in the format of SRIM for the tests and for the pictures of the manual: python tests/made_up.py FOLDER

Nothing here was calculated with SRIM. The profiles are simple bell curves with invented numbers and names.
"""
import sys
from pathlib import Path

import numpy as np

ATOMS = {"Zn": 65.4, "O": 16.0, "Ga": 69.7, "Mg": 24.3, "Ne": 20.0}
FILM = [("Film A", 600.0, 8.2e22, 5.5, [("Zn", 50), ("O", 50)]), ("Buffer B", 300.0, 1.05e23, 3.6, [("Mg", 50), ("O", 50)]), ("Wafer C", 3000.0, 9.4e22, 5.9, [("Ga", 40), ("O", 60)])]
ED = {"Zn": 30, "O": 28, "Ga": 25, "Mg": 27}
RULE = "=" * 68


def e(v, digits=6):
    """1234.5 as 1234.50E+00, the way SRIM writes its tables"""
    if v == 0:
        return "0000.00E+00"
    p = int(np.floor(np.log10(abs(v)))) - 3
    return f"{v / 10.0 ** p:07.2f}E{p:+03d}"


def depth(v):
    p = int(np.floor(np.log10(v))) - 5
    return f"{v / 10.0 ** p:06.0f}.E{p:+03d}"


def rough_(v):
    """600 as 6.E+02: SRIM gives only one digit in some files"""
    return f"{v:.0E}".replace("E", ".E")


def exact(v):
    return f"{v * 100:.0f}.E-02"


def head(kind, ion, energy, title, layers, ions, quick, width=rough_):
    out = [f"====== {title:<33}=======", "        SRIM-2013.00", "=" * 42, f"    {kind}     ", "  See SRIM Outputs\\TDATA.txt for calc. details", "=" * 42]
    if quick:
        out += [f"====== TRIM Calc.= {ion}({energy:g} keV) ==> Film A(  1 um) ====", "-" * 78, "-" * 68, "    Recoil/Damage Calculations made with Kinchin-Pease Estimates    ", "-" * 68]
    out += [" See file :  SRIM Outputs\\TDATA.txt for calculation data", f" Ion    = {ion:>2}   Energy = {energy:g} keV", "============= TARGET MATERIAL ======================================"]
    for i, (name, w, n, rho, el) in enumerate(layers, 1):
        out += [f"Layer  {i} : {name}", f"Layer Width = {width(w)} A ;", f"  Layer # {i}- Density = {n / 1e22:.3f}E22 atoms/cm3 = {rho} g/cm3"]
        out += [f"  Layer # {i}- {s:>2} = {f:<4g} Atomic Percent = {f:<4g} Mass Percent" for s, f in el]
    return out + [RULE, f" Total Ions calculated ={ions:.2f}"]


def calculation(folder, ion="Ne", energy=60.0, rp=900.0, layers=FILM, end=2500.0, bins=100, start=0.0, ions=20000, quick=False, seed=1, title=None, binding=3, skip=()):
    """One TRIM calculation. Returns the numbers behind it"""
    rng = np.random.default_rng(seed)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    title = title or f"{ion} ({energy:g}) into {layers[0][0]}"
    step = (end - start) / bins
    d = start + step * np.arange(1, bins + 1)
    x = d - step / 2
    b = np.cumsum([0] + [k[1] for k in layers])
    b[-1] = max(b[-1], end)
    layer = np.clip(np.searchsorted(b, x, side="right") - 1, 0, len(layers) - 1)

    def noise(size=0.03):
        return np.clip(1 + size * rng.standard_normal(bins), 0.5, 1.5)
    sd = rp * 0.33
    ranges = np.exp(-(x - rp) ** 2 / (2 * sd ** 2)) / (sd * np.sqrt(2 * np.pi)) * 0.98 * 1e8 * noise(0.05)            # (atoms/cm³)/(atoms/cm²)
    damage = np.exp(-(x - rp * 0.75) ** 2 / (2 * (rp * 0.42) ** 2)) * energy * 1000 * 0.42 / (rp * 1.0) * noise()               # eV/Å to recoils
    se = energy * 1000 * 0.5 / (rp * 1.25) / (1 + np.exp((x - rp * 1.15) / (rp * 0.16))) * noise(0.01)
    rec_ion, ph_ion = damage * 0.35, damage * 0.04
    columns = [(i, s, f) for i, k in enumerate(layers) for s, f in k[4]]
    absorbed = np.array([np.where(layer == i, damage * 1.002 * f / 100, 0) for i, _, f in columns]).T
    tdam = damage * 1.002 - rec_ion + ph_ion
    ed = np.array([1 / sum(f / 100 / ED[s] for s, f in k[4]) for k in layers])[layer]
    nrt = 0.8 * tdam / (2 * ed)
    knock = nrt * 0.12
    if quick:
        vac = np.column_stack([nrt * 0.3, nrt * 0.7])
    else:
        vac = np.column_stack([knock, *(np.where(layer == i, 1.6 * nrt * f / 100, 0) for i, _, f in columns)])
    ph_rec = np.clip(tdam - ph_ion - (vac.sum(axis=1) if quick else vac[:, 1:].sum(axis=1)) * binding, 0, None)

    def table(name, kind, unit, heads, cols, rough=True, tail=(), extra=()):
        if name in skip:
            return
        lines = head(kind, ion, energy, title, layers, ions, quick, rough_ if rough else exact)
        lines += [*extra, RULE, f"  Table Units are  >>>> {unit}  <<<<  ", RULE, *heads, "  ".join(["-----------"] * (len(cols.T) + 1))]
        lines += ["  ".join([depth(a + 0.01), *(e(v) for v in row)]) + "  " for a, row in zip(d, cols)]
        (folder / f"{name}.txt").write_bytes("\r\n".join([*lines, *tail, ""]).encode("latin-1"))
    total = float((vac.sum(axis=1) if quick else vac[:, 1:].sum(axis=1)).sum() * step)
    table("VACANCY", "Ion and Target VACANCY production", "Vacancies/(Angstrom-Ion)", ["   TARGET  "], vac, extra=[f" Total Target Vacancies     = {total:.0f} /Ion"],
          tail=["", f" To convert to Energy Lost - multiply by Average Binding Energy =  {binding}  eV/Vacancy"])
    table("RANGE", "ION and final RECOIL ATOM Distributions", "(Atoms/cm3) / (Atoms/cm2)", ["   DEPTH  "], np.column_stack([ranges, np.zeros(bins)]) if quick else np.column_stack([ranges, vac[:, 1:] * 1.02e8]),
          extra=[f" Ion Average Range =   {rp / 100:.3f}E+02 A   Straggling =   {sd / 100:.3f}E+02 A"])
    table("IONIZ", "Ion and Recoil IONIZATION", "eV /(Angstrom-Ion)", ["  TARGET  "], np.column_stack([se, rec_ion]), rough=False)
    table("PHONON", "Ion and Recoil PHONONS", "Phonons /(Angstrom-Ion)", ["  DEPTH  "], np.column_stack([ph_ion, ph_rec]))
    table("E2RECOIL", "Energy transferred to RECOILS", "eV /(Angstrom-Ion)", ["   DEPTH  "], np.column_stack([damage, absorbed.sum(axis=1)]) if quick else np.column_stack([damage, absorbed]), rough=False)
    lat = np.column_stack([rp * 0.2 * (0.4 + 0.6 * np.minimum(x / rp, 1.2)) * noise(0.04) * k for k in (1, 1.25, 1.55, 0.85)])
    table("LATERAL", "LATERAL SPREAD OF IONS", "Angstrom", ["  TARGET  "], lat, rough=False)
    if not quick:
        table("NOVAC", "Replacement Collisions\n".rstrip(), "Number /(Angstrom-Ion)", ["  DEPTH  "], (nrt * 0.06)[:, None])
    if "TDATA" not in skip:
        t = head("Data  of  TRIM  Calculation", ion, energy, title, [], ions, quick)
        cut = next(i for i, k in enumerate(t) if "See file" in k)
        t = t[:cut] + [f"Ion = {ion:>2} (10)   Ion Mass= {ATOMS[ion]:08.4f}", f"Energy  = {energy * 1000:.0f}.E-03 keV", "Ion Angle to Surface = 7 degrees", "============= TARGET MATERIAL ======================================"]
        for i, (name, w, n, rho, el) in enumerate(layers, 1):
            t += [f"  Layer # {i} - {name}", f"  Layer # {i} - Bottom Depth=     {rough_(b[i])} A", f"  Layer # {i}- Density = {n / 1e22:.3f}E22 atoms/cm3 = {rho} g/cm3"]
            t += [f"  Layer # {i}- {s:>2} = {f:<4g} Atomic Percent = {f:<4g} Mass Percent" for s, f in el] + [RULE]
        for _, s, _ in columns:
            t += [f"Target energies for target atom = {s:>2}", f"    Displacement = {ED[s]} eV, Binding = {binding} eV, Surface = 3 eV"]
        t += [RULE, f"Depth Range of Tabulated Data=  {start:.0f}.E+00  -  {depth(end)}  Angstroms", RULE, f"Total Ions calculated =  {ions:06d}",
              f"Average Vacancy/Ion   =   {depth(total)}", RULE,
              f"Total Backscattered Ions=  {ions // 100} ", f"Total Transmitted Ions  =  {ions // 100} ", RULE]
        (folder / "TDATA.txt").write_bytes("\r\n".join([*t, ""]).encode("latin-1"))
    return {"x": x, "step": step, "range": ranges, "tdam": tdam, "nrt": nrt, "vac": vac, "se": se, "n": np.array([k[2] for k in layers])[layer]}


def collisions(path, ion="Ne", energy=60.0, ions=300, quick=False, seed=3):
    """COLLISON.txt with a spectrum that falls like 1/T²"""
    rng = np.random.default_rng(seed)
    out = ["=" * 30 + " SRIM-2013.00 " + "=" * 30, f"\u00b3     Ion Name   =     {ion}                \u00b3", f"\u00b3     Ion Energy ={energy:011.1f} keV      \u00b3",
           "==========================  COLLISION HISTORY  ======================="]
    if quick:
        out.append("\u00b3=> Recoils Calculated with Kinchin-Pease Theory (Only Vacancies Calc) <=\u00b3")
    total = 0
    for i in range(1, ions + 1):
        for u in rng.random(12):
            T = 30 / (1 - u * (1 - 30 / 20000))
            v = max(1, int(0.8 * T * 0.7 / 56))
            total += v
            row = f"\u00b3{i:05d}\u00b3{e(energy * (1 - u * 0.5))}\u00b3{e(900 * rng.random() + 1)}\u00b3 1000.E-02\u00b3 1000.E-02\u00b30045.10\u00b3 {'Zn' if rng.random() < 0.5 else ' O'} \u00b3{e(T)}\u00b3"
            out.append(row + (f"{v:07.1f}\u00b3" if quick else " <== Start of New Cascade  \u00b3"))
            if not quick and v > 1:
                out.append(f"\u00b3          Summary of Above Cascade ==> \u00b3{e(T)}\u00b3{v + 1:06d}\u00b3{v:06d}\u00b3000001\u00b3{v:06d}\u00b3")
    Path(path).write_bytes("\r\n".join(out + [""]).encode("latin-1"))
    return total / ions


def positions(path, ion="Ne", energy=60.0, rp=900.0, n=1500):
    rng = np.random.default_rng(5)
    out = ["=" * 30 + " SRIM-2013.00 " + "=" * 30, "====== SRIM Outputs\\RANGE_3D.txt : File of Final Ion Positions =====", "", f"Ion = {ion} (10)   Ion Mass= 020.0000", f"Energy  = {energy * 1000:.0f}.E-03 keV",
           "Ion       Depth  X   Lateral Y   Lateral Z  ", "-------  ----------- ----------- -----------"]
    out += [f"{i:07d}   {abs(rng.normal(rp, rp * 0.33)):.4E} {rng.normal(0, 260):11.4E} {rng.normal(0, 260):11.4E}" for i in range(1, n + 1)]
    Path(path).write_bytes("\r\n".join(out + [""]).encode("latin-1"))


MAP_FILES = {"Range-3D": ("Final ION DISTRIBUTION", "ION DISTRIBUTION Units are  >>>>  (Atoms/cm3)/(Atoms/cm2)  <<<<", "final ION POSITIONS"),
             "Vacancy-3D": ("Target Atom VACANCIES", "Target Atom VACANCIES =  Vacancies/(Angstrom-Ion) <<<<", "target VACANCIES"),
             "Ioniz-3D": ("Ion and Recoil IONIZATION", "Ionization Energy Units are  >>>>  eV /(Angstrom-Ion)  <<<<", "target Ionization")}


def maps(folder, ion="Ne", energy=60.0, rp=900.0, layers=FILM, end=2500.0, cells=50, ions=20000, title=None, seed=8):
    """The files TRIM saves from its 3D plots: a grid of depth and position across the beam. Made-up bell shapes"""
    rng = np.random.default_rng(seed)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    title = title or f"{ion} ({energy:g}) into {layers[0][0]}"
    step = end / cells
    d = step * np.arange(1, cells + 1)
    x, y = d - step / 2, (np.arange(1, cells + 1) - cells // 2) * step
    sd = rp * 0.33
    across = lambda w: np.exp(-y ** 2 / (2 * w ** 2)) / (w * np.sqrt(2 * np.pi)) * step              # shares of the cells across the beam
    ions_ = (np.exp(-(x - rp) ** 2 / (2 * sd ** 2)) / (sd * np.sqrt(2 * np.pi)) * 0.98e8)[:, None] * np.array([across(rp * 0.2 + 0.3 * xi) for xi in x])
    vac = (np.exp(-(x - rp * 0.75) ** 2 / (2 * (rp * 0.42) ** 2)) * 1.2)[:, None] * np.array([across(rp * 0.15 + 0.35 * xi) for xi in x])
    ioniz = (energy * 1000 * 0.5 / (rp * 1.25) / (1 + np.exp((x - rp * 1.15) / (rp * 0.16))))[:, None] * np.array([across(rp * 0.1 + 0.3 * xi) for xi in x])
    for name, z in (("Range-3D", ions_), ("Vacancy-3D", vac), ("Ioniz-3D", ioniz)):
        z = z * np.clip(1 + 0.05 * rng.standard_normal(z.shape), 0, None)
        kind, units, what = MAP_FILES[name]
        out = [f"====== {title:<33}=======", "        SRIM-2013.00", "=" * 40, f"        {kind}        ", " This is a special 3-D array of 100x100 values.  ",
               " These values can be used as input to other graphics software.", "=" * 40, f"====== TRIM Calc.=  {ion}({energy:g} keV) ==> {layers[0][0]}( 250 nm) ====", "-" * 78,
               " See file :  SRIM Outputs\\TDATA.txt   for calculation data", f" Ion    = {ion:>2}   Energy = {energy:g} keV", "============= TARGET MATERIAL ======================================"]
        for i, (lname, w, n, rho, el) in enumerate(layers, 1):
            out += [f"Layer {i} : {lname}", f"Layer Width = {rough_(w)} A ;", f"  Layer # {i}- Density = {n / 1e22:.3f}E22 atoms/cm3 = {rho} g/cm3"]
            out += [f"  Layer # {i}- {s:>2} = {f:<4g} Atomic Percent = {f:<4g} Mass Percent" for s, f in el]
        out += [RULE, f" Total Ions calculated ={ions:09.2f}", "=" * 77, f"       {units}  ", "=" * 77,
                f"             Below is an array of 10,000 values of {what}.", "             The values form a 100x100 spatial array.",
                "  TARGET     The depth values are in the first column, on the left.", f"  DEPTH      The grid of values are spaced at intervals of >>  {step / 10:g} nm <<",
                f"  (Ang)      The Beam enters the target at column #{cells // 2} of the top row.", "----------- " + "-" * 67]
        out += ["  ".join([depth(a + 0.01), *(e(v) for v in row)]) for a, row in zip(d, z)]
        (folder / f"{name}.txt").write_bytes("\r\n".join(out + [""]).encode("latin-1"))
    return {"x": x, "y": y, "ions": ions_, "step": step}


def stopping(path):
    E = np.logspace(1, 4, 40)
    out = [" " + "=" * 66, "              Calculation using SRIM-2006 ", "              SRIM version ---> SRIM-2013.00", "", " Disk File Name = Neon in Film A.txt", "", " Ion = Neon [10] , Mass = 20 amu", "",
           " Density =  5.5000E+00 g/cm3 = 8.2000E+22 atoms/cm3", " Stopping Units =  MeV/(mg/cm2) ", ""]
    for v in E:
        k, unit = (v / 1000, "MeV") if v >= 1000 else (v, "keV")
        R = 14 * v ** 0.98
        L, lu = (R / 1e4, "um") if R >= 1e4 else (R, "A ")
        out.append(f"  {k:6.2f} {unit}   {0.6 * v ** 0.5 / (1 + v / 9000):.3E}  {2.1 / (1 + (v / 25) ** 0.7):.3E}  {L:7.2f} {lu}  {L * 0.33:7.2f} {lu}   {L * 0.25:7.2f} {lu}")
    out += ["-" * 59, " Multiply Stopping by        for Stopping Units", "  5.5000E+01                eV/Angstrom ", ""]
    Path(path).write_bytes("\r\n".join(out).encode("latin-1"))


def write_all(folder):
    folder = Path(folder)
    calculation(folder / "Ne_60keV_full")
    collisions(folder / "Ne_60keV_full" / "COLLISON.txt")
    positions(folder / "Ne_60keV_full" / "RANGE_3D.txt")
    maps(folder / "Ne_60keV_full")              # another grid than the tables, as TRIM's 3D plots often have
    calculation(folder / "Ne_60keV_quick", quick=True, seed=2)
    calculation(folder / "Ne_30keV_full", energy=30.0, rp=480.0, seed=4)
    calculation(folder / "Ne_100keV_full", energy=100.0, rp=1450.0, seed=6, end=3000.0)
    calculation(folder / "Fine", end=900.0, seed=7)
    stopping(folder / "Neon in Film A.txt")


if __name__ == "__main__":
    write_all(sys.argv[1])
