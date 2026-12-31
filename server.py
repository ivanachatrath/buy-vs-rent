#!/usr/bin/env python3
"""Local website for the buy-vs-rent model. No installs needed.

    python3 server.py          # then open http://localhost:8000
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from urllib.parse import parse_qs, urlparse

from rentvsbuy.rentcast import RentCastError, api_key, find_listings
from rentvsbuy.report import build_report

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PORT", sys.argv[1] if len(sys.argv) > 1 else 8000))


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            with open(os.path.join(ROOT, "web", "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        if self.path == "/api/example":
            with open(os.path.join(ROOT, "scenarios", "example.json"), "rb") as f:
                return self._send(200, f.read())
        url = urlparse(self.path)
        if url.path.startswith("/data/"):
            rel = os.path.normpath(url.path.lstrip("/"))
            full = os.path.join(ROOT, rel)
            if rel.startswith("data" + os.sep) and rel.endswith(".json") and os.path.isfile(full):
                with open(full, "rb") as f:
                    return self._send(200, f.read())
            return self._send(404, {"error": "not found"})
        if url.path == "/api/listings":
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                beds = int(q["beds"]) if q.get("beds") else None
                count = min(max(int(q.get("count") or 3), 2), 6)
                return self._send(200, find_listings(q.get("zip", ""), beds, q.get("type"), count))
            except (RentCastError, ValueError) as e:
                return self._send(400, {"error": str(e)})
        if url.path == "/api/status":
            return self._send(200, {"rentcast_key": bool(api_key())})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/api/run":
            return self._send(404, {"error": "not found"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            sc = json.loads(self.rfile.read(length) or b"{}")
            self._send(200, build_report(sc))
        except (ValueError, KeyError, TypeError) as e:
            self._send(400, {"error": str(e)})

    def log_message(self, fmt, *args):
        sys.stderr.write("%s\n" % (fmt % args))


if __name__ == "__main__":
    print(f"Buy vs Rent running at http://localhost:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
