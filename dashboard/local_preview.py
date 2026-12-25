"""Local QA only. Serve the Dashboard, five approved files and read-only API routes."""
import http.client
import json
import mimetypes
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
HOST, PORT = "127.0.0.1", 8766
UPSTREAM = ("127.0.0.1", 8000)
DIRECT = False
CLOUD = False
API = re.compile(r"/api/(?:company-master|companies(?:/[0-9]{8}(?:/(?:factories|monthly-revenue|announcements))?)?)")
FILES = {"/"+name: ROOT/name for name in ("index.html", "adapter.js", "tests.html")}
FILES["/"] = ROOT/"index.html"
for name in ("company_master", "processed/companies", "processed/factories",
             "processed/monthly_revenue", "processed/announcements"):
    FILES[f"/snapshot/data/{name}.csv"] = ROOT.parent/"data"/f"{name}.csv"


class Preview(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 20

    def log_message(self, *args):
        # A detached Windows preview has no persistent console.
        pass

    def reply(self, status, payload, kind, upstream=False):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        if upstream:
            self.send_header("X-Test-Upstream", "%s:%d" % UPSTREAM)
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.headers.get("Host") not in (f"{HOST}:{PORT}", f"localhost:{PORT}"):
            return self.send_error(403)
        path = urlsplit(self.path).path
        if CLOUD or PORT == 8765:
            if path == "/config.js":
                return self.reply(200, (ROOT/"config.js").read_bytes(), "text/javascript")
            if CLOUD and path == "/tests.html":
                return self.reply(200, FILES[path].read_bytes(), "text/html")
            if path not in ("/", "/index.html", "/adapter.js"):
                return self.send_error(404)
        if path == "/config.js":
            config = dict(apiBase="http://127.0.0.1:8000" if DIRECT else "/api",
                          csvBase="/snapshot/", proxy=not DIRECT, localDirect=DIRECT, timeout=15000)
            return self.reply(200, ("const config="+json.dumps(config)).encode(), "text/javascript")
        if path in FILES and FILES[path].is_file():
            file = FILES[path]
            kind = "text/javascript" if file.suffix == ".js" else mimetypes.guess_type(file.name)[0]
            return self.reply(200, file.read_bytes(), kind or "application/octet-stream")
        if DIRECT or not API.fullmatch(path):
            return self.send_error(404)
        conn = http.client.HTTPConnection(*UPSTREAM, timeout=12)
        try:
            conn.request("GET", path.removeprefix("/api"))
            res = conn.getresponse()
            body = res.read()
        except TimeoutError:
            return self.send_error(504, "FastAPI timeout")
        except (OSError, http.client.HTTPException):
            return self.send_error(502, "FastAPI unavailable")
        finally:
            conn.close()
        self.reply(res.status, body, res.getheader("Content-Type", "application/octet-stream"), True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--static"]:
        PORT = 8765
    elif sys.argv[1:] == ["--direct"]:
        DIRECT = True
    elif sys.argv[1:] == ["--cloud"]:
        CLOUD = True
    elif sys.argv[1:]:
        raise SystemExit("Usage: local_preview.py [--static|--direct|--cloud]")
    ThreadingHTTPServer((HOST, PORT), Preview).serve_forever()
