import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

LEAK_BUFFER = []


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)

        if parsed.path == "/health":
            self._send_json(200, {"status": "ok", "ts": time.time()})
        elif parsed.path == "/work":
            n = int(qs.get("n", ["50000"])[0])
            total = sum(i * i for i in range(n))
            self._send_json(200, {"status": "completed", "checksum": total % 100000})
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)

        if parsed.path == "/fault/memory":
            mb = int(qs.get("mb", ["25"])[0])
            for _ in range(mb):
                LEAK_BUFFER.append("x" * (1024 * 1024))
            self._send_json(200, {"allocated_mb_approx": len(LEAK_BUFFER)})
        elif parsed.path == "/fault/reset":
            LEAK_BUFFER.clear()
            self._send_json(200, {"allocated_mb_approx": 0})
        else:
            self._send_json(404, {"error": "not found"})

    def log_message(self, format, *args):
        return


def main():
    port = int(os.getenv("PORT", "8000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    server.serve_forever()


if __name__ == "__main__":
    main()
