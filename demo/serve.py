"""Serve the demo and relay requests to the local Marketplace gateway."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

GATEWAY = "http://127.0.0.1:18080"
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css"),
          "/architecture": ("architecture.html", "text/html"),
          "/architecture.js": ("architecture.js", "text/javascript"),
          "/architecture.css": ("architecture.css", "text/css")}
SERVICES = {"auth", "orders", "catalog", "notifications", "analytics", "payments", "health", "subscriptions", "delivery"}


class Demo(BaseHTTPRequestHandler):
    def reply(self, status, data, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def handle_request(self):
        if self.command == "GET" and self.path in ASSETS:
            name, mime = ASSETS[self.path]
            self.reply(200, Path(__file__).with_name(name).read_bytes(), mime + "; charset=utf-8")
            return
        path = self.path.removeprefix("/api/")
        if not self.path.startswith("/api/") or path.split("/")[0] not in SERVICES:
            self.reply(404, b'{"detail":"Route not found"}', "application/json")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 <= length <= 65536:
            self.reply(413, b'{"detail":"Invalid request size"}', "application/json")
            return
        headers = {k: self.headers[k] for k in ("Authorization", "Content-Type") if k in self.headers}
        request = Request(GATEWAY + "/" + path, self.rfile.read(length) if length else None,
                          headers, method=self.command)
        try:
            with urlopen(request, timeout=12) as response:
                self.reply(response.status, response.read(), response.headers["Content-Type"])
        except HTTPError as exc:
            with exc:
                self.reply(exc.code, exc.read(), exc.headers.get("Content-Type", "application/json"))
        except (URLError, TimeoutError):
            self.reply(502, b'{"detail":"Local gateway unavailable on port 18080"}', "application/json")

    do_GET = handle_request
    do_POST = handle_request
    do_PATCH = handle_request


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8766)
    options = parser.parse_args()
    print(f"Marketplace store: http://127.0.0.1:{options.port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", options.port), Demo).serve_forever()
