"""Plate builder, step 2: lay the chosen parts out on as few plates as possible, slice each plate exactly as the hand-made
plates are sliced (each part with its own checked settings), and check every sliced plate.
The parts come from a version of the board: versions/<id>/catalog/ in this repository (the newest one unless you pick one).
  - parts with white (tiles, core) go first, on plates that keep a corner for the prime tower; plain parts then fill the
    space left on those plates (no extra tower), and only then get plates of their own (no tower at all);
  - the core lies diagonally and gets its own plate;
  - every part is its own object, placed where both nozzles reach (x 25-325), so any one can be skipped on the printer;
  - checks: sliced without error, one skip label per part, everything inside x 25-325, support only under the parts that
    take it and no higher than their channel, and the white printed last over the digits (the brown never crosses them
    afterwards).
build(counts, out_dir, log) -> list of plate reports.
Command line: py -3 builder.py [--version 2026-12-07] tile1=2 axle=1   (output in output/)"""
import glob, json, os, re, subprocess, sys, time, zipfile
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
VERSIONS_DIR = os.path.join(ROOT, "versions")
TOOLS = os.path.join(HERE, "bambu-slice")               # bundled copy of the slicing scripts
X0, X1, Y0, Y1 = 31.0, 319.0, 4.0, 314.0          # where both H2C nozzles reach (x 25-325) less 3 mm for walls and support edges; the bed (y)
GAP = 6.0                                          # between parts (the tiles' poking support has its own room: padr)
TOWER_XY = (30.0, 8.0)
SETS = ["layer_height=0.1", "initial_layer_print_height=0.25", "wall_generator=arachne", "wall_loops=3",
        "sparse_infill_pattern=gyroid", "sparse_infill_density=15%", "thick_bridges=1",
        # the hidden infill in wider lines (fewer of them), faster and with faster speed-ups (a whole board in about 9 h
        # instead of 14); the first layer, top surfaces, bridges and the support interface keep their own settings
        "sparse_infill_line_width=0.75", "internal_solid_infill_line_width=0.75", "sparse_infill_speed=250",
        "internal_solid_infill_speed=250", "inner_wall_speed=200", "outer_wall_speed=78", "default_acceleration=16000",
        "sparse_infill_acceleration=16000", "inner_wall_acceleration=10000", "travel_acceleration=16000",
        "outer_wall_acceleration=2000", "top_surface_acceleration=2000"]


def multi(p):
    """a part needs more than the brown filament (and so a prime tower): white digits, or support (in PLA)."""
    return p["colours"] == 2 or p["support_z"] > 0


PLA_SUPPORT = ["support_filament=3", "support_interface_filament=3"]   # filament 3 = PLA, support only


def versions():
    """The board's versions, newest first (versions/versions.json)."""
    return json.load(open(os.path.join(VERSIONS_DIR, "versions.json"), encoding="utf-8"))


VERSION = versions()[0]["id"]                      # the parts of this version (use_version() picks another)


def use_version(vid):
    global VERSION
    if vid not in [v["id"] for v in versions()]:
        raise ValueError(f"no version {vid}")
    VERSION = vid


def cat_dir():
    return os.path.join(VERSIONS_DIR, VERSION, "catalog")


def catalog():
    return {p["id"]: p for p in json.load(open(os.path.join(cat_dir(), "catalog.json")))["parts"]}


# ------------------------------------------------------------------ packing (MaxRects, best short side fit)
TOWERS = [((25.0, 5.0, 78.0, 58.0), (30.0, 8.0)), ((140.0, 2.0, 196.0, 44.0), (150.0, 5.0)), ((272.0, 5.0, 331.0, 58.0), (278.0, 8.0)),
          ((25.0, 262.0, 78.0, 321.0), (30.0, 268.0)), ((272.0, 262.0, 331.0, 321.0), (278.0, 268.0))]   # prime tower spots tried


SIX_AT = [(95.0, 83.0), (235.0, 83.0), (95.0, 176.0), (235.0, 176.0), (95.0, 269.0), (235.0, 269.0)]   # R3's six tiles
SIX_TOWER = (150.0, 5.0)
CORE_C, CORE_A = (175.0, 160.0), np.radians(-44.0)        # the core's plate: its centre and direction (as on R1)
CORE_TOWER = ((25.0, 0.0, 84.0, 60.0), (30.0, 8.0))     # in a free corner, away from the core's ends (a taller tower near them conflicts)


