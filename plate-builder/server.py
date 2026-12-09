"""Plate builder, step 3: the app. A small local web page (http://localhost:8790) to pick parts and get checked,
print-ready plates. Started by "Plate Builder.bat" (next to this file); it opens the browser by itself.
The parts come from the board's versions in this repository (versions/<id>/catalog/); the page picks the version."""
import importlib, json, os, subprocess, sys, threading, time, webbrowser
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, unquote

HERE = os.path.dirname(os.path.abspath(__file__))
CUSTOM = os.path.join(HERE, "output")                   # the plates it makes
PORT = int(os.environ.get("PB_PORT", 8790))          # another port: set PB_PORT
sys.path.insert(0, HERE)
import builder
from urllib.parse import parse_qs

state = dict(busy=False, log=[], plates=[], out=None, error=None, version=builder.VERSION)


def log(msg):
    state["log"].append(time.strftime("%H:%M:%S ") + msg)


def run_build(counts, version):
    try:
        importlib.reload(builder)                              # always the builder as it is on disk
        builder.use_version(version)
        out = os.path.join(CUSTOM, f"{version}-version_made-{time.strftime('%Y-%m-%d_%H%M%S')}")
        state["out"] = out
        log(f"parts of the {version} version")
        state["plates"] = builder.build(counts, out, log)
        log("done: " + out)
    except Exception as e:                                     # shown in the page
        state["error"] = str(e)
        log("error: " + str(e))
    finally:
        state["busy"] = False


class H(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        b = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def send_file(self, path, ctype):
        if not os.path.isfile(path):
            self.send_error(404); return
        b = open(path, "rb").read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        p = unquote(u.path)
        if p in ("/", "/index.html"):
            return self.send_file(os.path.join(HERE, "index.html"), "text/html; charset=utf-8")
        if p == "/api/versions":
            return self.send_json(builder.versions())
        if p == "/api/catalog":
            vid = parse_qs(u.query).get("v", [builder.versions()[0]["id"]])[0]
            if vid not in [v["id"] for v in builder.versions()]:
                return self.send_json(dict(error="no such version"), 404)
            parts = json.load(open(os.path.join(builder.VERSIONS_DIR, vid, "catalog", "catalog.json")))["parts"]
            return self.send_json([{k: v for k, v in q.items() if k not in ("meshes", "roofs")} for q in parts])
        if p == "/api/status":
            return self.send_json(state)
        if p.startswith("/thumb/"):                            # /thumb/<version>/<part>.png
            parts_ = p.split("/")
            if len(parts_) == 4 and parts_[2] in [v["id"] for v in builder.versions()]:
                return self.send_file(os.path.join(builder.VERSIONS_DIR, parts_[2], "catalog", os.path.basename(parts_[3])), "image/png")
        if p.startswith("/out/") and state["out"]:
            return self.send_file(os.path.join(state["out"], os.path.basename(p)), "image/png")
        if p == "/api/open" and state["out"]:
            os.startfile(state["out"])
            return self.send_json(dict(ok=True))
        self.send_error(404)

    def do_POST(self):
        if urlparse(self.path).path == "/api/build":
            if state["busy"]:
                return self.send_json(dict(error="already building"), 409)
            n = int(self.headers.get("Content-Length", 0))
            req = json.loads(self.rfile.read(n) or b"{}")
            version = req.get("version") or builder.versions()[0]["id"]
            if version not in [v["id"] for v in builder.versions()]:
                return self.send_json(dict(error="no such version"), 400)
            counts = {k: int(v) for k, v in req.get("counts", {}).items() if int(v) > 0}
            if not counts:
                return self.send_json(dict(error="nothing chosen"), 400)
            state.update(busy=True, log=[], plates=[], error=None, version=version)           # audit: busy before the thread (no double build)
            threading.Thread(target=run_build, args=(counts, version), daemon=True).start()
            return self.send_json(dict(ok=True))
        self.send_error(404)


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    url = f"http://localhost:{PORT}/"
    print("Plate builder at", url, "(close this window to stop it)")
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    srv.serve_forever()
