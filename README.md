# IonImplantView

Analysis and plotting of ion implantation simulated with SRIM/TRIM: ion distribution, vacancies, NRT-dpa, and electronic and nuclear energy loss.

> **Early version.** Check important results independently before you publish them.

## What you can do

- **Open** any output file of TRIM (SRIM-2013). The other files of the same calculation are read with it, and TDATA.txt gives ion, energy, layers and displacement energies
- **Quick and full** damage calculations, targets with several layers
- **Enter the fluence**, or several, and get ions/cm³, vacancies/cm³, atomic percent and NRT-dpa against depth
- **NRT-dpa** from the damage energy (Lin et al. 2023)
- **Electronic and nuclear energy loss** on two Y axes
- **Layer by layer:** ions stopped, average dpa and more in a table
- **Join** a fine and a coarse calculation, **add up** several energies
- **Export** figures as TIFF, JPG, PNG, PDF, SVG or PowerPoint, and data for Origin
- **Open in Origin:** the visible plot as an editable graph in Origin 2021 or later

The program contains no calculated or measured data, and the plots in the manual show made-up data.

## Install

Download the file ending in `_Setup.exe` from the [releases page](https://github.com/connectlattice/IonImplantView/releases), or `_Portable.exe` if you cannot install software. You need 64-bit Windows 10 or 11. The program is not signed, so Windows may show a warning: choose **More info**, then **Run anyway**.

## Run from source

You need Python 3.10 or newer. On Windows, double-click `run_windows.bat`. Or:

```
python -m pip install -r requirements.txt
python app.py
```

Run the tests with `python -m unittest discover -s tests`. `ii_core.py` holds all calculations without interface code:

```python
from ii_core import load, process

runs, _, _ = load(["VACANCY.txt"])
result = process(runs[0])
print(result.dpa1 * 5e15)      # NRT-dpa in every depth bin at 5e15 ions/cm²
```

## License

Free software under the [GNU General Public License, version 3](LICENSE). Copyright (C) 2026 Shahbaz Afzal and the IonImplantView contributors. Other open source parts are listed in [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt). Independent software: it reads the files of SRIM, but is not a product of SRIM.com.

Developed by Shahbaz Afzal, [connectlattice.net](https://connectlattice.net/)