def core_corners(d=12.0 + GAP + 2.0):
    """Free rectangles beside the diagonal core: anchored in the bottom-left and top-right corners, each as large as the
    strip (the core +-d) allows (every one maximal, MaxRects keeps them overlapping)."""
    nx, ny = -np.sin(CORE_A), np.cos(CORE_A)            # normal to the core, pointing to the top-right corner
    cx, cy = CORE_C
    out = []
    for a in np.arange(20.0, X1 - X0 + GAP, 5.0):
        xf = X0 + a                                     # bottom left: the far corner (xf, yf) stays below the strip
        yf = cy + (-d - nx * (xf - cx)) / ny
        if yf - Y0 > 15:
            out.append((X0, Y0, xf, min(yf, Y1 + GAP)))
        xn = X1 + GAP - a                               # top right: the near corner (xn, yn) stays above it
        yn = cy + (d - nx * (xn - cx)) / ny
        if Y1 + GAP - yn > 15:
            out.append((xn, max(yn, Y0), X1 + GAP, Y1 + GAP))
    return out


class Bin:
    def __init__(self, tower=None, prefer=None, core=None):
        self.free = [(X0, Y0, X1 + GAP, Y1 + GAP)]          # every part takes its size + GAP: the last one may touch the edge
        self.items, self.tower, self.tower_xy, self.prefer, self.core = [], False, TOWER_XY, prefer, core
        if core:                                         # parts beside the core, on its plate
            self.free = core_corners()
            tower = CORE_TOWER
        if tower:
            self.tower, self.tower_xy = True, tower[1]
            self._cut(tower[0])

    def _cut(self, r):
        x0, y0, x1, y1 = r
        out = []
        for f in self.free:
            fx0, fy0, fx1, fy1 = f
            if x0 >= fx1 or x1 <= fx0 or y0 >= fy1 or y1 <= fy0:
                out.append(f); continue
            if x0 > fx0: out.append((fx0, fy0, x0, fy1))
            if x1 < fx1: out.append((x1, fy0, fx1, fy1))
            if y0 > fy0: out.append((fx0, fy0, fx1, y0))
            if y1 < fy1: out.append((fx0, y1, fx1, fy1))
        self.free = [f for f in out if not any(g != f and g[0] <= f[0] and g[1] <= f[1] and g[2] >= f[2] and g[3] >= f[3] for g in out)]

    def place(self, w, h, pr=0.0):
        """Best short-side fit; the part may turn 90 deg (or must keep one way: self.prefer). -> (x, y, rotated) of its corner."""
        best = None
        opts = ((False, (w, h + 2 * pr)), (True, (h + 2 * pr, w)))   # pr: room for support poking out along the channel (padr)
        if self.prefer is not None and w > 60:                            # big parts all one way (tiles side by side)
            opts = (opts[1],) if self.prefer else (opts[0],)
        for rot, (pw, ph) in opts:
            for fx0, fy0, fx1, fy1 in self.free:
                fw, fh = fx1 - fx0, fy1 - fy0
                if pw + GAP <= fw + 1e-6 and ph + GAP <= fh + 1e-6:
                    s = (fy0, fx0) if self.prefer is not None else (min(fw - pw, fh - ph), 0)
                    if best is None or s < best[0]:
                        best = (s, fx0, fy0, rot, pw, ph)
        if best is None:
            return None
        _, x, y, rot, pw, ph = best
        self._cut((x, y, x + pw + GAP, y + ph + GAP))
        return x, y, rot


def padr(p):
    """Extra room at each end of a part's channel (along its catalogue y, turned or not): the tiles' support pokes about
    3.3 mm out of both open ends (2026-12-07: neither blockers nor a negative support_expansion stop it without also
    lowering the support under the channel roof). 1.5 a side + GAP 6 leaves 9 mm between facing tile ends (the slicer
    refused 6, took 8) and about 2.4 mm between their supports."""
    return p.get("pad", [0, 0])[1]


def size(p, rot):
    """The room a part takes on the plate, its poking support included."""
    pr = padr(p)
    return (p["h"] + 2 * pr, p["w"]) if rot else (p["w"], p["h"] + 2 * pr)


