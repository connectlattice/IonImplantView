# PyInstaller recipe. Use: python -m PyInstaller --noconfirm --clean IonImplantView.spec
# Makes dist/IonImplantView_app (the program in a folder; starts fast) and, on Windows, dist/IonImplantView.exe (one portable file).
import re
import subprocess
import sys

from PyInstaller.utils.hooks import collect_data_files


def x11_libraries():
    """Libraries that Qt needs to open a window on X11 and that many Linux systems do not have, taken from this computer"""
    names = ("libxcb-cursor.so.0", "libxcb-icccm.so.4", "libxcb-image.so.0", "libxcb-keysyms.so.1", "libxcb-render-util.so.0", "libxcb-render.so.0",
             "libxcb-util.so.1", "libxcb-xkb.so.1", "libxkbcommon-x11.so.0", "libxkbcommon.so.0", "libxcb-xinerama.so.0", "libxcb-shape.so.0",
             "libxcb-randr.so.0", "libxcb-shm.so.0", "libxcb-sync.so.1", "libxcb-xfixes.so.0", "libxcb-glx.so.0", "libX11-xcb.so.1")
    cache = subprocess.run(["/sbin/ldconfig", "-p"], capture_output=True, text=True).stdout
    found = {}
    for n in names:
        if m := re.search(rf"^\s*{re.escape(n)} \((?:[^)]*x86-64[^)]*)\) => (\S+)$", cache, re.M):
            found[n] = m[1]
    return [(p, ".") for p in found.values()]


data = [(f, ".") for f in ("ionimplantview.ico", "GUIDE.md", "IonImplantView_Manual.pdf", "LICENSE", "THIRD_PARTY_NOTICES.txt")] + [("assets/start.png", "assets"), ("assets/ionimplantview_logo.png", "assets")]
a = Analysis(["app.py"], datas=data + collect_data_files("pptx"), binaries=x11_libraries() if sys.platform.startswith("linux") else [],
             hiddenimports=["matplotlib.backends.backend_pdf", "matplotlib.backends.backend_svg", *(["originpro", "OriginExt"] if sys.platform == "win32" else [])],   # loaded by name
             excludes=["tkinter", "PySide6.QtQml", "PySide6.QtQuick"])
if sys.platform.startswith("linux"):
    # Qt parts that a desktop program does not use. The GTK theme would also bring a copy of GTK that can clash with the system's.
    unused = ("platforms/libqeglfs", "platforms/libqlinuxfb", "platforms/libqminimal", "platforms/libqvnc", "platforms/libqvkkhrdisplay",
              "egldeviceintegrations/", "generic/", "platformthemes/libqgtk3", "imageformats/libqicns", "imageformats/libqtga",
              "imageformats/libqwbmp", "imageformats/libqwebp")
    only_for_those = ("libgtk-3.", "libgdk-3.", "libatk-", "libcairo", "libpango", "libgdk_pixbuf", "libepoxy.", "libqt6eglfs")
    a.binaries = [b for b in a.binaries if not any(u in b[0].replace("\\", "/") for u in unused)
                  and not b[0].replace("\\", "/").split("/")[-1].lower().startswith(only_for_those)]
pyz = PYZ(a.pure)
look = dict(name="IonImplantView", icon="ionimplantview.ico" if sys.platform == "win32" else None, console=False, upx=False)
if sys.platform == "win32":                  # on Linux the AppImage is the single file (tools/build_linux.sh)
    portable = EXE(pyz, a.scripts, a.binaries, a.datas, **look)
app = EXE(pyz, a.scripts, exclude_binaries=True, **look)
folder = COLLECT(app, a.binaries, a.datas, name="IonImplantView_app", upx=False)
