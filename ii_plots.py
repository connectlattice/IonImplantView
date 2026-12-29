# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Shahbaz Afzal and the IonImplantView contributors
"""Drawing functions shared by the screen and by the exported figures."""
from __future__ import annotations

from math import ceil

from dataclasses import dataclass, field as _field, replace
from functools import lru_cache

import matplotlib
import numpy as np
from matplotlib import font_manager
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties
from matplotlib.markers import MarkerStyle
from matplotlib.path import Path
from matplotlib.textpath import TextPath
from matplotlib.ticker import AutoMinorLocator, LogLocator, MaxNLocator, MultipleLocator
from matplotlib.transforms import Affine2D

from ii_colors import PALETTES, curve_colors

BLUE, RED, INK = "#1F5FA8", "#C4401F", "#1E2329"
TINTS = ("#E8EEF7", "#FBF0DC", "#E6F3EA", "#F3E8F2", "#EDEFF2", "#FBE9E4")      # behind the layers

_installed = {f.name for f in font_manager.fontManager.ttflist}
matplotlib.rcParams["font.family"] = "sans-serif"
matplotlib.rcParams["font.sans-serif"] = [
    f for f in ("Arial", "Helvetica", "Liberation Sans", "DejaVu Sans") if f in _installed]
matplotlib.rcParams["mathtext.default"] = "regular"
matplotlib.rcParams["axes.unicode_minus"] = True
matplotlib.rcParams["svg.fonttype"] = "none"   # text stays editable
matplotlib.rcParams["pdf.fonttype"] = 42


@dataclass
class Axis:
    """User settings of one axis, in base units (nm, cm⁻³, dpa ...). None = automatic."""
    lo: float | None = None
    hi: float | None = None
    step: float | None = None
    minor: int = 0             # minor ticks between two major ticks
    alt: bool = False          # the other scale: log instead of linear, or the other way round


# The symbols of Origin, with their numbers there (LabTalk: set -k). STROKES have no inside
SHAPES = {"s": 1, "o": 2, "^": 3, "v": 4, "D": 5, "<": 15, ">": 16, "h": 17, "*": 18, "p": 19}
STROKES = {"+": 6, "x": 7, "a": 8, "_": 9, "|": 10}
# what is inside a symbol (set -kf): filled, empty, a dot, +, ×, − or |, or one half filled
FILLS = {"solid": 0, "open": 1, "dot": 2, "+": 4, "x": 5, "-": 6, "|": 7, "top": 8, "right": 9, "bottom": 10, "left": 11}


@dataclass
class Mark:
    """How the curves of one tab are drawn: the tab Lines and symbols of the window Graph properties"""
    plot: str = "line"         # "line", "scatter" or "both"
    symbol: str = "o"          # one of SHAPES or STROKES
    fill: str = "solid"        # one of FILLS
    each: bool = False         # the next symbol for every curve
    size: float = 4            # of the symbols, points
    edge: float = 0            # of the symbols, points. 0 = automatic
    every: int = 0             # 1 = a symbol at every point, 5 = at one of five points, 0 = automatic
    width: float = 0           # of the line, points. 0 = as in the Export window

    @property
    def rim(self):
        """Thickness of the edge in points. The automatic one grows with the symbol"""
        return self.edge or min(1.5, 0.3 + 0.16 * self.size)


# tab: its usual look
MARKS = {k: Mark() for k in ("both", "ions", "vac", "dpa", "loss", "lateral", "recoils", "stop")}


@dataclass
class Style:
    """Defaults for exported figures."""
    width_mm: float = 80
    height_mm: float = 60
    label_pt: float = 18
    tick_pt: float = 12
    frame_lw: float = 2
    line_lw: float = 1.5
    dpi: int = 600
    fmt: str = "tiff"
    a_color: str = BLUE       # ions, electronic energy loss
    b_color: str = RED        # damage, nuclear energy loss
    depth: str = "nm"         # unit of the depth axis
    layers: bool = True       # colors and names of the layers behind the curves
    axes: dict = _field(default_factory=dict)      # axis name: Axis
    marks: dict = _field(default_factory=dict)     # tab: Mark, only those the user has changed
    small: float = 1          # size of the symbols compared with the one set in Graph properties
    frame: bool = False       # width_mm and height_mm are those of the frame of the axes, not of the whole figure (Origin)

    def mark(self, kind, own=None):
        """own: the settings of one file, {field of Mark: value}"""
        return replace(self.marks.get(kind) or MARKS.get(kind) or Mark(), **(own or {}))

    @property
    def size_in(self):
        return self.width_mm / 25.4, self.height_mm / 25.4