def _pack(two, one, cat, tower, prefer, cores=(), core_white=True):
    bins = [Bin(prefer=prefer, core=c) for c in cores]
    for group, needs_tower in ((two, True), (one, False)):
        for pid in group:
            w, h = cat[pid]["w"], cat[pid]["h"]
            for b in bins:
                if needs_tower and not b.tower:                               # white parts only on plates with a tower
                    continue
                if needs_tower and b.core and not core_white:                  # (a layout that keeps them off the core's plate)
                    continue
                r = b.place(w, h, padr(cat[pid]))
                if r:
                    b.items.append((pid,) + r); break
            else:
                b = Bin(tower if needs_tower else None, prefer)
                r = b.place(w, h, padr(cat[pid]))
                if r is None:
                    raise ValueError(f"{pid} does not fit on a plate")
                b.items.append((pid,) + r)
                bins.append(b)
    return bins


def plan(counts, cat, six=True):
    """-> list of plates: {'tower': bool, 'tower_xy', 'items': [(part id, centre x, centre y, rotated)]}. Tries every
    prime tower spot and three ways of turning the big parts, keeps the layout with the fewest plates."""
    items = [pid for pid, n in counts.items() for _ in range(int(n)) if pid in cat and int(n) > 0]
    plates = []
    cores = [p for p in items if cat[p]["diagonal"]]                         # the core: diagonal, other parts in its corners
    rest = [p for p in items if not cat[p]["diagonal"]]
    two = sorted([p for p in rest if multi(cat[p])], key=lambda p: -cat[p]["w"] * cat[p]["h"])      # with a prime tower
    one = sorted([p for p in rest if not multi(cat[p])], key=lambda p: -cat[p]["w"] * cat[p]["h"])
    # 2026-12-07: six tiles fit one plate only in the hand-made R3 layout (2 x 3, rows 93 mm apart, the prime tower in
    # front, checked by check()); the packer's margins for the tiles' poking support leave room for five
    while six and sum(1 for p in two if p.startswith("tile")) >= 6:
        six = [p for p in two if p.startswith("tile")][:6]
        for p in six:
            two.remove(p)
        plates.append(dict(tower=True, tower_xy=SIX_TOWER, six=True, items=[(p, x, y, False) for p, (x, y) in zip(six, SIX_AT)]))
    best = None
    for tower in TOWERS:
        for prefer, cw in [(p_, c_) for p_ in (True, False, None) for c_ in (True, False)]:
            try:
                bins = _pack(two, one, cat, tower, prefer, cores, cw)
            except ValueError:
                continue
            score = (len(bins), sum(1 for b in bins if b.tower), -max(len(b.items) for b in bins) if bins else 0)
            if best is None or score < best[0]:
                best = (score, bins)
    if items and best is None:
        raise ValueError("a part does not fit on a plate")
    for b in (best[1] if best else []):
        its = []
        for pid, x, y, rot in b.items:
            w, h = size(cat[pid], rot)
            its.append((pid, x + w / 2, y + h / 2, rot))
        if b.core:
            its.insert(0, (b.core, CORE_C[0], CORE_C[1], False))
        else:
            its = centre(its, cat, b)
        plates.append(dict(tower=b.tower, tower_xy=b.tower_xy, items=its))
    return plates


def clear_of(r, plate, cat, m=GAP):
    """The rectangle r is clear of every part on the plate (the core by its diagonal strip)."""
    for pid, cx, cy, rot in plate["items"]:
        if cat[pid]["diagonal"]:
            nx, ny = -np.sin(CORE_A), np.cos(CORE_A)
            ds = [nx * (x - CORE_C[0]) + ny * (y - CORE_C[1]) for x in (r[0], r[2]) for y in (r[1], r[3])]
            if min(ds) < 12 + m and max(ds) > -12 - m:
                return False
            continue
        w, h = size(cat[pid], rot)
        if r[0] < cx + w / 2 + m and r[2] > cx - w / 2 - m and r[1] < cy + h / 2 + m and r[3] > cy - h / 2 - m:
            return False
    return True


