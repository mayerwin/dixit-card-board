"""Build a Bambu Studio 3MF with multi-part objects, each part assigned to a filament,
so slice.py can slice multi-colour parts (e.g. a white body with a black inlaid label).

Usage:
  py -3 multipart_3mf.py --out job.3mf --object NAME body.stl:1 label.stl:2 [--object NAME2 ...]
A part may carry a third field, its kind: PATH:FIL:blocker (support blocker), :enforcer (support
enforcer), :modifier, :negative; default is a normal part. E.g. glasses.stl:1 hinge_zone.stl:1:blocker
A modifier can carry its own settings after a 4th colon, ';'-separated: zone.stl:1:modifier:wall_loops=1
Parts must already be in print orientation and in the same coordinate frame (they are
placed together; slice.py's --arrange then lays out the objects). Parts should not overlap:
subtract the inlay from the body before exporting. Needs numpy-stl or trimesh (trimesh used).
"""
import argparse, os, zipfile
import numpy as np
import trimesh

CT = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
 <Default Extension="config" ContentType="text/xml"/>
</Types>"""
RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>"""


SUBTYPES = dict(part="normal_part", blocker="support_blocker", enforcer="support_enforcer",
                modifier="modifier_part", negative="negative_part")


def mesh_xml(m):
    v = "\n".join('<vertex x="%.5f" y="%.5f" z="%.5f"/>' % tuple(p) for p in m.vertices)
    t = "\n".join('<triangle v1="%d" v2="%d" v3="%d"/>' % tuple(f) for f in m.faces)
    return "<mesh><vertices>\n%s\n</vertices><triangles>\n%s\n</triangles></mesh>" % (v, t)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--object", nargs="+", action="append", required=True, metavar="NAME PART:FIL")
    a = ap.parse_args()
    res, build, cfg = [], [], []
    nid = 1
    for k, spec in enumerate(a.object):
        name, parts = spec[0], spec[1:]
        pos = (165.0, 160.0)                   # 2026-12-07: NAME@X,Y places the object's centre there (with slice.py --no-arrange)
        oopts = ""                             # 2026-12-07: NAME@X,Y|key=val;key=val sets the object's own settings
        if "|" in name:
            name, oopts = name.split("|", 1)
        if "@" in name:
            name, xy = name.split("@", 1)
            pos = tuple(float(v) for v in xy.split(","))
        comp, pcfg = [], []
        meshes = []
        for p in parts:
            opts = ""   # PATH:FIL:modifier:key=value;key=value  -> settings of that modifier
            m4 = p.rsplit(":", 3)
            if len(m4) == 4 and m4[2] in SUBTYPES and m4[1].isdigit() and "=" in m4[3]:
                p, opts = ":".join(m4[:3]), m4[3]
            bits = p.rsplit(":", 2)
            if len(bits) == 3 and bits[2] in SUBTYPES and bits[1].isdigit():
                path, fil, kind = bits
            else:
                (path, fil), kind = p.rsplit(":", 1), "part"
            m = trimesh.load(path, force="mesh")
            meshes.append((m, int(fil), os.path.splitext(os.path.basename(path))[0], SUBTYPES[kind], opts))
        lo = np.min([m.bounds[0] for m, _, _, st, _ in meshes if st == "normal_part"], axis=0)
        hi = np.max([m.bounds[1] for m, _, _, st, _ in meshes if st == "normal_part"], axis=0)
        c = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]])
        for m, fil, pname, st, opts in meshes:
            m = m.copy(); m.apply_translation(-c)
            res.append('<object id="%d" type="model">%s</object>' % (nid, mesh_xml(m)))
            comp.append('<component objectid="%d"/>' % nid)
            extra = "".join('   <metadata key="%s" value="%s"/>\n' % tuple(kv.split("=", 1)) for kv in opts.split(";") if kv)
            pcfg.append('  <part id="%d" subtype="%s">\n   <metadata key="name" value="%s"/>\n'
                        '   <metadata key="extruder" value="%d"/>\n%s  </part>' % (nid, st, pname, fil, extra))
            nid += 1
        oid = nid; nid += 1
        res.append('<object id="%d" type="model"><components>%s</components></object>' % (oid, "".join(comp)))
        build.append('<item objectid="%d" transform="1 0 0 0 1 0 0 0 1 %.2f %.2f %.4f" printable="1"/>' % (
            oid, pos[0], pos[1], -0.0))   # 2026-11-29: every object starts at the bed centre (an object off the plate is not arranged; a 300 mm part at x 60 failed)
        oextra = "".join('  <metadata key="%s" value="%s"/>\n' % tuple(kv.split("=", 1)) for kv in oopts.split(";") if kv)
        cfg.append(' <object id="%d">\n  <metadata key="name" value="%s"/>\n  <metadata key="extruder" value="1"/>\n%s%s\n </object>'
                   % (oid, name, oextra, "\n".join(pcfg)))
    model = ('<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" '
             'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n<resources>\n%s\n</resources>\n'
             '<build>\n%s\n</build>\n</model>' % ("\n".join(res), "\n".join(build)))
    conf = '<?xml version="1.0" encoding="UTF-8"?>\n<config>\n%s\n</config>' % "\n".join(cfg)
    with zipfile.ZipFile(a.out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CT)
        z.writestr("_rels/.rels", RELS)
        z.writestr("3D/3dmodel.model", model)
        z.writestr("Metadata/model_settings.config", conf)
    print("wrote", a.out, "objects:", len(a.object))


if __name__ == "__main__":
    main()
