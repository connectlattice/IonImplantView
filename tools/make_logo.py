# SPDX-License-Identifier: GPL-3.0-only
"""Draws the logo, the icon, the picture of the start screen and the pictures of the installer in the colors of connectlattice.net. Needs cairosvg.

Everything is drawn here from simple shapes. The ion tracks come from the small random walk below, not from another program.
"""
import base64
import io
from pathlib import Path

import cairosvg
import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
NAVY, SEA, PINK, CREAM, CYAN, DEEP = "#13242e", "#bfe3ee", "#ff5cae", "#fbfbf2", "#5fd9e2", "#0a171f"


def tracks(n, reach, spread, seed, steps=60, wild=0.0):
    """Paths of n ions that start at 0,0 to the right, are deflected more and more, and stop near reach"""
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        stop = reach * (1 + 0.055 * rng.standard_normal())
        s = np.linspace(0, 1, steps)
        turn = np.cumsum(rng.standard_normal(steps) * spread * (0.25 + 1.6 * s ** 2)) / np.sqrt(steps)
        if rng.random() < wild:                          # a hard collision
            k = rng.integers(steps // 5, steps - 8)
            turn[k:] += rng.choice([-1, 1]) * rng.uniform(0.35, 1.0)
        step = stop / steps
        x, y = np.cumsum(np.cos(turn)) * step, np.cumsum(np.sin(turn)) * step
        out.append(np.column_stack([np.r_[0, x], np.r_[0, y]]))
    return out


def path(p, x0, y0):
    return "M" + "L".join(f"{x0 + x:.1f} {y0 + y:.1f}" for x, y in p)


def svg(w, h, body, defs=""):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}"><defs>{defs}</defs>{body}</svg>'


GLOW = f'<radialGradient id="g" cx="0.78" cy="0.4" r="0.95"><stop offset="0" stop-color="#1d4354"/><stop offset="0.55" stop-color="{NAVY}"/><stop offset="1" stop-color="{DEEP}"/></radialGradient>'


def layer(body, defs=""):
    """a 1024 px picture of shapes on the 512 px grid of the logo"""
    return picture(svg(512, 512, body, defs), 1024)


def bell(peak=332, width=60, size=330, x0=92, top=190, bottom=486):
    y = np.linspace(top, bottom, 160)
    x = x0 + size * np.exp(-((y - peak) / width) ** 2 / 2)
    edge = "M" + "L".join(f"{a:.1f} {b:.1f}" for a, b in zip(x, y))
    return edge, edge + f"L{x0} {bottom}L{x0} {top}Z"

def ball(x, y, r):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="url(#ball)"/><ellipse cx="{x - r * 0.33:.1f}" cy="{y - r * 0.38:.1f}" rx="{r * 0.27:.1f}" ry="{r * 0.18:.1f}" fill="#fff" fill-opacity="0.85" transform="rotate(-35 {x - r * 0.33:.1f} {y - r * 0.38:.1f})"/>'

def comet(x, y, r, length, lean, n):
    """a falling ion with a tail that fades out behind it; lean: sideways shift of the tail end per unit of length"""
    tx, ty = x - lean * length, y - length
    ux, uy = np.array([x - tx, y - ty]) / np.hypot(x - tx, y - ty)
    px, py = -uy * r * 0.82, ux * r * 0.82
    g = f'<linearGradient id="t{n}" gradientUnits="userSpaceOnUse" x1="{tx:.1f}" y1="{ty:.1f}" x2="{x}" y2="{y}"><stop offset="0" stop-color="{PINK}" stop-opacity="0"/><stop offset="1" stop-color="{PINK}" stop-opacity="0.85"/></linearGradient>'
    return g, f'<path d="M{x + px:.1f} {y + py:.1f}L{tx:.1f} {ty:.1f}L{x - px:.1f} {y - py:.1f}Z" fill="url(#t{n})"/>' + ball(x, y, r)