def centre(its, cat, b):
    """Move the plate's parts together to the middle of the bed (the
    heated plate's centre), as far as the prime tower's corner allows."""
    rects = []
    for pid, cx, cy, rot in its:
        w, h = size(cat[pid], rot)
        rects.append((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
    x0, y0 = min(r[0] for r in rects), min(r[1] for r in rects)
    x1, y1 = max(r[2] for r in rects), max(r[3] for r in rects)
    dx, dy = (X0 + X1) / 2 - (x0 + x1) / 2, (Y0 + Y1) / 2 - (y0 + y1) / 2
    tw = next((t[0] for t in TOWERS + [CORE_TOWER] if t[1] == b.tower_xy), None) if b.tower else None
    for k in np.linspace(1.0, 0.0, 21):
        ok = all(X0 <= r[0] + k * dx and r[2] + k * dx <= X1 and Y0 <= r[1] + k * dy and r[3] + k * dy <= Y1 for r in rects)
        if ok and tw:
            ok = not any(r[0] + k * dx < tw[2] + GAP and r[2] + k * dx > tw[0] - GAP and r[1] + k * dy < tw[3] + GAP and r[3] + k * dy > tw[1] - GAP
                         for r in rects)
        if ok:
            return [(pid, cx + k * dx, cy + k * dy, rot) for pid, cx, cy, rot in its]
    return its


# ------------------------------------------------------------------ slicing
def rotated_stl(path, out):
    import trimesh
    m = trimesh.load(path, force="mesh")
    m.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, (0, 0, 1)))
    m.export(out)
    return out


import numpy as np


def slice_plate(k, plate, cat, out_dir, log):
    tmp = os.path.join(HERE, "_work", str(os.getpid())); os.makedirs(tmp, exist_ok=True)          # intermediate files, outside the print folder
    objs, names = [], {}
    for pid, cx, cy, rot in plate["items"]:
        names[pid] = names.get(pid, 0) + 1
        nm = f"{pid}-{names[pid]}"
        parts = []
        for path, fil, kind in cat[pid]["meshes"]:
            path = path if os.path.isabs(path) else os.path.join(cat_dir(), path)   # the catalogue stores file names
            p = rotated_stl(path, os.path.join(tmp, f"{nm}_{os.path.basename(path)}")) if rot else path
            parts.append(f"{p}:{fil}" + (f":{kind}" if kind != "part" else ""))
        opts = [o for o in cat[pid]["settings"].split(";") if o]
        if cat[pid].get("bridge"):                       # audit: strands across the channel, turned with the part
            a = (cat[pid]["bridge"] + (90.0 if rot else 0.0)) % 180.0
            opts.append(f"bridge_angle={a if a > 0 else 180.0:g}")   # Bambu: 0 = its own choice, 180 = 0 deg
        objs += ["--object", f"{nm}@{cx:.2f},{cy:.2f}" + ("|" + ";".join(opts) if opts else "")] + parts
    contents = ", ".join(f"{n} {p}" for p, n in names.items())
    tag = "-".join(f"{p}x{n}" if n > 1 else p for p, n in names.items())
    mp = os.path.join(tmp, f"plate{k}.3mf")
    subprocess.run(["py", "-3", os.path.join(TOOLS, "multipart_3mf.py"), "--out", mp] + objs, check=True, capture_output=True)
    two = any(multi(cat[p]) for p, *_ in plate["items"])
    sup = any(cat[p]["support_z"] > 0 for p, *_ in plate["items"])
    out = os.path.join(out_dir, f"dixit-board_plate{k}-{tag}_PETG_H2C-0.4_PEI.gcode.3mf")
    cmd = ["py", "-3", os.path.join(TOOLS, "slice.py"), "--machine", "Bambu Lab H2C 0.4 nozzle", "--process", "0.12mm High Quality @BBL H2C",
           "--filament", "Generic PETG @BBL H2C 0.4 nozzle", "--fset", "1:filament_colour=#8B4A22"]   # brown, as loaded
    if two:
        cmd += ["--filament", "Generic PETG @BBL H2C 0.4 nozzle", "--fset", "2:filament_colour=#F2F2F2"]
    if sup:                                               # the support in PLA (filament 3)
        cmd += ["--filament", "Generic PLA @BBL H2C 0.4 nozzle", "--fset", "3:filament_colour=#C9A227"]
    cmd += ["--plate", "Textured PEI Plate", "--min-save", "--no-arrange"]
    log(f"plate {k}: slicing {contents}")
    # the prime tower: the planned spot first, then every other spot clear of the parts (the slicer refuses a tower it
    # finds too close: "G-code conflicts", return code -101)
    spots = [plate["tower_xy"]] + [t[1] for t in TOWERS + [CORE_TOWER] if t[1] != plate["tower_xy"] and clear_of(t[0], plate, cat)] if two else [None]
    for xy in spots:
        sets = SETS + (["reduce_crossing_wall=1", f"wipe_tower_x={xy[0]}", f"wipe_tower_y={xy[1]}"] if two else ["enable_prime_tower=0"])
        sets += PLA_SUPPORT if sup else []
        c2 = list(cmd)
        for s in sets:
            c2 += ["--set", s]
        r = subprocess.run(c2 + ["--out", out, mp], capture_output=True, text=True)
        if r.returncode == 0 and os.path.exists(out):
            break
        if "-101" not in r.stdout + r.stderr:
            break
        log(f"plate {k}: the slicer wants the prime tower elsewhere, trying another spot")
    rep = dict(plate=k, contents=contents, file=os.path.basename(out), image=os.path.basename(out).replace(".gcode.3mf", "_plate.png"),
               two_colour=any(cat[p]["colours"] == 2 for p, *_ in plate["items"]), pla=sup, items=[list(i) for i in plate["items"]])
    if r.returncode or not os.path.exists(out):
        rep["checks"] = [["sliced", False, (r.stdout + r.stderr)[-400:]]]
        return rep
    rep.update(check(out, plate, cat))
    return rep


