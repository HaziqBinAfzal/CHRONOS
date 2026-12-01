"""Reference application HTTP service."""

import json

from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from applications.reference.engine import analyze_transactions
from applications.reference.dataset import generate_transactions


class Handler(BaseHTTPRequestHandler):

    def send_json(self, status, data):

        payload = json.dumps(data).encode()

        self.send_response(status)
        self.send_header(
            "Content-Type", "application/json"
        )
        self.send_header(
            "Content-Length", str(len(payload))
        )
        self.send_header(
            "Cache-Control", "no-store"
        )
        self.end_headers()

        self.wfile.write(payload)

    def do_GET(self):

        if self.path == "/health":

            self.send_json(
                200,
                {
                    "status": "ok",
                    "service": "chronos-reference"
                }
            )

        elif self.path == "/api/analytics":

            result = analyze_transactions(
                generate_transactions(10000)
            )

            self.send_json(200, result)

        elif self.path == "/":

            self.send_json(
                200,
                {
                    "application": "CHRONOS Reference",
                    "description": (
                        "Transaction analytics service"
                    ),
                    "endpoints": [
                        "/health",
                        "/api/analytics"
                    ]
                }
            )

        else:

            self.send_json(
                404, {"error": "Not found"}
            )


if __name__ == "__main__":

    server = ThreadingHTTPServer(
        ("0.0.0.0", 8080), Handler
    )

    print(
        "CHRONOS reference service started",
        flush=True
    )

    server.serve_forever()
