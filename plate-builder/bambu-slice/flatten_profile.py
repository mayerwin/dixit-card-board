"""Flatten a Bambu Studio system profile (follow "inherits") into the full
config that `bambu-studio --load-settings/--load-filaments` expects.

Usage:
  py -3 flatten_profile.py <machine|process|filament> "<profile name>" out.json [key=value ...]

Example:
  py -3 flatten_profile.py process "0.20mm Standard @BBL H2C" process.json wall_loops=4 brim_type=outer_only

Looks first in the user's updated system profiles
(%APPDATA%\\BambuStudio\\system\\BBL), then in the install's resources.
Overrides: value is kept as a string; for list-valued keys pass a comma list
(e.g. nozzle_temperature=260,260) and it becomes a JSON list.
"""
import json, os, sys

DIRS = [
    os.path.join(os.environ.get("APPDATA", ""), "BambuStudio", "system", "BBL"),
    r"C:\Program Files\Bambu Studio\resources\profiles\BBL",
]


def find(kind, name):
    for d in DIRS:
        p = os.path.join(d, kind, name + ".json")
        if os.path.isfile(p):
            return p
    raise SystemExit("profile not found: %s/%s" % (kind, name))


def load(kind, name):
    with open(find(kind, name), encoding="utf-8") as f:
        data = json.load(f)
    parent = data.pop("inherits", None)
    includes = data.pop("include", [])
    if parent:
        base = load(kind, parent)
        base.update(data)
        data = base
    # "include" templates carry the real machine G-code (start, end, layer change...).
    # Missing them silently gives a generic start G-code with no leveling or chamber heating.
    for inc in includes:
        with open(find(kind, inc), encoding="utf-8") as f:
            t = json.load(f)
        for k, v in t.items():
            if k not in ("name", "instantiation", "type", "from", "setting_id"):
                data[k] = v
    return data


def main():
    kind, name, out = sys.argv[1:4]
    data = load(kind, name)
    data["name"] = name
    data["from"] = "system"
    data.setdefault("type", kind)
    for kv in sys.argv[4:]:
        k, v = kv.split("=", 1)
        old = data.get(k)
        data[k] = v.split(",") if isinstance(old, list) else v
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)
    print("wrote %s (%d keys)" % (out, len(data)))


if __name__ == "__main__":
    main()