# ------------------------------------------------------------------ checks
FIL_AREA = np.pi * 0.875 ** 2                         # mm2 of 1.75 mm filament


def footprint(pid, cx, cy, rot, cat, grow=0.0):
    """The part's outline on the plate (the core as its turned rectangle)."""
    from shapely.geometry import box as sbox
    from shapely import affinity
    w, h = (cat[pid]["h"], cat[pid]["w"]) if rot else (cat[pid]["w"], cat[pid]["h"])
    if cat[pid]["diagonal"]:
        L, W = 337.4, 24.0                              # the core's length and width, turned -44 deg
        r = affinity.rotate(sbox(-L / 2, -W / 2, L / 2, W / 2), np.degrees(CORE_A), origin=(0, 0))
        return affinity.translate(r, cx, cy).buffer(grow, join_style=2)
    return sbox(cx - w / 2 - grow, cy - h / 2 - grow, cx + w / 2 + grow, cy + h / 2 + grow)


def check(path, plate, cat):
    """Read the sliced G-code back. Per part (its skip label): where it printed, how much plastic it got (solid parts must
    get about their full volume, 15 % parts clearly less), whether it got support where it needs it and nowhere else; then
    the gaps between parts, the area both nozzles reach and the white digits printed last."""
    from shapely.geometry import LineString, MultiPoint, Point
    from shapely.ops import unary_union
    z = zipfile.ZipFile(path)
    g = z.read([n for n in z.namelist() if n.endswith(".gcode")][0]).decode("utf-8", "ignore").splitlines()
    head = "\n".join(g[:600])
    grams = re.search(r"; total filament weight \[g\] : (.*)", head)
    tmin = re.search(r"; total estimated time: (.*)", head)
    checks = [["sliced", True, ""]]
    items = plate["items"]
    tool, zh, feat, x, y, obj = 0, None, None, None, None, None
    pts, sup, vol, sup_tools = {}, {}, {}, set()
    xmin, xmax, white, last_white, segs = 1e9, -1e9, [], -1, []
    for l in g:
        if l.startswith("; Z_HEIGHT:"):
            zh = float(l.split(":")[1]); continue
        if l.startswith("; FEATURE:"):
            feat = l[10:].strip(); continue
        if l.startswith("; start printing object, unique label id:"):
            obj = l.split(":")[1].strip(); continue
        if l.startswith("; stop printing object"):
            obj = None; continue
        mt = re.match(r"^T(\d+)", l)
        if mt and int(mt.group(1)) < 16:
            tool = int(mt.group(1))
        m = re.match(r"G[01] (?:.*?)X([-\d.]+) Y([-\d.]+)(.*)", l)
        if not m:
            continue
        nx, ny = float(m.group(1)), float(m.group(2))
        e = re.search(r"E([-\d.]+)", m.group(3))
        ext = bool(e and float(e.group(1)) > 0)
        if ext and x is not None and feat != "Prime tower":
            key = obj if obj is not None else "?"
            xmin, xmax = min(xmin, nx), max(xmax, nx)
            if feat and "upport" in feat:
                sup.setdefault(key, []).append((zh, x, y, nx, ny))
                sup_tools.add(tool)
            else:
                vol[key] = vol.get(key, 0.0) + float(e.group(1)) * FIL_AREA
                if len(pts.setdefault(key, [])) < 40000:
                    pts[key].append((nx, ny))
            if tool == 1 and zh is not None and zh > 1.0:          # digits on top (the core's signature is underneath)
                white.append(LineString([(x, y), (nx, ny)])); last_white = len(segs)
        if x is not None and (nx, ny) != (x, y):
            segs.append((tool, LineString([(x, y), (nx, ny)]), feat))
        x, y = nx, ny
    labels = [k for k in pts if k != "?"]
    n = len(items)
    if sup_tools:                                           # every support line in PLA (filament 3 = T2)
        checks.append(["support all in PLA", sup_tools == {2}, f"support printed by filaments {sorted(t + 1 for t in sup_tools)}"])
    checks.append(["one skip label per part", n == 1 or len(labels) == n, f"{len(labels)} labels for {n} parts"])
    # match each label to its planned part (nearest centre)
    owner = {}
    for k in pts:
        c = MultiPoint(pts[k][::50] or pts[k]).centroid
        owner[k] = min(range(n), key=lambda i: (items[i][1] - c.x) ** 2 + (items[i][2] - c.y) ** 2)
    # every roof that looks down at the bed is covered by support (the disc's chamber roof had none)
    from shapely import wkt as _wkt, affinity as _aff
    bare = []
    for i, (pid, cx, cy, rot) in enumerate(items):
        if not cat[pid].get("roofs"):
            continue
        need = _wkt.loads(cat[pid]["roofs"])
        if rot:
            need = _aff.rotate(need, 90.0, origin=(0, 0))
        need = _aff.translate(need, cx, cy)
        segs_ = [LineString([(a, b), (c, d)]) for k, lst in sup.items() if owner.get(k) == i for _, a, b, c, d in lst if (a, b) != (c, d)]
        got = unary_union([q.buffer(0.3) for q in segs_]) if segs_ else None
        left = need.difference(got) if got is not None else need
        left = [g for g in getattr(left.buffer(-0.5), "geoms", [left.buffer(-0.5)]) if g.area > 10.0]   # any bare patch
        if left:                                                                                       # over 10 mm2
            bare.append(f"{pid}: {sum(g.area for g in left):.0f} mm2 bare (largest {max(g.area for g in left):.0f})")
    checks.append(["every roof over the bed has support", not bare, ", ".join(bare)])
    checks.append(["inside the area both nozzles reach (x 25-325)", xmin >= 24.5 and xmax <= 325.5, f"x {xmin:.1f}..{xmax:.1f}"])
    # support: each part that needs it has it, under its channel only, no higher than the channel; none elsewhere
    bad, missing = [], []
    for k, lst in sup.items():
        i = owner.get(k)
        if i is None:
            bad.append(("no part", lst[0])); continue
        pid = items[i][0]
        fp = footprint(*items[i], cat, grow=4.5)      # the support's first layers spread up to ~4 mm past a part's edge (open channel ends)
        for zz, x0, y0, x1, y1 in lst:
            if cat[pid]["support_z"] <= 0 or zz > cat[pid]["support_z"] + 0.05 or not fp.contains(LineString([(x0, y0), (x1, y1)])):
                bad.append((pid, (zz, x1, y1))); break
    for i, (pid, *_ ) in enumerate(items):
        if cat[pid]["support_z"] > 0 and not any(owner.get(k) == i for k in sup):
            missing.append(pid)
    checks.append(["support under the channels, inside each part, no higher", not bad and not missing,
                   (f"stray support on {bad[0][0]} at z {bad[0][1][0]}" if bad else "") + (f"; no support on {', '.join(missing)}" if missing else "")])
    # 2026-12-07: and up to the channel roof (a negative support_expansion once left 0.45 mm under the tiles' roof)
    low = []
    for i, (pid, *_ ) in enumerate(items):
        tops = [zz for k, lst in sup.items() if owner.get(k) == i for zz, *_ in lst]
        if cat[pid]["support_z"] > 0 and tops and max(tops) < cat[pid]["support_z"] - 0.3:   # thin bridges everywhere now
            low.append(f"{pid} {max(tops):.2f} under a roof at {cat[pid]['support_z']:.2f}")
    checks.append(["support reaches the channel roofs", not low, ", ".join(low)])
    # per-part settings: solid parts get about their full volume, 15 % parts clearly less
    wrong = []
    for k, v in vol.items():
        i = owner.get(k)
        if i is None:
            continue
        pid = items[i][0]
        full = cat[pid]["grams"] / 1.27 * 1000.0                  # mm3 of the part
        solid = "100%" in cat[pid]["settings"]
        r = v / full
        if (solid and r < 0.85) or (not solid and r > 0.92 and full > 3000):
            wrong.append(f"{pid} {r:.0%}")
    checks.append(["each part printed with its own infill (solid or 15 %)", not wrong, ", ".join(wrong) + " of its volume"])
    # gaps between parts, measured on what is printed (support included)
    hulls = {}
    for k in pts:
        allp = pts[k] + [(a, b) for _, _, _, a, b in sup.get(k, [])]
        hulls[k] = MultiPoint(allp[::5] or allp).convex_hull if not cat[items[owner[k]][0]]["diagonal"] else footprint(*items[owner[k]], cat, grow=0.6)
    gap = min((hulls[a].distance(hulls[b]) for a in hulls for b in hulls if a < b), default=99.0)
    checks.append(["at least 2 mm between parts", gap >= 2.0, f"closest {gap:.1f} mm"])
    if white:
        W = unary_union([s.buffer(0.25) for s in white])
        cross = sum(1 for t, s, f in segs[last_white + 1:] if t == 0 and f not in ("Prime tower", None) and f != "Travel" and s.intersects(W))
        checks.append(["white printed last over the digits", cross == 0, f"{cross} brown moves over the digits after the last white"])
    return dict(grams=grams.group(1) if grams else "?", time=tmin.group(1) if tmin else "?", checks=checks)


