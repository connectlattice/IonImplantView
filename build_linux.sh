#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Builds and tests the Linux downloads: an AppImage (one file) and a .tar.gz (a folder). Everything to publish ends up in dist/release.
# Needs Python with requirements.txt and pyinstaller, and appimagetool (https://github.com/AppImage/appimagetool).
#   PYTHON=python3.12 APPIMAGETOOL=~/appimagetool-x86_64.AppImage bash tools/build_linux.sh
set -euo pipefail
cd "$(dirname "$0")/.."
python=${PYTHON:-python3}
appimagetool=${APPIMAGETOOL:-appimagetool}
version=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' ii_about.py)
arch=$(uname -m)
[ -n "$version" ] || { echo "No version in ii_about.py"; exit 1; }
echo "IonImplantView $version for Linux $arch"

trywindow() {         # what, program: start it on a real (virtual) X display and see the window
    echo "== $1"
    if ! command -v xvfb-run >/dev/null; then echo "xvfb-run is not installed (apt install xvfb), so this is skipped"; return; fi
    if ! env -u QT_QPA_PLATFORM -u WAYLAND_DISPLAY QT_QPA_PLATFORM=xcb timeout 120 xvfb-run -a -s "-screen 0 1600x1000x24" "$2" --try-window; then
        echo "---- why: Qt's report on loading its plugins"
        env -u QT_QPA_PLATFORM -u WAYLAND_DISPLAY QT_QPA_PLATFORM=xcb QT_DEBUG_PLUGINS=1 timeout 120 xvfb-run -a "$2" --try-window 2>&1 | grep -iv "propagateSizeHints" | tail -60 || true
        echo "---- libxcb-cursor on this computer: $(/sbin/ldconfig -p | grep -c 'libxcb-cursor.so.0') in the system, $(ls dist/IonImplantView*/_internal/libxcb-cursor.so.0 2>/dev/null | wc -l) in the program"
        echo "---- libraries the X11 plugin cannot find"
        inside=dist/IonImplantView_app/_internal
        [ -d "$inside" ] || inside=dist/IonImplantView/_internal
        for f in "$inside"/PySide6/Qt/plugins/platforms/libqxcb.so "$inside"/PySide6/Qt/lib/libQt6XcbQpa.so.6; do
            echo "$f:"; LD_LIBRARY_PATH="$inside:$inside/PySide6/Qt/lib" ldd "$f" | grep -i "not found" || echo "   (none missing)"
        done
        echo "$1 failed"; exit 1
    fi
}

selftest() {          # what, program
    echo "== $1"
    rm -f ionimplantview_selftest.log
    if ! QT_QPA_PLATFORM=offscreen "$2" --selftest "$files"; then
        [ -f ionimplantview_selftest.log ] && cat ionimplantview_selftest.log
        echo "$1 failed"; exit 1
    fi
}

rm -rf dist build
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
files="$work/IonImplantView test files"
echo "== Make test files";  "$python" tests/made_up.py "$files"
echo "== Collect licenses"; "$python" tools/third_party_notices.py
echo "== Build the program"; "$python" -m PyInstaller --noconfirm --clean IonImplantView.spec
find dist/IonImplantView_app -xtype l -delete          # links PyInstaller left to the Qt parts taken out in the .spec
if [ ! -e dist/IonImplantView_app/_internal/libxcb-cursor.so.0 ]; then
    echo "libxcb-cursor.so.0 is not in the program, so it would not open a window on many systems."
    echo "Install it on this build computer first (Ubuntu/Debian: sudo apt install libxcb-cursor0) and build again."
    exit 1
fi
selftest "Test the program folder" dist/IonImplantView_app/IonImplantView
trywindow "Open the window" dist/IonImplantView_app/IonImplantView

mkdir -p dist/release
echo "== Make the .tar.gz"
mv dist/IonImplantView_app dist/IonImplantView
cp tools/linux/install_menu_entry.sh dist/IonImplantView/
chmod +x dist/IonImplantView/install_menu_entry.sh dist/IonImplantView/IonImplantView     # an upload through a web page can lose this
cp assets/ionimplantview_logo.png dist/IonImplantView/ionimplantview.png
tarball="dist/release/IonImplantView_${version}_Linux_${arch}.tar.gz"
tar -C dist --owner=0 --group=0 -czf "$tarball" IonImplantView
mkdir "$work/unpacked"
tar -C "$work/unpacked" -xzf "$tarball"
selftest "Test the unpacked .tar.gz" "$work/unpacked/IonImplantView/IonImplantView"

echo "== Make the AppImage"
appdir=dist/IonImplantView.AppDir
mkdir -p "$appdir/usr/lib" "$appdir/usr/share/applications" "$appdir/usr/share/icons/hicolor/512x512/apps"
cp -a dist/IonImplantView "$appdir/usr/lib/IonImplantView"
rm "$appdir/usr/lib/IonImplantView/install_menu_entry.sh" "$appdir/usr/lib/IonImplantView/ionimplantview.png"
cp tools/linux/AppRun "$appdir/AppRun"
chmod +x "$appdir/AppRun"
cp tools/linux/ionimplantview.desktop "$appdir/"
cp tools/linux/ionimplantview.desktop "$appdir/usr/share/applications/"
cp assets/ionimplantview_logo.png "$appdir/ionimplantview.png"
cp assets/ionimplantview_logo.png "$appdir/usr/share/icons/hicolor/512x512/apps/ionimplantview.png"
ln -s ionimplantview.png "$appdir/.DirIcon"
image="dist/release/IonImplantView_${version}_${arch}.AppImage"
ARCH="$arch" APPIMAGE_EXTRACT_AND_RUN=1 "$appimagetool" --no-appstream "$appdir" "$image"
chmod +x "$image"
echo "== Test the AppImage"
rm -f ionimplantview_selftest.log
if ! QT_QPA_PLATFORM=offscreen "$image" --selftest "$files"; then
    # a desktop runs it directly; build servers often have no FUSE, and then it can run unpacked
    echo "It did not start directly (no FUSE on this machine?), so it is tried unpacked."
    export APPIMAGE_EXTRACT_AND_RUN=1
    selftest "Test the AppImage, unpacked" "$image"
fi
trywindow "Open the window of the AppImage" "$image"

echo "== Checksums"
(cd dist/release && sha256sum -- *.AppImage *.tar.gz > SHA256SUMS_Linux.txt && cat SHA256SUMS_Linux.txt)