FINE = 300                     # dpi below which small letters change their size noticeably
# Graphs in Origin: room around the frame in mm (left, right, bottom, top). With a frame of 80 x 60 mm this is a page of 4.092 x 3.252 inch
ROOM = 19.219, 4.718, 18.876, 3.725
NUMBERS = 4.7           # points from the frame to the numbers in Origin: 1.13 times the length of the ticks, also when they point inwards. Measured in Origin 2024
SCREEN = Style(label_pt=12, tick_pt=10, frame_lw=1.2, line_lw=1.6)


def _dress(ax, st: Style, xlabel, ylabel, ycolor=INK, nx=5, ny=5):
    for sp in ax.spines.values():
        sp.set_linewidth(st.frame_lw)
        sp.set_color(INK)
    ax.tick_params(labelsize=st.tick_pt, width=st.frame_lw * 0.75, length=max(3, st.tick_pt * 0.35),
                   direction="in", color=INK)
    if st.frame:
        ax.tick_params(which="both", pad=NUMBERS)
    ax.tick_params(axis="y", labelcolor=ycolor)
    ax.set_axisbelow(False)          # ticks stay visible on shaded areas
    ax.set_xlabel(xlabel, fontsize=st.label_pt, color=INK, labelpad=3 if st.frame else 2)
    ax.set_ylabel(ylabel, fontsize=st.label_pt, color=ycolor, labelpad=3 if st.frame else 2)
    ax.xaxis.set_major_locator(MaxNLocator(nx, steps=[1, 2, 5, 10], min_n_ticks=3))
    ax.yaxis.set_major_locator(MaxNLocator(ny, steps=[1, 2, 5, 10], min_n_ticks=3))


def _apply(ax, which, name, unit, st: Style, factor=1.0):
    """Range, increment and minor ticks chosen by the user. factor: base unit to shown unit."""
    # remembered, so the axis window can show and read the current range
    ax.fv_axes = {**getattr(ax, "fv_axes", {}), which: (name, unit, factor)}
    a = st.axes.get(name)
    if not a:
        return
    get, put = (ax.get_xlim, ax.set_xlim) if which == "x" else (ax.get_ylim, ax.set_ylim)
    lo, hi = get()
    lo = a.lo * factor if a.lo is not None else lo
    hi = a.hi * factor if a.hi is not None else hi
    log = (ax.get_xscale() if which == "x" else ax.get_yscale()) == "log"
    if lo < hi and not (log and lo <= 0):
        put(lo, hi)
    axis = ax.xaxis if which == "x" else ax.yaxis
    if log:
        return
    lo, hi = get()
    if a.step and (hi - lo) / (a.step * factor) <= 100:
        axis.set_major_locator(MultipleLocator(a.step * factor))
    if a.minor:
        axis.set_minor_locator(AutoMinorLocator(a.minor + 1))
        ax.tick_params(axis=which, which="minor", direction="in", width=st.frame_lw * 0.6,
                       length=max(2, st.tick_pt * 0.2), color=INK)


@lru_cache(maxsize=4096)                              # measuring letters is slow, and the same names come back
def _text_width(text, size):
    return TextPath((0, 0), text or " ", size=size, prop=FontProperties()).get_extents().width


def _occupied(axes, nx=160, ny=120, top=0.0):
    """Running count of the plot cells that a curve passes through."""
    grid = np.zeros((nx + 1, ny + 1))
    if top:
        grid[1:, int(ny * (1 - top)) + 1:] = 1
    f = np.linspace(0, 1, 40)[:, None, None]
    for ax in axes:
        for line in ax.get_lines():
            xy = np.column_stack([np.asarray(v, float) for v in line.get_data()])
            if not len(xy):
                continue
            if len(xy) == 1:                             # a single point counts too
                xy = np.repeat(xy, 2, axis=0)
            with np.errstate(all="ignore"):
                p = ax.transLimits.transform(ax.transScale.transform(xy)) * (nx, ny)
            p = (p[:-1] * (1 - f) + p[1:] * f).reshape(-1, 2)
            p = p[np.isfinite(p).all(axis=1)].astype(int)
            p = p[((p >= 0) & (p < (nx, ny))).all(axis=1)]
            grid[p[:, 0] + 1, p[:, 1] + 1] = 1
    return grid.cumsum(0).cumsum(1), nx, ny


def _free_spot(count, w, h, mx, my, any_spot=False):
    """Lower left corner of an empty place of size w x h (plot fractions), nearest to a corner; or None.
    any_spot: when nothing is empty, take the place with the fewest curves."""
    grid, nx, ny = count
    if w + 2 * mx > 1 or h + 2 * my > 1:
        return None
    x, y = np.meshgrid(np.linspace(mx, 1 - w - mx, 40), np.linspace(my, 1 - h - my, 40), indexing="ij")

    def cell(v, n):
        return np.clip(v * n, 0, n).astype(int)
    i0, i1 = cell(x - mx * 0.7, nx), np.minimum(cell(x + w + mx * 0.7, nx) + 1, nx)
    j0, j1 = cell(y - my * 0.7, ny), np.minimum(cell(y + h + my * 0.7, ny) + 1, ny)
    hits = grid[i1, j1] - grid[i0, j1] - grid[i1, j0] + grid[i0, j0]
    if hits.min() > 0 and not any_spot:
        return None
    far = np.minimum(x, 1 - w - x) + np.minimum(y, 1 - h - y) - 0.001 * y     # equal corners: take the top one
    far[hits > hits.min()] = np.inf
    k = np.unravel_index(np.argmin(far), far.shape)
    return x[k], y[k]


