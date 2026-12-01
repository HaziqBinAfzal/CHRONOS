"""CHRONOS compiled frontend and local API gateway."""

import http.client
import json
import mimetypes

from http.server import (
    BaseHTTPRequestHandler,
    ThreadingHTTPServer
)

from pathlib import Path
from urllib.parse import urlsplit, unquote


ROOT = Path(__file__).resolve().parents[2]

DIST = ROOT / "frontend/dist"

TOKEN_PATH = ROOT / "storage/.api-token"

HOSTS = {
    "localhost:8791",
    "127.0.0.1:8791"
}

ORIGINS = {
    "http://localhost:8791",
    "http://127.0.0.1:8791"
}


class Web(BaseHTTPRequestHandler):

    def respond(
        self, status, content,
        content_type="application/json"
    ):

        self.send_response(status)

        self.send_header(
            "Content-Type", content_type
        )

        self.send_header(
            "Content-Length", str(len(content))
        )

        self.send_header(
            "Cache-Control", "no-store"
        )

        self.send_header(
            "X-Content-Type-Options", "nosniff"
        )

        self.send_header(
            "X-Frame-Options", "DENY"
        )

        self.send_header(
            "Referrer-Policy", "no-referrer"
        )

        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "connect-src 'self'; "
            "object-src 'none'; "
            "frame-ancestors 'none'; "
            "base-uri 'none'; "
            "form-action 'self'"
        )

        self.end_headers()

        self.wfile.write(content)

    def reject(self, status, message):

        self.respond(
            status,
            json.dumps({
                "error": message
            }).encode()
        )

    def allowed(self):

        if self.headers.get("Host") not in HOSTS:

            self.reject(403, "Host denied")
            return False

        origin = self.headers.get("Origin")

        if origin and origin not in ORIGINS:

            self.reject(403, "Origin denied")
            return False

        if (
            self.headers.get("Sec-Fetch-Site") == "cross-site"
            and not (
                self.command == "GET"
                and self.headers.get("Sec-Fetch-Mode") == "navigate"
                and self.headers.get("Sec-Fetch-Dest") == "document"
                and urlsplit(self.path).path in (
                    "/",
                    "/chronos-v3/",
                    "/chronos-v3/index.html", "/chronos-v4/", "/chronos-v4/index.html", "/intelligence/index.html")
            )
        ):

            self.reject(403, "Cross-site request denied")
            return False

        return True

    def proxy(self, body=None):

        connection = None

        try:

            token = TOKEN_PATH.read_text().strip()

            headers = {
                "Authorization": "Bearer " + token
            }

            if body is not None:

                headers["Content-Type"] = (
                    "application/json"
                )

            connection = http.client.HTTPConnection(
                "127.0.0.1", 8790, timeout=30
            )

            connection.request(
                self.command,
                self.path,
                body=body,
                headers=headers
            )

            response = connection.getresponse()

            content = response.read(32 * 1024 * 1024 + 1)

            if len(content) > 32 * 1024 * 1024:

                self.reject(
                    502, "Backend response exceeds limit"
                )

                return

            self.respond(
                response.status,
                content
            )

        except Exception:

            self.reject(
                502, "Intelligence backend unavailable"
            )

        finally:

            if connection:
                connection.close()

    def do_GET(self):
        route = urlsplit(self.path).path

        if route.startswith("/api/v3/investigations/"):

            if not self.allowed():
                return

            from backend.services.conversation_gateway import get_job

            try:
                job = get_job(route.rsplit("/", 1)[-1])
                if job is None:
                    self.reject(404, "Investigation not found")
                    return

                self.respond(200, json.dumps(job).encode())
            except (KeyError, ValueError):
                self.reject(404, "Investigation not found")

            return


        if not self.allowed():
            return

        route = unquote(
            urlsplit(self.path).path
        )

        if route.startswith("/api/"):

            self.proxy()
            return

        if route == "/":

            route = "/index.html"

        path = (
            DIST / route.lstrip("/")
        ).resolve()

        if not path.is_relative_to(DIST.resolve()):

            self.reject(403, "Path denied")
            return

        if not path.is_file():

            self.reject(404, "Resource not found")
            return

        content_type = (
            mimetypes.guess_type(path.name)[0]
            or "application/octet-stream"
        )

        self.respond(
            200,
            path.read_bytes(),
            content_type
        )

    def do_POST(self):
        if urlsplit(self.path).path in (
            "/api/v3/investigations",
            "/api/v3/followups"
        ):

            if not self.allowed():
                return

            if self.headers.get("Origin") not in ORIGINS:
                self.reject(403, "Trusted origin required")
                return

            if self.headers.get("Transfer-Encoding"):
                self.reject(400, "Transfer encoding denied")
                return

            if self.headers.get_content_type() != "application/json":
                self.reject(415, "JSON required")
                return

            from backend.services.conversation_gateway import submit

            try:
                length = int(self.headers.get("Content-Length", "0"))

                if not 0 < length <= 8192:
                    raise ValueError("Invalid request length")

                self.connection.settimeout(10)

                body = self.rfile.read(length)

                if len(body) != length:
                    raise ValueError("Incomplete request")

                payload = json.loads(body)

                if urlsplit(self.path).path == "/api/v3/followups":

                    from backend.services.conversation_gateway import submit_followup

                    result = submit_followup(payload)

                else:

                    result = submit(payload)

                self.respond(202, json.dumps(result).encode())

            except ValueError:
                self.reject(400, "Invalid investigation request")
            except RuntimeError:
                self.reject(409, "Investigation already active")
            except Exception:
                self.reject(500, "Unable to start investigation")

            return


        if not self.allowed():
            return

        if self.headers.get("Origin") not in ORIGINS:

            self.reject(403, "Trusted origin required")
            return

        if urlsplit(self.path).path not in (
            "/api/jobs",
            "/api/v2/jobs"
        ):

            self.reject(404, "Endpoint not found")
            return

        if self.headers.get_content_type() != (
            "application/json"
        ):

            self.reject(415, "JSON required")
            return

        try:

            length = int(
                self.headers.get("Content-Length", "0")
            )

        except ValueError:

            self.reject(400, "Invalid request")
            return

        limit = (
            8192
            if urlsplit(self.path).path == "/api/v2/jobs"
            else 4096
        )

        if self.headers.get("Transfer-Encoding"):
            self.reject(400, "Unsupported transfer encoding")
            return

        if not 0 < length <= limit:

            self.reject(413, "Invalid request size")
            return

        self.proxy(
            self.rfile.read(length)
        )


def main():

    if not (DIST / "index.html").is_file():

        raise RuntimeError(
            "Frontend build missing. Run npm run build."
        )

    server = ThreadingHTTPServer(
        ("127.0.0.1", 8791),
        Web
    )

    print(
        "CHRONOS application server: "
        "http://127.0.0.1:8791",
        flush=True
    )

    server.serve_forever()


if __name__ == "__main__":
    main()