def star(x, y, r, o=1.0):
    k = r * 0.17
    return f'<path d="M{x} {y - r}Q{x + k} {y - k} {x + r} {y}Q{x + k} {y + k} {x} {y + r}Q{x - k} {y + k} {x - r} {y}Q{x - k} {y - k} {x} {y - r}Z" fill="{CREAM}" fill-opacity="{o}"/>'

BALL = f'<radialGradient id="ball" cx="0.38" cy="0.32" r="0.75"><stop offset="0" stop-color="#ffd3ea"/><stop offset="0.42" stop-color="{PINK}"/><stop offset="1" stop-color="#d42f86"/></radialGradient>'

def logo(small=False):
    """Ions fall on a surface and, below it, their distribution over the depth"""
    defs = (BALL +
            f'<linearGradient id="sky" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{DEEP}"/><stop offset="1" stop-color="#1c4152"/></linearGradient>'
            f'<linearGradient id="solid" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#24576a"/><stop offset="1" stop-color="#112833"/></linearGradient>'
            f'<linearGradient id="hill" gradientUnits="userSpaceOnUse" x1="92" y1="0" x2="424" y2="0"><stop offset="0" stop-color="#1f7f9a"/><stop offset="0.55" stop-color="{CYAN}"/><stop offset="1" stop-color="#c4fbf4"/></linearGradient>')
    surface = 190 if not small else 196
    edge, area = bell(peak=336 if not small else 344, width=60 if not small else 66, size=334 if not small else 366, x0=92 if not small else 66, top=surface)
    base = '<rect width="512" height="512" rx="92" fill="url(#sky)"/>'
    base += f'<path d="M0 {surface}H512V420Q512 512 420 512H92Q0 512 0 420Z" fill="url(#solid)"/>'
    if not small:                                                       # a quiet lattice in the solid
        for i, y in enumerate(range(surface + 32, 500, 38)):
            base += "".join(f'<circle cx="{x}" cy="{y}" r="4.5" fill="{SEA}" fill-opacity="0.16"/>' for x in range(34 + 19 * (i % 2), 500, 38))
    glow = f'<path d="{area}" fill="{CYAN}" fill-opacity="0.75"/>'
    fore = f'<path d="{area}" fill="url(#hill)"/>'
    top = f'<path d="M24 {surface}H488" stroke="{CREAM}" stroke-width="{18 if small else 9}" stroke-linecap="round" stroke-opacity="0.95"/>'
    if small:
        g, c = comet(322, 130, 52, 128, 0.25, 0)
        defs += g
        fore += top + c + ball(318, 344, 54)
    else:
        fore += f'<path d="{edge}" fill="none" stroke="#eafffc" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>'
        glow += "".join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{PINK}"/>' for x, y, r in ((322, 336, 40), (188, 122, 22), (388, 112, 26), (288, 152, 17)))
        fore += top
        # ions that have come to rest, most of them near the peak
        fore += "".join(ball(*p) for p in ((322, 336, 33), (250, 308, 15), (226, 368, 13), (365, 316, 11), (176, 330, 10), (158, 262, 7), (262, 404, 9), (150, 420, 6)))
        for n, (x, y, r, length, lean) in enumerate(((188, 122, 23, 90, 0.28), (288, 152, 17, 76, 0.28), (388, 112, 28, 84, 0.28))):
            g, c = comet(x, y, r, length, lean, n)
            defs += g
            fore += c
        # where the ions enter
        fore += "".join(f'<ellipse cx="{x}" cy="{surface}" rx="{a}" ry="{a * 0.24:.1f}" fill="none" stroke="{CREAM}" stroke-width="3" stroke-opacity="0.5"/>' for x, a in ((214, 30), (318, 22)))
        fore += star(452, 150, 24) + star(78, 112, 18, 0.9) + star(440, 282, 14, 0.85) + star(268, 48, 10, 0.7)
    img = layer(base, defs)
    mask = img.getchannel("A")
    halo = layer(glow, defs).filter(ImageFilter.GaussianBlur(1024 * 0.028))
    img.alpha_composite(halo)
    img.alpha_composite(layer(fore, defs))
    img.putalpha(mask)
    return img

