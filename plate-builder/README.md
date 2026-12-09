# Plate builder

A small local web page: pick a version of the board, the parts and how many of each, and get print-ready Bambu Studio files, sliced and checked.

## What you need

- Windows, with Python 3 (the `py` launcher) and these packages: `py -3 -m pip install numpy trimesh shapely`
- Bambu Studio installed in its default folder (`C:\Program Files\Bambu Studio`). Its system profiles are used for slicing: Bambu Lab H2C, 0.4 nozzle, Generic PETG, Generic PLA, Textured PEI plate.
- This repository on your computer (on GitHub: **Code**, then **Download ZIP**, then unzip it).

## Start

Double-click `Plate Builder.bat`. It opens http://localhost:8790 in the browser; close the black window to stop it. To use another port, set `PB_PORT` first.

1. Pick the **version of the board** at the top: the one your board was printed from (the newest is picked by default).
2. Pick the parts, or a preset (whole board, tiles only, rail only).
3. **Make the plates.** The files land in `output/<version>-version_made-<date>/`, each with an image of the plate.

Open a file in Bambu Studio and print it as it is: it is already sliced.

Command line, same result: `py -3 builder.py --version 2026-12-07 tile1=1 plug=2`

## What it does

1. Each version's parts are in `../versions/<version>/catalog/`: every part in print orientation (STL), its own slicer settings and a thumbnail, frozen as that version was released.
2. `builder.py` lays the parts out on as few plates as it can. Each part is its own object, so any part can be skipped on the printer.
3. It slices each plate with `bambu-slice/` (Bambu Studio's command line).
4. It checks every plate: it sliced, one object per part, everything inside the area both nozzles reach, support only where a part needs it and up to its roof, all support in PLA, every roof that faces the bed supported, each part with its own infill, room between parts, the white numbers printed last. A failed check shows in red: don't print that plate.

## Filaments

1. PETG for the parts
2. White PETG for the tile numbers
3. PLA in any colour, for the support only: PETG does not stick to it, so the support touches the part and comes off cleanly
