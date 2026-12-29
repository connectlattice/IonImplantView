# IonImplantView user guide

IonImplantView reads the output files of TRIM, the ion implantation part of SRIM, and plots ion distribution, vacancies, NRT-dpa and energy loss against depth. The PDF manual (Help → User manual) has the same content with pictures and references.

## Quick start

1. In the TRIM window of SRIM, save the files when the calculation is finished. SRIM puts them in its folder `SRIM Outputs`. Copy them to a folder of their own, because the next calculation overwrites them.
2. Choose **Open files…** and pick the files you need, for example `RANGE.txt`, `VACANCY.txt` and `TDATA.txt`. Only the files you pick are read. Files of the same calculation that you open later join it. **Import folder…** reads every file of a folder you choose.
3. Type the **fluence** in ions/cm² on the left and choose **Apply to all**. Write it in E units, such as `1e16` or `1.78e16`. Several values are possible: `1e12; 1e16; 1e18`.
4. Look at the tabs **Ions**, **Vacancies** and **NRT-dpa**. **Overview** shows ions and damage in one plot.
5. **Export…** saves figures and data. **Open in Origin** draws the visible plot in Origin (Windows only).

The list **Imported files** under the calculations shows every file that was read, what it holds and to which calculation it belongs. Right-click a file to take it out again. IonImplantView keeps no data: it only remembers the names of the last files you opened (File → Recent files).

## Files

| File | Used for |
|---|---|
| TDATA.txt | Ion, energy, angle, layers, density, composition, displacement energies, backscattered and transmitted ions |
| RANGE.txt | Ion distribution, projected range, straggling |
| VACANCY.txt | Vacancies |
| E2RECOIL.txt, IONIZ.txt, PHONON.txt | Energy loss, damage energy for the NRT-dpa |
| NOVAC.txt, LATERAL.txt | Replacements, lateral spread |
| RANGE_3D.txt | Final positions of the ions (tick “Ion Ranges” in the TRIM setup), tab 3D |
| Range-3D.txt, Vacancy-3D.txt, Displace-3D.txt, Replace-3D.txt, Recoil-3D.txt, Ioniz-3D.txt, Phonon-3D.txt | The files TRIM saves from its 3D plots, tab 3D |
| COLLISON.txt | Recoil spectra (tick “Collision Details”) |
| TRIM.IN | Exact thickness of the layers, if it is there |
| Stopping / Range Tables | Tab Stopping |

The files are recognized by their content, so their names do not matter. **Import → Folder…** also reads the subfolders. Only the fluence is not in the files.

SRIM rounds the thickness in TDATA.txt to one digit. The program takes it from the file that gives the most digits, usually IONIZ.txt or E2RECOIL.txt. Check the thickness in the table of layers.

TRANSMIT.txt, BACKSCAT.txt and SPUTTER.txt are not used in this version.

## Quick and full calculation

The column **Mode** shows what was chosen as “Type of TRIM calculation”:

- **Quick**: “Ion Distribution and Quick Calculation of Damage” (Kinchin-Pease). VACANCY.txt separates vacancies made by ions and by recoils.
- **Full**: “Detailed Calculation with full Damage Cascades”. VACANCY.txt separates the elements.

Both are read in the same way and give the same plots. Compare the damage of quick and full calculations with NRT-dpa, not with the vacancies: full cascades count more vacancies in VACANCY.txt.

## Input of a calculation

The box on the left shows what was read from TDATA.txt. You can change the name, thickness, atomic density and displacement energy Ed of every layer. This changes the conversion to dpa and atomic percent; it does not repeat the SRIM calculation. **Use file values** goes back.

## Plots

- **Overview**: ions on the left axis, NRT-dpa or vacancies on the right axis, for the selected calculation.
- **Ions**: ions/cm³, atomic percent, ppm, or % per nm for one ion. For full cascades, boxes add the displaced atoms of every element, from RANGE.txt.
- **Vacancies**: number/cm³, or per ion and nm. The boxes above the plot choose what is drawn: every element of the target for full cascades, by ions and by recoils for quick calculations. With one box ticked there is a curve for every calculation and fluence; with several boxes, the plot shows the selected calculation at the fluence chosen above it.
- **NRT-dpa**: one curve per calculation and fluence.
- **Energy loss**: electronic and nuclear energy loss on two Y axes or on one, also ionization by recoils, phonons and damage energy.
- **Legend**: it looks for an empty place by itself. When there is none, the y axis gets longer, so that the legend covers neither a curve nor the frame.
- **Lateral**, **Recoils**, **Stopping**.
- **3D**: a quantity over depth and position across the beam, as in the 3D plots of TRIM. **Show** chooses what: ions, vacancies, dpa from vacancies or displacements, displacements, replacements, recoils, ionization or phonons from the 3D files of TRIM, or the ions counted from RANGE_3D.txt. Drag the plot with the mouse to turn it; the export keeps the angle. The red line is the depth profile (the sum across the beam), drawn along the beam and scaled to the highest cell. For ions, the box gives range, straggle, skewness and kurtosis; for the others, the number (or energy) per ion. Without a fluence the values are per ion, as in the files; with a fluence they become concentrations: ions × Φ, the others × 10⁸ · Φ. dpa = vacancies (or displacements) × 10⁸ · Φ / n. For full cascades this is about 1.5 to 3 times too high, as for VACANCY.txt.

**Smooth** averages neighboring bins in the plots only; tables and exported data stay as calculated.

## Graph properties

