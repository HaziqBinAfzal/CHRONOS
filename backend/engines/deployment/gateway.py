"""Local CHRONOS release traffic gateway."""

import json

from http.server import (
    BaseHTTPRequestHandler,
    ThreadingHTTPServer
)

from urllib.error import HTTPError
from urllib.request import urlopen
from urllib.parse import urlsplit

from backend.engines.deployment.engine import (
    PORTS,
    state
)


class Gateway(BaseHTTPRequestHandler):

    def respond(self, status, payload, content_type):

        self.send_response(status)

        self.send_header(
            "Content-Type", content_type
        )

        self.send_header(
            "Content-Length", str(len(payload))
        )

        self.send_header(
            "Cache-Control", "no-store"
        )

        self.end_headers()

        self.wfile.write(payload)

    def send_json(self, status, data):

        self.respond(
            status,
            json.dumps(data).encode(),
            "application/json"
        )

    def do_GET(self):
        route = urlsplit(self.path).path

        try:

            active = state()["active"]

            if route == "/__chronos/deployment":

                self.send_json(200, {
                    "active": active
                })

                return

            if not active:

                self.send_json(503, {
                    "error": "No active release"
                })

                return

            port = PORTS[active["slot"]]

            if route not in (
                "/", "/health", "/api/analytics"
            ):

                self.send_json(404, {
                    "error": "Not found"
                })

                return

            with urlopen(
                f"http://127.0.0.1:{port}{route}",
                timeout=5
            ) as response:

                self.respond(
                    response.status,
                    response.read(),
                    response.headers.get(
                        "Content-Type",
                        "application/json"
                    )
                )

        except HTTPError as error:

            self.send_json(error.code, {
                "error": "Upstream request failed"
            })

        except Exception:

            self.send_json(503, {
                "error": "Active release unavailable"
            })


if __name__ == "__main__":

    print(
        "CHRONOS live gateway: http://127.0.0.1:8780",
        flush=True
    )

    ThreadingHTTPServer(
        ("127.0.0.1", 8780),
        Gateway
    ).serve_forever()