def _symbol_size(axes):
    """Size of the largest symbol on these axes, points"""
    return max((v.get_markersize() for ax in axes for v in ax.get_lines() if v.get_marker() not in ("None", "", " ", None)), default=0)


def _legend(ax, handles, labels, fs, cols, spot=(0, 0)):
    big = _symbol_size(ax.figure.axes)
    leg = ax.legend(handles, labels, loc="lower left", bbox_to_anchor=spot, fontsize=fs, ncols=cols, borderaxespad=0, borderpad=0.2, labelspacing=0.22,
                    handlelength=1.5, handletextpad=0.5, columnspacing=0.8, markerscale=min(1, 0.9 * fs / max(big, 1)),
                    framealpha=0.75, facecolor="white", edgecolor="none", fancybox=False)
    leg.set_in_layout(False)
    leg.set_zorder(10)
    return leg


def _highest(axes):
    """Height of the highest point of all curves, as a part of the plot"""
    top = 0.0
    for ax in axes:
        for line in ax.get_lines():
            xy = np.column_stack([np.asarray(v, float) for v in line.get_data()])
            with np.errstate(all="ignore"):
                p = ax.transLimits.transform(ax.transScale.transform(xy))
            p = p[np.isfinite(p).all(axis=1) & (p[:, 0] >= -0.01) & (p[:, 0] <= 1.01)]
            top = max(top, p[:, 1].max(initial=0))
    return min(top, 1.0)


def legend_inside(axes, w_pt, h_pt, st: Style):
    """Legend inside the frame that covers no curve and no layer name, for any number of curves.

    axes: the axes and, with two y axes, its twin. The real size of the legend is measured. It takes the largest text and the
    number of columns that fit in an empty place. When there is none, the y range grows to make room above the curves.
    """
    ax, top_ax = axes[0], axes[-1]
    handles, labels = ax.get_legend_handles_labels()
    n = len(labels)

    def cut(text):                                       # the fluence at the end stays
        name, comma, end = text.rpartition(", ") if "$" in text else (text, "", "")
        return shorten(name, len(name) - 2) + comma + end if len(name) > 12 and "$" not in name else text
    limit = w_pt if n < 9 else w_pt / 2 - 4              # many curves need two columns
    while (_text_width(long := max(labels, key=lambda t: _text_width(t, 10)), 10) / 10 + 2.6) * 6 + 12 > limit and cut(long) != long:
        labels = [cut(t) if t == long else t for t in labels]
    seen = FigureCanvasAgg(ax.figure).get_renderer()
    points = 72 / ax.figure.dpi
    real = {}
    for cols in range(1, min(n, 5) + 1):                 # everything in a legend grows with the letters: one measurement is enough
        box = _legend(top_ax, handles, labels, 10, cols).get_window_extent(seen)
        real[cols] = box.width * points / 10, box.height * points / 10
    r = _symbol_size(axes) / 2                           # symbols reach out from their point
    mx, my = (5 + st.frame_lw + r) / w_pt, (5 + st.frame_lw + r) / h_pt
    names = getattr(ax, "fv_top", 0)                     # height taken by the names of the layers
    exact = {}                                           # (letter size, columns): the size as drawn, in points

    def size(fs, cols):
        wide, high = exact.get((fs, cols)) or (real[cols][0] * fs, real[cols][1] * fs)
        return (wide + 1) / w_pt, (high + 1) / h_pt

    count = _occupied(axes, top=names)
    top = max(6.0, round(st.tick_pt * 0.85 * 2) / 2)
    fixed = any(st.axes.get(a.fv_axes["y"][0]) and st.axes[a.fv_axes["y"][0]].hi is not None for a in axes)

    def choose():
        """(letter size, columns, place, how far the y range has to grow)"""
        for fs in np.arange(top, 5.9, -0.5):
            for cols in real:
                if spot := _free_spot(count, *size(fs, cols), mx, my):
                    return fs, cols, spot, 1
        if fixed:                                        # the user's range is not changed: the place with the fewest curves
            for fs in np.arange(6, 3.9, -0.5):
                for cols in real:
                    if spot := _free_spot(count, *size(fs, cols), mx, my, any_spot=True):
                        return fs, cols, spot, 1
        best = None
        for fs in np.arange(min(top, 8), 3.9, -0.5):     # the flattest one with letters that can still be read
            fit = [(size(fs, c)[1], c) for c in real if size(fs, c)[0] + 2 * mx <= 1]
            if fit and (best is None or min(fit)[0] < best[0] - 0.02):
                best = (*min(fit), fs)
            if fit and min(fit)[0] <= 0.3:
                break
        if best is None:
            best = (size(4, 1)[1], 1, 4.0)
        h, cols, fs = best
        room = max(0.08, 1 - names - my - h - my)        # the curves end here, however low: they never run into the legend
        return fs, cols, (mx, 1 - names - my - h), 1 if fixed else _highest(axes) / room

    while True:
        fs, cols, spot, grow = choose()
        if (fs, cols) in exact:
            break
        # Small letters are rounded to whole pixels, so a legend can be a third larger than the size it was scaled from
        box = _legend(top_ax, handles, labels, fs, cols).get_window_extent(seen)
        exact[fs, cols] = box.width * points, box.height * points
    if grow > 1:
        for a in axes:                                   # same factor for both, so the zeros stay level
            lo, hi = a.get_ylim()
            a.set_ylim(lo, lo * (hi / lo) ** grow if a.get_yscale() == "log" else lo + (hi - lo) * grow)
    return _legend(top_ax, handles, labels, fs, cols, spot)


