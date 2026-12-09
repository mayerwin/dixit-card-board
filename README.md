# 🃏 Turntable card board for Dixit

A 3D-printed board for playing Dixit: the cards sit in numbered tiles on a row that turns, so each player can turn it towards themselves and see every card from their seat. No screws or glue: everything is printed and clicks together.

**User guides (French and English), 3D views and downloads:** https://mayerwin.github.io/dixit-card-board/

![The board with six cards](versions/2026-12-07/img/board.jpg)

## Versions

Each version has its own user guide, 3D views and files. Parts from different versions don't always fit together, so reprint a part from your board's version.

| Version | Status | User guide | Files |
|---|---|---|---|
| Dec 7th, 2026 version | Current | [Guide](https://mayerwin.github.io/dixit-card-board/versions/2026-12-07/) | [versions/2026-12-07](versions/2026-12-07) |

Changes between versions: [CHANGELOG.md](CHANGELOG.md).

## How it works

- 🔄 An X-shaped base sits on the table; a disc turns on it, held by an axle that locks with a quarter turn.
- 🛤️ A rail clicks onto the disc. It carries 4 cards; an extension at each end adds one more, up to 6.
- 🔢 Numbered tiles, 1 to 6, slide onto the rail, one per card.
- 📐 Optionally, a wedge tilts the row by 10°.

## Printing it

| What | Where |
|---|---|
| STL of every part, in print orientation, for any printer (the tiles' white numbers are separate files) | `versions/<version>/stl/` |
| Ready-to-print Bambu Studio files, sliced and checked: one part per file | `versions/<version>/print/spare-parts/` |
| The whole board as ready-to-print plates | `versions/<version>/print/full-set/` |

The ready-to-print files are for a **Bambu Lab H2C**, 0.4 nozzle, textured PEI plate. Filaments:

1. PETG for the parts
2. White PETG for the tile numbers
3. PLA in any colour, for the support only: PETG doesn't stick to it, so it touches the part and comes off cleanly

A whole 6-card board (Dec 7th, 2026 version) prints in about 9 hours, on 4 plates: about 230 g of PETG, and 11 g of PLA for the support.

### Plate builder

[`plate-builder/`](plate-builder) is a small local app (Windows, Python 3, Bambu Studio): pick the version, the parts and how many of each, and it lays them out, slices them and checks every plate. See its [README](plate-builder/README.md).

## Repository layout

```
index.html                 home page (GitHub Pages)
versions/versions.json     the versions, newest first
versions/<version>/
  index.html               that version's user guide
  board.html               the whole board in 3D, with assembly animations
  hub-assembly.html        the centre (base, disc, axle), step by step
  stl/  print/  img/       files and pictures
  catalog/                 the parts as the plate builder uses them
  version.json             parts, files, print times and weights
plate-builder/             the plate builder app
```

## Also for Dixit

<table>
<tr>
<td align="center" width="33%" valign="top"><a href="https://github.com/mayerwin/dixit-voting-dial"><img src="https://raw.githubusercontent.com/mayerwin/dixit-voting-dial/main/img/dial-card.png" alt="Voting dial" height="140"></a><br><b><a href="https://github.com/mayerwin/dixit-voting-dial">Voting dial, 1 to 10</a></b><br>Each player turns their dial to the number of the card they vote for. A remix of MartijnR's dial, in three sizes.</td>
<td align="center" width="33%" valign="top"><a href="https://makerworld.com/en/models/937008-dixit-rabbit"><img src="https://makerworld.bblmw.com/makerworld/model/US1bca199c55f860/design/2025-01-01_c817a4bbb38248.jpg?x-oss-process=image/resize,w_400" alt="Dixit Rabbit" height="140"></a><br><b><a href="https://makerworld.com/en/models/937008-dixit-rabbit">Dixit Rabbit</a></b> by Myxtero<br>A scoring rabbit like the game's, to replace a lost one.</td>
<td align="center" width="33%" valign="top"><a href="https://makerworld.com/en/models/2205983-mini-rabbit"><img src="https://makerworld.bblmw.com/makerworld/model/USbf9a18c6af75f5/design/2026-01-06_6ae97e40d553f8.png?x-oss-process=image/resize,w_400" alt="Mini Rabbit" height="140"></a><br><b><a href="https://makerworld.com/en/models/2205983-mini-rabbit">Mini Rabbit</a></b> by DearRazor<br>A tiny rabbit, 19 mm long.</td>
</tr>
</table>

## Feedback

Ideas, problems, photos of your print: [GitHub Issues](https://github.com/mayerwin/dixit-card-board/issues).

## Licence

MIT, see [LICENSE](LICENSE). A fan-made accessory for the Dixit game, not affiliated with Libellud, the game's publisher. Dixit is a trademark of Libellud.
