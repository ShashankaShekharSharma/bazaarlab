import json, os
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import engine

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "index.html")
PUBLIC = bool(os.environ.get("RENDER") or os.environ.get("PORT"))

class H(BaseHTTPRequestHandler):
    def send(self, body, kind="application/json", code=200):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        return PUBLIC or self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")

    def do_GET(self):
        if not self.local(): return self.send(b"{}", code=403)
        if self.path == "/": self.send(open(PAGE, "rb").read(), "text/html; charset=utf-8")
        elif self.path == "/api/universes": self.send(json.dumps(list(engine.UNIVERSES)).encode())
        else: self.send(b"{}", code=404)

    def do_POST(self):
        if not self.local(): return self.send(b"{}", code=403)
        try:
            if "application/json" not in self.headers.get("Content-Type", ""): raise ValueError("JSON only.")
            size = int(self.headers["Content-Length"])
            if size > 20_000_000: raise ValueError("File is too large (20 MB max).")
            out = engine.simulate(json.loads(self.rfile.read(size)))
            self.send(json.dumps(out, allow_nan=False).encode())
        except Exception as e:
            self.send(json.dumps({"error": str(e)}).encode(), code=400)

if __name__ == "__main__":
    host = "0.0.0.0" if PUBLIC else "127.0.0.1"
    port = int(os.environ.get("PORT") or (10000 if PUBLIC else 8000))
    print(f"BazaarLab running on http://{host}:{port}", flush=True)
    ThreadingHTTPServer((host, port), H).serve_forever()