def start():
    """1280 x 460: an accelerator, its beam line and chamber, and the beam that stops in a layered target"""
    y = 236
    b = [f'<rect width="1280" height="460" fill="{NAVY}"/>', '<rect width="1280" height="460" fill="url(#light)"/>']
    for x in range(0, 1281, 64):                          # quiet lattice pattern as on the website
        for k in range(0, 9):
            b.append(f'<circle cx="{x + 32 * (k % 2)}" cy="{k * 56 + 6}" r="2" fill="{SEA}" fill-opacity="0.13"/>')
    b.append(f'<path d="M0 372H1280" stroke="{SEA}" stroke-opacity="0.25" stroke-width="2"/>')
    # tank of the accelerator
    b.append(f'<rect x="38" y="{y - 74}" width="330" height="148" rx="74" fill="url(#tank)" stroke="{SEA}" stroke-width="4"/>')
    for x in (120, 203, 286):
        b.append(f'<path d="M{x} {y - 73}Q{x + 16} {y} {x} {y + 73}" fill="none" stroke="{NAVY}" stroke-opacity="0.55" stroke-width="5"/>')
    b.append(f'<circle cx="162" cy="{y + 4}" r="21" fill="{NAVY}" fill-opacity="0.25" stroke="{NAVY}" stroke-opacity="0.6" stroke-width="4"/>')
    for x in (100, 286):
        b.append(f'<path d="M{x - 22} 372L{x - 14} {y + 72}H{x + 14}L{x + 22} 372Z" fill="#2c5263" stroke="{SEA}" stroke-opacity="0.5" stroke-width="2"/>')
    # beam line with magnets and stands
    b.append(f'<rect x="368" y="{y - 10}" width="330" height="20" fill="#2c5263" stroke="{SEA}" stroke-width="3"/>')
    for x, w, h in ((398, 34, 66), (452, 22, 48), (506, 62, 84), (596, 22, 48)):
        b.append(f'<rect x="{x}" y="{y - h / 2}" width="{w}" height="{h}" rx="5" fill="#1d4354" stroke="{SEA}" stroke-width="3"/>')
        b.append(f'<path d="M{x + w / 2} {y + h / 2}V372" stroke="{SEA}" stroke-opacity="0.45" stroke-width="6"/>')
    # chamber
    b.append(f'<rect x="642" y="{y - 62}" width="96" height="124" rx="14" fill="#1d4354" stroke="{SEA}" stroke-width="4"/><rect x="632" y="{y - 74}" width="116" height="14" rx="5" fill="{SEA}"/>'
             f'<rect x="632" y="{y + 60}" width="116" height="14" rx="5" fill="{SEA}"/><path d="M690 {y - 74}V{y - 112}" stroke="{SEA}" stroke-width="7"/><path d="M660 {y + 74}V372M720 {y + 74}V372" stroke="{SEA}" stroke-opacity="0.45" stroke-width="6"/>')
    b.append(f'<circle cx="690" cy="{y}" r="28" fill="{NAVY}" stroke="{SEA}" stroke-width="4"/>')
    # the target, enlarged, with its layers
    for x, w, o in ((820, 118, 0.20), (938, 52, 0.32), (990, 256, 0.12)):
        b.append(f'<rect x="{x}" y="42" width="{w}" height="388" fill="{SEA}" fill-opacity="{o}"/>')
    b.append(f'<rect x="820" y="42" width="426" height="388" fill="none" stroke="{SEA}" stroke-opacity="0.7" stroke-width="3"/>')
    b.append(f'<path d="M738 {y - 20}L820 60M738 {y + 20}L820 412" stroke="{SEA}" stroke-opacity="0.35" stroke-width="2" stroke-dasharray="7 7"/>')
    inside = [p for p in tracks(230, 330, 0.30, 12, wild=0.09) if (np.abs(p[:, 1]) < 188).all() and (p[:, 0] < 418).all() and (p[:, 0] > -1).all()]
    b += [f'<path d="{path(p, 820, y)}" fill="none" stroke="{CYAN}" stroke-opacity="0.34" stroke-width="1.7" stroke-linejoin="round"/>' for p in inside]
    b += [f'<circle cx="{820 + p[-1, 0]:.1f}" cy="{y + p[-1, 1]:.1f}" r="4.2" fill="{PINK}"/>' for p in inside]
    b.append(f'<path d="M370 {y}H820" stroke="{PINK}" stroke-opacity="0.35" stroke-width="13"/><path d="M370 {y}H820" stroke="{CREAM}" stroke-width="4"/>')
    b.append(f'<circle cx="820" cy="{y}" r="7" fill="{CREAM}"/>')
    defs = (f'<linearGradient id="tank" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#e6f4f8"/><stop offset="0.5" stop-color="{SEA}"/><stop offset="1" stop-color="#6fa3b4"/></linearGradient>'
            f'<radialGradient id="light" cx="0.8" cy="0.5" r="0.6"><stop offset="0" stop-color="#235064"/><stop offset="1" stop-color="{NAVY}" stop-opacity="0"/></radialGradient>')
    return svg(1280, 460, "".join(b), defs)


