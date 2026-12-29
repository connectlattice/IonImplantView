# SPDX-License-Identifier: GPL-3.0-only
"""Measures whether the legend of a finished figure is free: inside the frame, on no curve or symbol and on no layer name."""
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg


def problems(fig):
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    seen, out = canvas.get_renderer(), []
    legs = [ax.get_legend() for ax in fig.axes if ax.get_legend()]
    if not legs:
        return out
    box, frame = legs[0].get_window_extent(seen), fig.axes[0].get_window_extent(seen)
    # the frame of the plot itself: half of its line lies inside
    line = fig.axes[0].spines["left"].get_linewidth() * fig.dpi / 72 / 2
    if box.x0 < frame.x0 + line or box.x1 > frame.x1 - line or box.y0 < frame.y0 + line or box.y1 > frame.y1 - line:
        out.append("frame")
    for ax in fig.axes:
        for c in ax.get_lines():
            p = c.get_transform().transform(np.column_stack([np.asarray(v, float) for v in c.get_data()]))
            f = np.linspace(0, 1, 60)[:, None, None]
            p = (p[:-1] * (1 - f) + p[1:] * f).reshape(-1, 2)
            w = c.get_linewidth() / 2
            if c.get_marker() not in ("None", None, "", " "):                 # the symbols stand out on both sides of the line
                w = max(w, (c.get_markersize() + c.get_markeredgewidth()) / 2)
            w *= fig.dpi / 72
            if ((p[:, 0] > box.x0 - w) & (p[:, 0] < box.x1 + w) & (p[:, 1] > box.y0 - w) & (p[:, 1] < box.y1 + w)).any():
                out.append(f"curve {c.get_label()}")
                break
        for t in ax.texts:
            b = t.get_window_extent(seen)
            if b.x0 < box.x1 and b.x1 > box.x0 and b.y0 < box.y1 and b.y1 > box.y0:
                out.append(f"text {t.get_text()}")
    return out