def fresh_catalog(log=print):
    """The catalogues in this repository are frozen (each version's parts as released): nothing to rebuild."""
    return


def build(counts, out_dir, log=print):
    fresh_catalog(log)
    cat = catalog()
    os.makedirs(out_dir, exist_ok=True)
    plates = plan(counts, cat)
    log(f"{sum(int(v) for v in counts.values())} parts on {len(plates)} plates")
    reps = []
    k = 0
    while plates:
        p = plates.pop(0)
        k += 1
        rep = slice_plate(k, p, cat, out_dir, log)
        if p.get("six") and not rep["checks"][0][1]:
            # with the PLA support (filament 3) the slicer refuses the six-tile layout ("G-code conflicts"); the
            # six tiles then go on as the packer lays them out (two plates)
            log(f"plate {k}: six tiles do not fit one plate with the PLA support; packing them on two")
            for f_ in glob.glob(os.path.join(out_dir, f"dixit-board_plate{k}-*")):
                os.remove(f_)
            plates = plan({q: 1 for q, *_ in p["items"]} if len({q for q, *_ in p["items"]}) == 6 else
                          {q: sum(1 for r_, *_ in p["items"] if r_ == q) for q, *_ in p["items"]}, cat, six=False) + plates
            k -= 1
            continue
        ok = all(c[1] for c in rep["checks"])
        log(f"plate {k}: {'all checks pass' if ok else 'CHECK FAILED'} ({rep.get('grams', '?')} g, {rep.get('time', '?')})")
        reps.append(rep)
    json.dump(dict(counts=counts, plates=reps, made=time.strftime("%Y-%m-%d %H:%M")), open(os.path.join(out_dir, "report.json"), "w"), indent=1)
    return reps


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--version" in args:
        i = args.index("--version"); use_version(args[i + 1]); del args[i:i + 2]
    c = dict(a.split("=") for a in args)
    out = os.path.join(HERE, "output", f"{VERSION}-version_made-{time.strftime('%Y-%m-%d_%H%M')}")
    for r in build(c, out):
        print(r["file"], r.get("grams"), r.get("time"), [(c_[0], c_[1]) for c_ in r["checks"]])