# The left side of the last page of the installer, as in FerroView: for a screen at 100, 125, 150, 200 and 250 %
SIDES = {100: (202, 386), 125: (269, 515), 150: (336, 643), 200: (430, 824), 250: (534, 1022)}
WHO = ["PhD student at the", "Department of Materials Science", "and Engineering,", "Southern University of Science",
       "and Technology (SUSTech),", "Shenzhen, China"]


def side(mark):
    """534 x 1022 points: green strip, the logo, the name and who made the program"""
    png = io.BytesIO()
    mark.resize((550, 550), Image.LANCZOS).save(png, "PNG")
    font = 'font-family="Liberation Sans, Arial, Helvetica, sans-serif" text-anchor="middle"'
    b = ['<rect width="534" height="1022" fill="#eaf4ee"/>', '<rect width="19" height="1022" fill="#1b7f45"/>',
         f'<image x="139" y="122" width="275" height="275" href="data:image/png;base64,{base64.b64encode(png.getvalue()).decode()}"/>',
         f'<text x="276" y="483" {font} font-size="60" font-weight="bold" fill="#1e2329" textLength="440" lengthAdjust="spacingAndGlyphs">IonImplantView</text>',
         '<rect x="229" y="534" width="95" height="4" fill="#1b7f45"/>',
         f'<text x="276" y="590" {font} font-size="29" fill="#4a535b">Developed by</text>',
         f'<text x="276" y="637" {font} font-size="38" font-weight="bold" fill="#1e2329">Shahbaz Afzal</text>']
    b += [f'<text x="276" y="{689 + 37 * i}" {font} font-size="29" fill="#4a535b">{t}</text>' for i, t in enumerate(WHO)]
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 534 1022" preserveAspectRatio="none" width="{w}" height="{h}">' + "".join(b) + "</svg>"


def picture(text, width):
    return Image.open(io.BytesIO(cairosvg.svg2png(bytestring=text.encode(), output_width=width))).convert("RGBA")


def main():
    big, small = logo(), logo(True)
    big.resize((512, 512), Image.LANCZOS).save(ROOT / "assets/ionimplantview_logo.png")
    sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
    icons = [(small if s <= 32 else big).resize((s, s), Image.LANCZOS) for s in sizes]
    icons[-1].save(ROOT / "ionimplantview.ico", sizes=[(s, s) for s in sizes], append_images=icons[:-1])
    corner = Image.new("RGB", (138, 138), "white")
    corner.paste(im := big.resize((138, 138), Image.LANCZOS), (0, 0), im)
    corner.save(ROOT / "assets/installer.bmp")
    picture(start(), 1920).convert("RGB").save(ROOT / "assets/start.png")
    text = side(big)
    for scale, (w, h) in SIDES.items():
        page = cairosvg.svg2png(bytestring=text.format(w=w, h=h).encode(), output_width=w, output_height=h)
        Image.open(io.BytesIO(page)).convert("RGB").save(ROOT / f"assets/installer_side_{scale}.bmp")


if __name__ == "__main__":
    main()
