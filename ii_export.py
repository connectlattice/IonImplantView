# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Shahbaz Afzal and the IonImplantView contributors
"""Export: plotted data for Origin (Excel or text), image files and PowerPoint."""
from __future__ import annotations

from io import BytesIO

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from PIL import Image

from ii_plots import fine_dpi


def _rows(columns):
    for k in range(3):
        yield [c[k] for c in columns]
    for i in range(max(len(c[3]) for c in columns)):
        yield [float(f"{c[3][i]:.8g}") if i < len(c[3]) and np.isfinite(c[3][i]) else None for c in columns]


def save_origin_xlsx(tables, path):
    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter
    wb = Workbook(write_only=True)
    for name, columns in tables:
        ws = wb.create_sheet(name)
        for i in range(len(columns)):
            ws.column_dimensions[get_column_letter(i + 1)].width = 16
        for row in _rows(columns):
            ws.append(row)
    wb.save(path)


def save_origin_txt(columns, path):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        for row in _rows(columns):
            f.write("\t".join("" if v is None else str(v) for v in row) + "\r\n")


class Picture:
    """A figure drawn once at the final resolution and saved in any number of formats."""
    def __init__(self, fig, dpi):
        self.fig, self.dpi, self.size = fig, dpi, tuple(fig.get_size_inches())
        self._pixels = None

    def pixels(self):
        if self._pixels is None:
            old = self.fig.dpi
            fine = fine_dpi(self.dpi)
            self.fig.set_dpi(fine)
            canvas = FigureCanvasAgg(self.fig)
            canvas.draw()
            self._pixels = Image.fromarray(np.array(np.asarray(canvas.buffer_rgba())[..., :3]))   # plain RGB
            if fine != self.dpi:
                self._pixels = self._pixels.resize(tuple(int(v * self.dpi) for v in self.size), Image.LANCZOS)
            self.fig.set_dpi(old)
        return self._pixels

    def save(self, target, fmt):
        if fmt in ("pdf", "svg"):
            self.fig.savefig(target, format=fmt, facecolor="white")
            return
        opt = {"tiff": {"compression": "tiff_lzw"}, "jpg": {"quality": 95, "subsampling": 0}}.get(fmt, {})
        self.pixels().save(target, {"jpg": "JPEG"}.get(fmt, fmt.upper()), dpi=(self.dpi, self.dpi), **opt)


class Slides:
    """One PowerPoint file. Figures with the same title in a row share a slide."""
    def __init__(self):
        self.pages = []

    def add(self, title, picture):
        pic = BytesIO()
        picture.save(pic, "png")
        if not self.pages or self.pages[-1][0] != title:
            self.pages.append((title, []))
        self.pages[-1][1].append((pic, *picture.size))

    def save(self, path):
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.enum.text import MSO_ANCHOR
        from pptx.util import Inches, Pt
        prs = Presentation()
        prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
        layout = next(x for x in prs.slide_layouts if x.name == "Title Only")
        for title, pics in self.pages:
            slide = prs.slides.add_slide(layout)
            t = slide.shapes.title
            t.left, t.top, t.width, t.height = Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.8)
            t.text_frame.text = title
            t.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
            run = t.text_frame.paragraphs[0].runs[0].font
            run.size, run.bold, run.name, run.color.rgb = Pt(26), True, "Arial", RGBColor(0x1E, 0x23, 0x29)
            gap, W, H = 0.3, 12.333, 5.9
            k = min((W - gap * (len(pics) - 1)) / sum(w for _, w, _ in pics), H / max(h for *_, h in pics))
            x = (13.333 - k * sum(w for _, w, _ in pics) - gap * (len(pics) - 1)) / 2
            for pic, w, h in pics:
                pic.seek(0)
                shape = slide.shapes.add_picture(pic, Inches(x), Inches(1.2 + (H - k * h) / 2), Inches(k * w), Inches(k * h))
                shape.name = title
                x += k * w + gap
        prs.save(path)
