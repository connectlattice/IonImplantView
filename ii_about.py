# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Shahbaz Afzal and the IonImplantView contributors
"""Name, version and addresses of the program, in one place. It imports nothing slow."""
import sys
from pathlib import Path

APP = "IonImplantView"
VERSION = "1.0"
HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))    # also right inside the .exe
ICON = "ionimplantview.ico"
MANUAL = f"{APP}_Manual.pdf"
COPYRIGHT = f"Copyright (C) 2026 Shahbaz Afzal and the {APP} contributors"
WEBSITE = "https://connectlattice.net"
EMAIL = "shahbazafzal2216@gmail.com"
SOURCE = f"https://github.com/connectlattice/{APP}"
RELEASES = f"https://api.github.com/repos/connectlattice/{APP}/releases?per_page=20"
STRIP = "#1B7F45"                      # green of the title strip