def has_legend(ax):
    """A single unnamed curve needs no legend."""
    return len(ax.get_legend_handles_labels()[1]) > 1


def _tick_chars(ax):
    ticks = [v for v in ax.get_yticks() if ax.get_ylim()[0] <= v <= ax.get_ylim()[1]]
    texts = ax.yaxis.get_major_formatter().format_ticks(ticks)
    return max((3.2 if "$" in t else len(t) for t in texts), default=3)      # "$" = power of ten


def _place(axes, w_pt, h_pt, st: Style, top_pt=0.0):
    """Margins worked out from the text size, so panels line up and nothing is cut off.

    st.frame (Origin): the frame of the axes has the size of the style, and the figure grows around it: always the same page,
    only long numbers or a second y axis need more. Returns the size of the figure in points"""
    if st.frame:
        fig = axes[0].figure
        w, h = (v * 72 for v in st.size_in)
        left, right, bottom, top = (v / 25.4 * 72 for v in ROOM)

        def edge(ax):
            return max(left, NUMBERS + st.tick_pt * 0.556 * _tick_chars(ax) + 3 + st.label_pt * 0.94 + 3)
        left, right = edge(axes[0]), edge(axes[1]) if len(axes) > 1 else right
        top += top_pt
        pw, ph = w + left + right, h + bottom + top
        fig.set_size_inches(pw / 72, ph / 72)
        for a in axes:
            a.set_position([left / pw, bottom / ph, w / pw, h / ph])
        return pw, ph

    def side(ax):
        return (st.label_pt * 1.3 + st.tick_pt * (0.56 * _tick_chars(ax) + 0.5) + 6) / w_pt
    left = side(axes[0])
    right = side(axes[1]) if len(axes) > 1 else (st.tick_pt * 0.9) / w_pt
    bottom = (st.label_pt * 1.4 + st.tick_pt * 1.4 + 2) / h_pt
    top = (top_pt + st.frame_lw + 2) / h_pt
    for a in axes:
        a.set_position([left, bottom, max(0.05, 1 - left - right), max(0.05, 1 - bottom - top)])
    return w_pt, h_pt


