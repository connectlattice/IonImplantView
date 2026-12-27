#!/bin/sh
# Puts IonImplantView in the applications menu of this user. Run it again after moving this folder.
# To take it out again: rm ~/.local/share/applications/ionimplantview.desktop ~/.local/share/icons/hicolor/512x512/apps/ionimplantview.png
set -e
here="$(dirname "$(readlink -f "$0")")"
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
icons="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/512x512/apps"
mkdir -p "$apps" "$icons"
cp "$here/ionimplantview.png" "$icons/ionimplantview.png"
cat > "$apps/ionimplantview.desktop" <<END
[Desktop Entry]
Type=Application
Name=IonImplantView
GenericName=Ion implantation analysis
Comment=Ion distribution, vacancies and NRT-dpa from SRIM calculations
Exec="$here/IonImplantView" %F
Icon=ionimplantview
Terminal=false
Categories=Science;Physics;Education;
StartupWMClass=IonImplantView
END
command -v update-desktop-database >/dev/null && update-desktop-database "$apps" 2>/dev/null || true
echo "IonImplantView is now in the applications menu."