The icon behind the magnifier opens this window, in every tab (also Ctrl+G). It has three tabs; in the 3D tab only the colors can be changed. Changes show at once. They also apply to exported figures and to Origin.

**Lines and symbols**

- **Type:** *Line*, *Scatter* or *Line + Symbol*.
- **Symbol:** the table is the one of Origin, with a row for every shape and a column for what is inside. *Another symbol for every curve* gives the next curves the next symbols of the table; this helps in black-and-white prints.
- **Size** and **Edge thickness** are in points. **Line width** *Automatic* is the width set in the Export window.
- **Symbols at:** *Automatic* shows all points in a scatter plot. On a line it draws only so many symbols that they do not touch. *1 of 5 points* draws a symbol at every fifth point.
- **Curve:** *All curves*, or the curves of one calculation alone.
- Every kind of plot keeps its own settings, also for the next start. *Reset* brings the usual look back.

**Colors**

- **Palette:** for all curves, for example *Nature (NPG)* or the lists of Origin, the same as in XView and FerroView. **Spread** uses the whole palette, good for a series of fluences. *My palettes…* at the end of the list makes your own.
- Plots of two quantities, such as **Overview** (ions and damage) or energy loss on two axes, have one color for each instead of a palette.
- **One curve:** click its color in the file list. *All colors from palette* undoes it.

**Axes**

*From*, *To*, *Increment* and *Minor ticks* for every axis, and log scales. Empty fields are automatic. *Use zoomed view* takes the ranges from the plot after zooming. An orange dot on the icon means that an axis of this plot has a fixed range. On a log axis there is a tick at every decade, also where the number is left out.

## Export and Origin

**Export…** saves figures (TIFF, JPG, PNG, PDF, SVG, PowerPoint) and data. *Size of the symbols* makes all symbols smaller or larger than on the screen.

**Open in Origin** draws the visible plot in Origin 2021 or later on the same computer, with its numbers in a workbook. Origin starts by itself if it is closed; that can take half a minute. Every graph has the same format, whatever the Export window says: frame of the axes 80 × 60 mm, Fixed Factor 1, axis names Arial 18 pt, numbers 12 pt. Origin 2024 (10.1.0) draws a line over every text when another program starts it; IonImplantView therefore starts Origin as a double-click does. If something looks wrong, Help → Details of the last plot in Origin shows what IonImplantView asked for.

## Several calculations

Ticked calculations are plotted together. The menu **Calculations** has two more functions:

- **Join a fine and a coarse calculation**: SRIM always divides the depth into 100 bins. For a thin film on a thick substrate, run it twice: once with a small plotting window for the film, once for the whole depth. Both become one profile.
- **Add up several energies**: the sum of implantations with different energies, each with its own fluence, for example for a flat profile.

## Calculations

All tables of SRIM are for one ion. The depth in a table is the lower border of a bin; the plots use the middle. Φ is the fluence and n the atomic density of the layer.

- **Ions**: C = R · Φ, with R from RANGE.txt. Atomic percent = 100 · C / (C + n).
- **Vacancies**: Nv = V · 10⁸ · Φ, with V in vacancies/(Å ion) from VACANCY.txt. Quick: V = by ions + by recoils. Full: the sum over all elements, without the first column, which counts knock-ons.
- **Damage energy**: Tdam = energy absorbed by the target (E2RECOIL.txt, all elements) − ionization by recoils (IONIZ.txt) + phonons by ion (PHONON.txt). This is the form recommended by Lin et al. (2023). It is used for quick and full calculations.
- **NRT-dpa** = 0.8 · Tdam / (2 · Ed) · 10⁸ · Φ / n.
- **Ed of a compound** = 1 / Σ(fraction / Ed of the element), after Ghoniem and Chou.
- **Check**: “Damage energy, from phonons” uses Tdam = phonons by recoils + vacancies · lattice binding energy.
- **Vacancies of VACANCY.txt** as dpa: V · 10⁸ · Φ / n. For full cascades this is about 1.5 to 3 times too high.
- **Energy loss**: Se = ionization by ions, Sn = energy transferred to recoils.
- **Layer by layer**: a bin that lies in two layers is divided between them.

**Limits.** SRIM treats the target as amorphous, at 0 K and unchanged by the ions. It ignores recombination, sputtering and diffusion. At high fluence the number of vacancies per cm³ can be larger than the number of atoms. Report it as produced vacancies or as dpa.

## Problems

- **Needs fluence**: type it on the left.
- **Curves are noisy**: calculate more ions in SRIM. Also join two calculations instead of using one with very thin bins.
- **The NRT-dpa comes from VACANCY.txt**: E2RECOIL.txt, IONIZ.txt, PHONON.txt or TDATA.txt was not opened. Open it too.
- **Vacancies or NRT-dpa are missing**: they need VACANCY.txt. Only the files you open are read.
- **Origin does not open**: Origin 2021 or later is needed. See Help → Details of the last plot in Origin.
- **The 3D tab is empty**: open the 3D files of TRIM (save them from the 3D plot window of TRIM) or RANGE_3D.txt.

## Linux

Download the `.AppImage`, make it executable (`chmod +x IonImplantView_*.AppImage`, or Properties → Permissions) and start it. Or unpack the `.tar.gz` and start `IonImplantView/IonImplantView`; `install_menu_entry.sh` in that folder puts it in the applications menu. It needs 64-bit Linux with glibc 2.35 or newer, for example Ubuntu 22.04, Debian 12 or Fedora 36. Open in Origin is not there, because Origin runs only on Windows.
