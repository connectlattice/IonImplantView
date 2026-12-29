# SPDX-License-Identifier: GPL-3.0-only
"""Write THIRD_PARTY_NOTICES.txt: the licenses of everything that ends up inside IonImplantView.exe."""
import importlib.metadata as md
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXED = {   # packages whose wheels carry no license file
    "pyside6-essentials": "Qt for Python and the Qt 6 libraries, (C) The Qt Company Ltd. and contributors.\n"
                          "Used under the GNU LGPL version 3. Source code: https://download.qt.io/official_releases/QtForPython/\n"
                          "and https://download.qt.io/official_releases/qt/\n"
                          "LGPL version 3: https://www.gnu.org/licenses/lgpl-3.0.html (it extends the GPL version 3 in LICENSE)",
    "shiboken6": "Part of Qt for Python. Same terms as PySide6 above.",
}
OTHER = """Color palettes
--------------
The palette Nature (NPG) uses the colors of the npg palette of ggsci (https://github.com/nanxstats/ggsci), (c) Nan Xiao,
licensed under the GNU General Public License version 3. The colors were chosen after figures in journals of the
Nature Publishing Group; IonImplantView is not connected with Springer Nature.
The palettes Bold1, Bold2 and Moderate2 use colors from ColorBrewer, (c) 2002 Cynthia Brewer, Mark Harrower and The Pennsylvania
State University, licensed under the Apache License, Version 2.0 (https://www.apache.org/licenses/LICENSE-2.0).
The palettes Viridis, Plasma, Inferno and Magma were made by Nathaniel J. Smith, Stefan van der Walt and Eric Firing (CC0).
"""


def closure(names):
    """The packages in requirements.txt and everything they need on this computer."""
    seen, todo = {}, list(names)
    while todo:
        key = re.sub(r"[-_.]+", "-", todo.pop(0)).lower()
        if key in seen:
            continue
        try:
            dist = md.distribution(key)
        except md.PackageNotFoundError:
            continue
        seen[key] = dist
        todo += [re.match(r"[\w.-]+", r).group() for r in dist.requires or [] if "extra ==" not in r]
    return seen


def main():
    names = [re.match(r"[\w.-]+", line).group() for line in (ROOT / "requirements.txt").read_text().splitlines() if line.strip()]
    out = ["IonImplantView includes the software listed here. Each part keeps its own license.",
           "IonImplantView itself is licensed under the GNU GPL version 3, see LICENSE.\n",
           f"Python {sys.version.split()[0]}\n------\n(c) Python Software Foundation. License: https://docs.python.org/3/license.html\n",
           OTHER]
    for key, dist in sorted(closure(names).items()):
        texts = []
        for f in dist.files or []:
            if re.match(r"(licen[cs]es?|copying|notice)", f.name, re.I) and f.suffix.lower() not in (".py", ".pyc"):
                try:
                    t = f.locate().read_text(encoding="utf-8", errors="replace").strip()
                except OSError:
                    continue
                if t not in texts:
                    texts.append(t)
        title = f"{dist.metadata['Name']} {dist.version}"
        terms = dist.metadata.get("License-Expression") or ""
        body = FIXED.get(key) or "\n\n".join(texts) or f"License: {terms or 'see the project page'}"
        out.append(f"{title}\n{'-' * len(title)}\n" + (f"License: {terms}\n\n" if terms else "") + body + "\n")
    (ROOT / "THIRD_PARTY_NOTICES.txt").write_text("\n".join(out), encoding="utf-8")
    print(f"THIRD_PARTY_NOTICES.txt: {len(out) - 4} packages")


if __name__ == "__main__":
    main()
