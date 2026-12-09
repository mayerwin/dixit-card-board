"""Headless Bambu Studio slice: flatten system profiles, slice, write a
.gcode.3mf project that opens in Bambu Studio ready to print.

Multi-colour: repeat --filament (filament 1, 2, ...), prefix --fset with the
filament number ("2:filament_colour=#000000"; no prefix = all filaments) and
pass a multi-part .3mf made by multipart_3mf.py (each part carries its filament).

Usage (one line):
  py -3 slice.py --machine "Bambu Lab H2C 0.4 nozzle" --process "0.20mm Standard @BBL H2C"
      --filament "Bambu ASA @BBL H2C" --plate "Textured PEI Plate" --copies 2
      --set wall_loops=4 --set sparse_infill_density=40%
      --fset filament_colour=#FFFFFF
      --out "...\\print\\part.gcode.3mf" model.stl [more.stl ...]

--min-save: print-ready file without the model (Studio opens it in Preview and
prints it exactly as sliced; no re-slice, so Sync cannot replace presets).

--set applies to the process profile, --mset to the machine, --fset to the
filament. Flattened profiles are saved next to the output in profiles\\ so the
job can be reproduced. Prints the slicer's result summary (time, grams).
"""
import argparse, json, os, shutil, subprocess, sys, tempfile, zipfile, re

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from flatten_profile import load  # noqa: E402

EXE = r"C:\Program Files\Bambu Studio\bambu-studio.exe"
ID_KEY = {"machine": "printer_settings_id", "process": "print_settings_id", "filament": "filament_settings_id"}


def flat(kind, name, sets, path):
    d = load(kind, name)
    d.update({"name": name, "from": "system", ID_KEY[kind]: name})
    d.setdefault("type", kind)
    for kv in sets:
        k, v = kv.split("=", 1)
        d[k] = v.split(",") if isinstance(d.get(k), list) or (k not in d and "," in v) else v
    with open(path, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=4)


def mark_modified(out, pkeys, fkeys, mkeys):
    """The CLI writes different_settings_to_system empty, so the GUI treats the
    project as the plain system preset and re-slices with system values
    (seen 2026-11-07: 100% infill/4 walls/supports dropped). List the
    overridden keys so Studio keeps them as project modifications."""
    tmp = os.path.join(tempfile.gettempdir(), "bambu-slice-mark-%d.3mf" % os.getpid())  # not in Dropbox (sync locks); per process so parallel slices do not collide
    with zipfile.ZipFile(out) as zi, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zo:
        for it in zi.infolist():
            data = zi.read(it.filename)
            if it.filename == "Metadata/project_settings.config":
                d = json.loads(data)
                n_fil = len(d.get("filament_settings_id", [""]))
                d["different_settings_to_system"] = [";".join(pkeys)] + [";".join(fkeys)] * n_fil + [";".join(mkeys)]
                data = json.dumps(d, indent=4).encode("utf-8")
            zo.writestr(it, data)
    import time
    for i in range(20):  # Dropbox may hold the fresh file briefly
        try:
            shutil.copyfile(tmp, out)
            break
        except PermissionError:
            time.sleep(1)
    else:
        raise
    os.remove(tmp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--machine", required=True)
    ap.add_argument("--process", required=True)
    ap.add_argument("--filament", action="append", required=True,
                    help="repeat for multi-colour: filament 1, 2, ...")
    ap.add_argument("--plate", default="Textured PEI Plate")
    ap.add_argument("--copies", type=int, default=1)
    ap.add_argument("--no-arrange", action="store_true", help="keep the objects where the 3MF puts them (multipart_3mf NAME@X,Y)")
    ap.add_argument("--set", action="append", default=[])
    ap.add_argument("--mset", action="append", default=[])
    ap.add_argument("--fset", action="append", default=[])
    ap.add_argument("--out", required=True)
    ap.add_argument("--min-save", action="store_true",
                    help="sliced file without the model (like Studio's Export plate sliced file): "
                         "Studio opens it in preview and prints it as sliced, without re-slicing or syncing presets")
    ap.add_argument("models", nargs="+")
    a = ap.parse_args()

    out = os.path.abspath(a.out)
    prof = os.path.join(os.path.dirname(out), "profiles")
    os.makedirs(prof, exist_ok=True)
    flat("machine", a.machine, a.mset, os.path.join(prof, "machine.json"))
    flat("process", a.process, a.set, os.path.join(prof, "process.json"))
    fpaths = []
    for i, fname in enumerate(a.filament, 1):
        sets = [kv.split(":", 1)[1] if re.match(r"^\d+:", kv) else kv for kv in a.fset
                if not re.match(r"^\d+:", kv) or int(kv.split(":", 1)[0]) == i]
        fp = os.path.join(prof, "filament.json" if len(a.filament) == 1 else "filament_%d.json" % i)
        flat("filament", fname, sets, fp)
        fpaths.append(fp)

    if os.path.exists(out):
        os.remove(out)  # never leave a stale project that looks like a fresh result
    work = tempfile.mkdtemp(prefix="bambu-slice-")  # CLI drops temp files in cwd
    models = [os.path.abspath(m) for m in a.models] * a.copies
    cmd = [EXE, "--debug", "2", "--curr-bed-type", a.plate, "--arrange", "0" if a.no_arrange else "1", "--orient", "0",
           "--load-settings", os.path.join(prof, "machine.json") + ";" + os.path.join(prof, "process.json"),
           "--load-filaments", ";".join(fpaths),
           "--slice", "0", "--export-3mf", out] + (["--min-save"] if a.min_save else []) + models
    r = subprocess.run(cmd, cwd=work, capture_output=True, text=True)
    res = os.path.join(work, "result.json")
    rc = None
    if os.path.isfile(res):
        j = json.load(open(res, encoding="utf-8"))
        rc = j.get("return_code")
        print("result:", j.get("error_string"), "return_code", rc)
        for p in j.get("sliced_plates", []):
            g = sum(f.get("total_used_g", 0) for f in p.get("filaments", []))
            print("plate %s: %d objects, %.1f g" % (p.get("id"), len(p.get("objects", [])), g))
    else:
        print("no result.json; exit", r.returncode, r.stdout[-2000:], r.stderr[-2000:])
    if os.path.isfile(out) and rc == 0:
        keys = lambda sets: sorted({kv.split("=", 1)[0] for kv in sets})
        mark_modified(out, keys(a.set), keys([re.sub(r"^\d+:", "", kv) for kv in a.fset]), keys(a.mset))
    if os.path.isfile(out):
        z = zipfile.ZipFile(out)
        gname = [n for n in z.namelist() if n.endswith(".gcode")]
        if gname:
            head = z.read(gname[0]).decode("utf-8", "ignore")
            m = re.search(r"total estimated time: ([^\n;]+)", head)
            print("estimated time:", m.group(1) if m else "?")
        prev = os.path.splitext(out)[0].replace(".gcode", "") + "_plate.png"
        open(prev, "wb").write(z.read("Metadata/plate_1.png"))
        print("wrote", out, "and", prev)
    shutil.rmtree(work, ignore_errors=True)
    ok = os.path.isfile(out) and rc == 0
    if not ok and os.path.isfile(out):
        os.remove(out)
    print("OK" if ok else "FAILED: no valid project written")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
