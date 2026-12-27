# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Shahbaz Afzal and the IonImplantView contributors
"""Color palettes for plots with several curves.

Default, Classic, Gray Scale and the three Lattice palettes are our own. Set1, Dark2 and Paired are from ColorBrewer, and
Viridis, Plasma, Inferno and Magma from Matplotlib; see THIRD_PARTY_NOTICES.txt.
"""
from __future__ import annotations

import colorsys
import re

# name: colors. Palettes in GRADIENTS run smoothly from one end to the other.
PALETTES = {k: ["#" + c for c in v.split()] for k, v in {
    "Default": "1F5FA8 C4401F 009E73 CC79A7 8A6D00 56B4E9 5B3A8E 6B7280",
    "Classic": "000000 FF0000 0000FF 008000 FF00FF 008080 808000 800000 000080 800080 FF8000 808080",
    "Set1": "E41A1C 377EB8 4DAF4A 984EA3 FF7F00 FFFF33 A65628 F781BF 999999",
    "Dark2": "1B9E77 D95F02 7570B3 E7298A 66A61E E6AB02 A6761D 666666",
    "Paired": "A6CEE3 1F78B4 B2DF8A 33A02C FB9A99 E31A1C FDBF6F FF7F00 CAB2D6 6A3D9A FFFF99 B15928",
    "Gray Scale": "000000 404040 808080 C0C0C0 FFFFFF",
    "Lattice": "13242E 1C5D73 2F9FAD 9BCBD8 FFC2E0 FF5CAE A8246B",
    "Lattice Sea": "0A171F 13242E 1D4354 2C7085 45A7B8 5FD9E2 BFE3EE",
    "Lattice Dusk": "13242E 3A2A55 6B2C6E A8246B E0447F FF7A6B FFB36B",
    "Viridis": "FDE724 B4DD2B 6BCD58 35B778 1E9C88 25828D 30678D 3D4989 472777 440154",
    "Plasma": "EFF821 FCC826 FA9D3A EC7853 D7566B BC3684 9B179E 7200A8 45029E 0C0786",
    "Inferno": "FCFEA4 F7D03B FB9906 ED6825 CE4346 A42C5F 781C6D 4A0B6A 1A0B41 000003",
    "Magma": "FBFCBF FEC88C FC9366 F0605D CC3E70 9E2E7E 711F81 440F75 170F3D 000003",
}.items()}
GRADIENTS = {"Gray Scale", "Lattice", "Lattice Sea", "Lattice Dusk", "Viridis", "Plasma", "Inferno", "Magma"}
LINE_STYLES = ["-", (0, (5, 1.5)), (0, (1.2, 1.2)), (0, (6, 1.5, 1.2, 1.5))]


def _rgb(c):
    return [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def _hex(rgb):
    return "#" + "".join(f"{round(255 * min(1, max(0, v))):02X}" for v in rgb)


def contrast_on_white(c):
    lin = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in _rgb(c)]
    return 1.05 / (0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2] + 0.05)


def curve_colors(colors, n, spread=False, reverse=False):
    """[(color, line style), ...] for n curves.

    spread: spaced evenly over the whole palette. Otherwise in list order, and when the
    colors run out they repeat with the next line style. Shades that would vanish on
    white paper are left out.
    """
    if spread and len(colors) > 1:
        rgb = [_rgb(c) for c in colors]
        fine = []
        for k in range(257):
            x = k / 256 * (len(rgb) - 1)
            i = min(int(x), len(rgb) - 2)
            fine.append(_hex([a + (b - a) * (x - i) for a, b in zip(rgb[i], rgb[i + 1])]))
        fine = [c for c in fine if contrast_on_white(c) >= 1.3] or fine
        if reverse:
            fine.reverse()
        return [(fine[round(i * (len(fine) - 1) / max(1, n - 1))], "-") for i in range(n)]
    use = [c for c in colors if contrast_on_white(c) >= 1.06] or ["#000000"]
    if reverse:
        use = use[::-1]
    return [(use[i % len(use)], LINE_STYLES[i // len(use) % len(LINE_STYLES)]) for i in range(n)]


def shades(c):
    """Two lighter, one middle and two darker versions, for the color menu."""
    h, _, s = colorsys.rgb_to_hls(*_rgb(c))
    return [_hex(colorsys.hls_to_rgb(h, l, s)) for l in (0.87, 0.75, 0.58, 0.38, 0.25)]


def parse_colors(text):
    """Hex codes in any layout: '#FF0000, 00A087 ...'"""
    return ["#" + m.upper() for m in re.findall(r"(?<![0-9A-Fa-f])#?([0-9A-Fa-f]{6})(?![0-9A-Fa-f])", text)]