def shorten(text, n):
    return text if len(text) <= n else text[: n // 2 - 1] + "…" + text[-(n // 2 - 1):]


DEPTH = {"nm": 0.1, "Å": 1.0, "µm": 1e-4}                      # from Å
# axis name: (name in the axis window, log scale unless the user changes it)
AXES = {"x": ("Depth", False), "ions": ("Implanted ions", False), "vacancies": ("Vacancies", False), "dpa": ("NRT-dpa", False), "loss": ("Electronic energy loss", False), "nuclear": ("Nuclear energy loss", False), "lateral": ("Lateral spread", False),
        "y3": ("Lateral position", False), "T": ("Recoil energy", True), "pka": ("Recoils", True), "share": ("Share of recoils", False),
        "E": ("Ion energy", True), "stop": ("Electronic stopping", True), "nstop": ("Nuclear stopping", True), "range": ("Projected range", True)}


@dataclass
class Curve:
    label: str
    x: np.ndarray
    y: np.ndarray
    color: str | None = None
    ls: object = "-"
    marker: bool = False       # points without a line
    group: int | None = None


@dataclass
class View:
    """Everything one plot shows, without colors and sizes"""
    curves: list
    x: str                     # name of the x axis in AXES
    xlabel: str
    y: str
    ylabel: str
    xunit: str = ""
    yunit: str = ""
    layers: list = _field(default_factory=list)              # [(name, from, to), ...] in the unit of the x axis
    right: "View | None" = None                              # a second y axis
    xlim: tuple | None = None
    title: str = ""
    zero: bool = True                                        # the y axis starts at 0
    square: bool = False
    surface: dict | None = None                              # a 3D plot: x, y, z cells, style, angle, colors, note
    kind: str = ""                                           # the tab, for its lines and symbols (MARKS)


def is_log(st, name):
    a = st.axes.get(name)
    return AXES[name][1] != bool(a and a.alt)


def _log(ax, which, st, values):
    """Log axis whose range is not ruled by a few very small numbers"""
    v = np.concatenate([np.asarray(c, float) for c in values]) if values else np.array([])
    v = v[np.isfinite(v) & (v > 0)]
    (ax.set_xscale if which == "x" else ax.set_yscale)("log")
    if v.size:
        top = v.max()
        lo = v.min() if which == "x" else max(v.min(), top * 1e-5)
        (ax.set_xlim if which == "x" else ax.set_ylim)(lo / 1.15 if which == "x" else 10 ** np.floor(np.log10(lo)), top * (1.15 if which == "x" else 2.5))
    lo, hi = ax.get_xlim() if which == "x" else ax.get_ylim()
    decades = np.log10(hi / lo)
    most = 4 if st.label_pt > 14 else 7
    axis = ax.xaxis if which == "x" else ax.yaxis
    axis.set_major_locator(LogLocator(numticks=max(3, min(most, int(decades) + 2))))
    axis.set_minor_locator(_SmallTicks(subs=np.arange(2, 10) if decades < 7 else (1.0,), numticks=200))
    ax.tick_params(axis=which, which="minor", direction="in", width=st.frame_lw * 0.5, length=max(2, st.tick_pt * 0.2), color=INK, labelbottom=False, labelleft=False, labelright=False)


class _SmallTicks(LogLocator):
    """The small ticks of a log axis, and a tick at every decade where the large ticks leave one out (Origin does the same)"""
    def tick_values(self, vmin, vmax):
        ticks = super().tick_values(vmin, vmax)
        lo, hi = sorted((vmin, vmax))
        if lo > 0 and hi > 10 * lo:
            ticks = np.unique(np.append(ticks, 10.0 ** np.arange(np.ceil(np.log10(lo)), np.floor(np.log10(hi)) + 1)))
        return ticks


def _powers(v):
    """(factor, "10^20 ") for numbers that are too large or small for the axis. The power goes to the unit"""
    m = np.nanmax(np.abs(v)) if v.size else 0
    if not m or 0.01 <= m < 1e4:
        return 1.0, ""
    e = int(np.floor(np.log10(m)))
    return 10.0 ** -e, f"10$^{{{e}}}$ "


def _mathy(unit):
    return unit.replace("cm³", "cm$^3$").replace("cm²", "cm$^2$").replace("Å⁻¹", "Å$^{-1}$").replace("cm⁻³", "cm$^{-3}$").replace("nm⁻¹", "nm$^{-1}$").replace("ion⁻¹", "ion$^{-1}$").replace("−", "-")


@lru_cache(maxsize=None)
def symbol(shape, fill="solid"):
    """The marker of matplotlib for a symbol of Origin"""
    if shape in STROKES:
        return MarkerStyle((8, 2, 0) if shape == "a" else shape)
    if FILLS[fill] < 2:
        return MarkerStyle(shape)
    if FILLS[fill] > 7:
        return MarkerStyle(shape, fill)
    edge = MarkerStyle(shape)
    edge = edge.get_path().transformed(edge.get_transform())
    corners = edge.to_polygons()[0]
    a, b = corners, np.roll(corners, -1, axis=0)
    middle = corners[:-1].mean(axis=0) if np.allclose(corners[0], corners[-1]) else corners.mean(axis=0)

    def rim(angle):
        """Where a line from the middle in this direction leaves the symbol"""
        d, e = np.array([np.cos(angle), np.sin(angle)]), b - a
        with np.errstate(all="ignore"):
            det = d[0] * -e[:, 1] + d[1] * e[:, 0]
            v = a - middle
            t, u = (-v[:, 0] * e[:, 1] + v[:, 1] * e[:, 0]) / det, (d[0] * v[:, 1] - d[1] * v[:, 0]) / det
        return middle + d * max(t[(u >= -1e-9) & (u <= 1 + 1e-9) & (t > 0) & np.isfinite(t)])
    if fill == "dot":
        inside = [Path.unit_circle().transformed(Affine2D().scale(0.02).translate(*middle))]
    else:
        inside = [Path([rim(np.radians(k + 180)), rim(np.radians(k))]) for k in {"+": (0, 90), "x": (45, 135), "-": (0,), "|": (90,)}[fill]]
    path = Path.make_compound_path(edge, *inside)
    return MarkerStyle(path, transform=Affine2D().scale(2 * np.abs(path.vertices).max()))        # matplotlib makes it 1 wide: back to its size


def next_symbol(shape, i):
    """The symbol of curve i, when every curve has its own and the first one has this shape"""
    row = list(SHAPES if shape in SHAPES else STROKES)
    return row[(row.index(shape) + i) % len(row)]


def _curve(ax, x, y, st, kind, look, i=0, label=""):
    """One curve as a line, as symbols, or both, as set in the window Graph properties.

    look: (color, line style) and perhaps the settings of this file alone. i: number of the curve in the plot"""
    color, ls, own = (*look, {})[:3]
    m = st.mark(kind, own)
    style = {"color": color, "ls": ls if m.plot != "scatter" else "", "lw": m.width * st.small or st.line_lw, "label": label}
    shape = fill = ""
    if m.plot != "line":
        shape, fill = next_symbol(m.symbol, i) if m.each and "symbol" not in own else m.symbol, m.fill
        # automatic: every point in a scatter plot; on a line only so many that they do not touch, evenly spaced along the curve
        n = m.every if m.every > 1 else None if m.every or m.plot == "scatter" else 0.035 + 0.006 * m.size
        if isinstance(n, float) and not np.isfinite(y).all():          # gaps (log axes) would stop the spacing along the curve
            n = max(1, round(np.isfinite(y).sum() * n))
        inside = color if fill == "solid" or FILLS[fill] > 7 else "white"
        style |= {"marker": symbol(shape, fill), "ms": m.size * st.small, "mew": m.rim * st.small,
                  "mec": color, "mfc": inside, "markerfacecoloralt": "white", "markevery": n}
    line, = ax.plot(x, y, **style)
    line.fv_symbol = shape, fill                          # for Origin
    ax.fv_kinds = {**getattr(ax, "fv_kinds", {}), kind: True}
    return line


def _side(ax, view, st, colors, single, right=False, first=0):
    """Curves and y axis of one side"""
    log = is_log(st, view.y)
    keep = np.concatenate([np.asarray(c.y, float) for c in view.curves]) if view.curves else np.array([])
    keep = keep[np.isfinite(keep)]
    k, power = (1.0, "") if log else _powers(keep)
    for i, (c, look) in enumerate(zip(view.curves, colors), first):
        y = np.asarray(c.y, float) * k
        y = np.where(y > 0, y, np.nan) if log else y
        x = np.asarray(c.x, float)
        if is_log(st, view.x):
            y = np.where(x > 0, y, np.nan)
        if c.marker:                                     # many single ions: small dots, always
            dots, = ax.plot(x, y, ls="", marker="o", ms=st.line_lw * (0.9 if x.size > 3000 else 1.7), mec="none", mfc=look[0], alpha=0.55 if x.size > 1500 else 0.8, label=c.label)
            dots.fv_symbol = "o", "solid"
        else:
            _curve(ax, x, y, st, view.kind, look, i, c.label)
    n = 4 if st.label_pt > 14 else 6
    unit = _mathy(f"{power}{view.yunit}".strip())
    _dress(ax, st, "" if right else _mathy(view.xlabel) + (f" ({view.xunit})" if view.xunit else ""), view.ylabel + (f" ({unit})" if unit else ""),
           single or INK, nx=n, ny=n)
    if log:
        _log(ax, "y", st, [np.asarray(c.y, float) for c in view.curves])
    elif view.zero and keep.size and keep.min() >= 0:
        ax.set_ylim(0, (keep.max() * k or 1) * 1.12)
    ax.fv_factor = k
    if right:
        ax.yaxis.set_label_position("right")
        ax.yaxis.tick_right()
        ax.tick_params(axis="y", which="both", left=False, right=True)
    return k, unit


def draw(ax, view, st: Style, looks=None):
    """One plot. looks: [(color, line style), ...] of the curves"""
    if view.surface is not None:
        return _surface(ax, view, st)
    looks = looks or curve_colors(PALETTES["Default"], len(view.curves))
    looks = [(c.color or l[0], c.ls if c.ls != "-" else l[1], *l[2:3]) for c, l in zip(view.curves, looks)]
    two = view.right is not None and view.right.curves
    names = len(view.curves) == 1 and two
    k, unit = _side(ax, view, st, looks, st.a_color if names else None)
    axes = [(ax, view, k, unit)]
    if two:
        ax2 = ax.twinx()
        right = [(c.color or (st.b_color if names else l[0]), c.ls, *l[2:3]) for c, l in zip(view.right.curves, looks)]
        view.right.kind = view.right.kind or view.kind
        k2, unit2 = _side(ax2, view.right, st, right, st.b_color if names else None, True, len(view.curves))
        axes.append((ax2, view.right, k2, unit2))
    if is_log(st, view.x):
        _log(ax, "x", st, [np.asarray(c.x, float) for c in view.curves])
        if view.xlim:
            ax.set_xlim(max(view.xlim[0], ax.get_xlim()[0]), view.xlim[1])
    elif view.xlim:
        ax.set_xlim(*view.xlim)
    for a, v, kk, u in axes:
        _apply(a, "y", v.y, u, st, kk)
    _apply(ax, "x", view.x, view.xunit, st)
    if view.square:
        ax.set_aspect("equal", adjustable="datalim")
    if st.layers and len(view.layers) > 1:
        _layers(ax, view.layers, st)


def _surface(ax, view, st: Style):
    """3D ion distribution over depth and one lateral direction, with the depth profile along the beam (scaled), as in TRIM"""
    from matplotlib.colors import LinearSegmentedColormap
    s = view.surface
    fig = ax.figure
    box = ax.get_position().bounds
    ax.remove()
    ax = fig.add_axes(box, projection="3d", computed_zorder=False)
    x, y = np.meshgrid(np.asarray(s["x"], float), np.asarray(s["y"], float), indexing="ij")
    z = np.asarray(s["z"], float)
    k, power = _powers(z[np.isfinite(z)])
    z = z * k
    if s["style"] == "wire":
        ax.plot_wireframe(x, y, z, color=INK, lw=max(0.3, st.line_lw * 0.22), rcount=z.shape[0], ccount=z.shape[1])
    else:
        cmap = LinearSegmentedColormap.from_list("ions", ["#F2F4F7", s["color"], "#0B1F3A"])
        ax.plot_surface(x, y, z, cmap=cmap, rcount=z.shape[0], ccount=z.shape[1], lw=0.15, edgecolor=(0, 0, 0, 0.18), antialiased=True)
    prof = np.asarray(view.curves[0].y, float)
    if prof.max() > 0 and z.max() > 0:                   # the depth profile in the plane of the beam, scaled to the highest cell
        ax.plot(s["x"], np.zeros_like(prof), prof / prof.max() * z.max(), color=s["line"], lw=st.line_lw, zorder=10)
    ax.plot([s["x"][0], s["x"][-1]], [0, 0], [0, 0], color=s["line"], lw=st.line_lw * 0.8, zorder=10)        # the beam
    big = min(st.label_pt, max(10.0, st.label_pt * 0.58))          # the axes are slanted: smaller letters than in 2D
    small = min(st.tick_pt, max(8.5, st.tick_pt * 0.72))
    unit = _mathy(f"{power}{view.yunit}".strip())
    ax.set_xlabel(_mathy(view.xlabel) + f" ({view.xunit})", fontsize=big, labelpad=small * 0.6)
    ax.set_ylabel(f"{s['ylabel']} ({view.xunit})", fontsize=big, labelpad=small * 0.6)
    ax.set_zlabel(f"{view.ylabel} ({unit})" if unit else view.ylabel, fontsize=big, labelpad=small * 0.9)
    ax.tick_params(labelsize=small, pad=0)
    for a in (ax.xaxis, ax.yaxis, ax.zaxis):
        a.set_major_locator(MaxNLocator(4))
        a.pane.set_facecolor("#F7F8FA")
        a.pane.set_edgecolor("#C9CED6")
        a._axinfo["grid"]["linewidth"] = 0.4
    ax.set_xlim(s["x"][0], s["x"][-1])
    ax.set_ylim(s["y"][0], s["y"][-1])
    ax.set_zlim(0, max(z.max(), 1e-12) * 1.05)
    ax.set_box_aspect((1.7, 1, 0.75))
    elev, azim = s.get("angle") or (28, -58)
    ax.view_init(elev=elev, azim=azim)
    ax.fv_note = ax.text2D(0.0, 1.0, s["note"], transform=ax.transAxes, ha="left", va="top", fontsize=small * 0.95, color="#36404A", linespacing=1.15)
    ax.fv_axes = {}                                      # the axis window does not work on 3D plots


def fit_3d(ax, pad=4):
    """As large as the figure allows, with every label inside it and the drawing in the middle. pad in points.

    A 3D plot places its labels only when it is drawn, so every size is tried by drawing the empty axes at a low resolution
    (sizes are in points, so the result is the same at any resolution).
    """
    fig = ax.figure
    canvas, dpi = fig.canvas, fig.dpi
    hidden = [a for a in (*ax.collections, *ax.lines) if a.get_visible()]
    for a in hidden:
        a.set_visible(False)
    fig.set_dpi(72)
    agg = FigureCanvasAgg(fig)
    W, H, p = fig.bbox.width, fig.bbox.height, pad

    def extent():
        agg.draw()
        seen = agg.get_renderer()
        boxes = [a.get_tightbbox(seen) for a in (ax.xaxis, ax.yaxis, ax.zaxis)] + [t.get_window_extent(seen) for t in ax.texts]
        boxes = [b for b in boxes if b is not None and b.width > 0]
        return min(b.x0 for b in boxes), max(b.x1 for b in boxes), min(b.y0 for b in boxes), max(b.y1 for b in boxes)

    def place(k):
        """Axes box of size k, moved so that the drawing is in the middle. True if everything is inside"""
        x0 = y0 = (1 - k) / 2
        ax.set_position([x0, y0, k, k])
        left, right, low, high = extent()
        x0 += (W / 2 - (left + right) / 2) / W
        y0 += (H / 2 - (low + high) / 2) / H
        ax.set_position([x0, y0, k, k])
        left, right, low, high = extent()
        return left >= p and right <= W - p and low >= p and high <= H - p
    try:
        lo, hi = 0.3, 2.5
        for _ in range(9):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if place(mid) else (lo, mid)
        place(lo)
    finally:
        fig.set_dpi(dpi)
        fig.set_canvas(canvas)                           # the window keeps drawing it
        for a in hidden:
            a.set_visible(True)


def _layers(ax, layers, st):
    """Tints behind the layers. The names are written by name_layers when the size of the plot is known"""
    lo, hi = ax.get_xlim()
    ax.fv_layers = []
    for i, (name, a, b) in enumerate(layers):
        a, b = max(a, lo), min(b, hi)
        if b > a:
            ax.axvspan(a, b, color=TINTS[i % len(TINTS)], lw=0, zorder=0)
            ax.fv_bands = [*getattr(ax, "fv_bands", ()), (a, b)]
            ax.fv_layers.append((name, a, b))


def name_layers(axes, w_pt, h_pt, st):
    """Names of the layers along the top, where they fit. The curves stay below them. Returns the height they take"""
    ax = axes[0]
    size = max(6.0, st.tick_pt * 0.72)
    log = ax.get_xscale() == "log"
    lo, hi = ax.get_xlim()

    def at(v):
        return np.log(v / lo) / np.log(hi / lo) if log else (v - lo) / (hi - lo)
    out = []
    for name, a, b in getattr(ax, "fv_layers", ()):
        a, b = at(max(a, lo) if log else a), at(b)
        if _text_width(name, size) + 4 <= (b - a) * w_pt:
            out.append((name, (a + b) / 2))
    if not out:
        return
    room = (size * 1.25 + 3) / h_pt
    for a in axes:                                       # a little space above the curves, unless the user set the range
        s = st.axes.get(a.fv_axes["y"][0])
        if s and s.hi is not None:
            continue
        y0, y1 = a.get_ylim()
        a.set_ylim(y0, y0 * (y1 / y0) ** (1 / (1 - room)) if a.get_yscale() == "log" else y0 + (y1 - y0) / (1 - room * 0.8))
    for name, x in out:
        t = ax.text(x, 1 - 3 / h_pt, name, transform=ax.transAxes, ha="center", va="top", fontsize=size, color="#4A525C")
        t.set_in_layout(False)
    ax.fv_top = room


def fine_dpi(dpi):
    """Letters are rounded to whole pixels, so a coarse figure is arranged and drawn at a multiple of its resolution and then reduced"""
    return dpi * max(1, ceil(FINE / dpi))


def figure(view, st: Style, looks=None) -> Figure:
    """One panel of the exact size, with the legend inside when there is more than one curve."""
    fig = Figure(figsize=st.size_in, dpi=fine_dpi(st.dpi))               # arranged as it will be saved
    ax = fig.add_axes([0, 0, 1, 1])
    draw(ax, view, st, looks)
    finish(fig, st, *(v * 72 for v in st.size_in))
    return fig


def _fit_titles(axes, w, h):
    """A title longer than its axis gets smaller letters"""
    for a in axes:
        for t, room in ((a.xaxis.label, w), (a.yaxis.label, h)):
            if t.get_text() and (long := _text_width(t.get_text(), t.get_fontsize())) > room:
                t.set_fontsize(max(6, t.get_fontsize() * room / long))


def finish(fig, st, w, h):
    """Margins, titles, names of the layers and legend. w, h: size of the figure in points (with st.frame it follows from the frame)"""
    if fig.axes and fig.axes[0].name == "3d":           # a 3D plot fills the panel; it has no legend to place
        fit_3d(fig.axes[0])
        return
    w, h = _place(fig.axes, w, h, st)
    ax = fig.axes[0]
    box = ax.get_position()
    _fit_titles(fig.axes, 2 * w * min(box.x0 + box.width / 2, 1 - box.x0 - box.width / 2) - 4, 2 * h * min(box.y0 + box.height / 2, 1 - box.y0 - box.height / 2) - 4)
    name_layers(fig.axes, box.width * w, box.height * h, st)
    if has_legend(ax):
        for _ in range(4):                               # a new y range can change the margins, and then the space for the legend
            before = ax.get_position()
            legend_inside(fig.axes, before.width * w, before.height * h, st)
            w, h = _place(fig.axes, w, h, st)
            if np.allclose(before.bounds, ax.get_position().bounds, atol=1e-4):
                break
    else:
        _place(fig.axes, w, h, st)
