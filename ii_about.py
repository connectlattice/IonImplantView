# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Shahbaz Afzal and the IonImplantView contributors
"""Name, version and addresses of the program, in one place. It imports nothing slow."""
import sys
from pathlib import Path

APP = "IonImplantView"
VERSION = "1.1"
HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))    # also right inside the .exe
ICON = "ionimplantview.ico"
LOGO = HERE / "assets" / "ionimplantview_logo.png"
MANUAL = f"{APP}_Manual.pdf"
COPYRIGHT = f"Copyright (C) 2026 Shahbaz Afzal and the {APP} contributors"
WEBSITE = "https://connectlattice.net"
EMAIL = "shahbazafzal2216@gmail.com"
SOURCE = f"https://github.com/connectlattice/{APP}"
RELEASES = f"https://api.github.com/repos/connectlattice/{APP}/releases?per_page=20"
WINDOWS = sys.platform == "win32"     # Origin, the installer and the Windows title bar exist only there
DOWNLOAD = ".exe" if WINDOWS else ".AppImage"         # the file of a release that runs here
STRIP = "#1B7F45"                      # green of the title strip
