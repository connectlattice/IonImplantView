<p align="center"><img src="assets/ionimplantview_logo.png" width="112" alt="IonImplantView logo"></p>
<h1 align="center">IonImplantView</h1>
<p align="center"><b>From TRIM output to finished figure.</b><br>
Analyze and plot ion implantation simulated with SRIM/TRIM: ion distribution, vacancies, NRT-dpa, energy loss and 3D plots.</p>
<p align="center"><a href="https://github.com/connectlattice/IonImplantView/releases">Download</a> · <a href="IonImplantView_Manual.pdf">User manual (PDF)</a> · <a href="GUIDE.md">User guide</a> · <a href="https://connectlattice.net/">Website</a> · <a href="https://github.com/connectlattice/IonImplantView/issues">Report a problem</a></p>
<p align="center"><a href="https://github.com/connectlattice/IonImplantView/actions/workflows/windows.yml"><img src="https://github.com/connectlattice/IonImplantView/actions/workflows/windows.yml/badge.svg?branch=main" alt="Windows build status"></a> <a href="https://github.com/connectlattice/IonImplantView/actions/workflows/linux.yml"><img src="https://github.com/connectlattice/IonImplantView/actions/workflows/linux.yml/badge.svg?branch=main" alt="Linux build status"></a></p>

![Ion distribution at three fluences in IonImplantView (made-up data)](assets/ions.png)

> **Early version.** Check important results independently before you publish them.

## What you can do

- **Open** the output files of TRIM (SRIM-2013) that you need. Only the files you pick are read. TDATA.txt gives ion, energy, layers and displacement energies
- **Quick and full** damage calculations, targets with several layers
- **Enter the fluence**, or several, and get ions/cm³, vacancies/cm³, atomic percent and NRT-dpa against depth
- **NRT-dpa** from the damage energy (Lin et al. 2023)
- **Electronic and nuclear energy loss** on two Y axes
- **Layer by layer:** ions stopped, average dpa and more in a table
- **3D plots:** ions, vacancies, dpa, displacements, replacements, recoils, ionization and phonons over depth and position across the beam, from the 3D files of TRIM (Range-3D.txt and the others) or RANGE_3D.txt; turn them with the mouse
- **Join** a fine and a coarse calculation, **add up** several energies
- **Graph properties** (Ctrl+G): line, scatter or line + symbol with the symbols of Origin, color palettes as in XView and FerroView, and axes, in one window
- **Export** figures as TIFF, JPG, PNG, PDF, SVG or PowerPoint, and data for Origin
- **Open in Origin:** the visible plot as an editable graph in Origin 2021 or later (Windows), always 80 × 60 mm with Arial 18 pt and 12 pt

The program contains no calculated or measured data, and the plots in the manual show made-up data.

## Install

Everything is on the [releases page](https://github.com/connectlattice/IonImplantView/releases).

- **Windows:** the file ending in `_Setup.exe`, or `_Portable.exe` if you cannot install software. You need 64-bit Windows 10 or 11. The program is not signed, so Windows may show a warning: choose **More info**, then **Run anyway**.
- **Linux:** the `.AppImage` (one file: make it executable with `chmod +x` and start it), or the `.tar.gz` (unpack it and start `IonImplantView/IonImplantView`; `install_menu_entry.sh` adds it to the applications menu). You need 64-bit Linux with glibc 2.35 or newer, for example Ubuntu 22.04, Debian 12 or Fedora 36.

## Run from source

You need Python 3.10 or newer. On Windows, double-click `run_windows.bat`; on Linux, run `bash run_linux.sh`. Or:

```
python -m pip install -r requirements.txt
python app.py
```

Run the tests with `python -m unittest discover -s tests`. `ii_core.py` holds all calculations without interface code:

```python
from ii_core import load, process

runs, _, _ = load(["VACANCY.txt", "TDATA.txt", "E2RECOIL.txt", "IONIZ.txt", "PHONON.txt"])     # only these files are read
result = process(runs[0])
print(result.dpa1 * 5e15)      # NRT-dpa in every depth bin at 5e15 ions/cm²
```

## License

Free software under the [GNU General Public License, version 3](LICENSE). Copyright (C) 2026 Shahbaz Afzal and the IonImplantView contributors. Other open source parts are listed in [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt). Independent software: it reads the files of SRIM, but is not a product of SRIM.com.

Developed by Shahbaz Afzal, [connectlattice.net](https://connectlattice.net/)
