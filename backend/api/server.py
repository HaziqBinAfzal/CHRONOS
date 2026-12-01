"""CHRONOS local intelligence control plane."""

import hmac
import json
import os
import re
import secrets

from http.server import (
    BaseHTTPRequestHandler,
    ThreadingHTTPServer
)

from pathlib import Path
from urllib.parse import urlsplit

from backend.services import jobs

from backend.engines.deployment.engine import (
    state,
    health
)


ROOT = Path(__file__).resolve().parents[2]
STORAGE = ROOT / "storage"

PORT = 8790

TOKEN_PATH = STORAGE / ".api-token"

TOKEN_PATH.parent.mkdir(
    parents=True, exist_ok=True
)

if not TOKEN_PATH.exists():

    descriptor = os.open(
        TOKEN_PATH,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        0o600
    )

    with os.fdopen(descriptor, "w") as handle:
        handle.write(secrets.token_urlsafe(32))

os.chmod(TOKEN_PATH, 0o600)

TOKEN = TOKEN_PATH.read_text().strip()

ALLOWED_HOSTS = {
    "localhost:8790",
    "127.0.0.1:8790"
}

ALLOWED_ORIGINS = {
    "http://localhost:8790",
    "http://127.0.0.1:8790"
}


def read_json(path):
    return json.loads(path.read_text())


def reports(pattern):

    paths = sorted(
        STORAGE.glob(pattern),
        key=lambda path: path.stat().st_mtime,
        reverse=True
    )

    return [
        read_json(path)
        for path in paths[:100]
    ]


def pipeline_history():
    return reports("pipelines/*/pipeline.json")


def investigation_history():
    return reports(
        "verification/investigation-*/investigation.json"
    )


def deployment_history():

    return [
        report for report in reports(
            "deployments/*.json"
        )
        if "deployment_id" in report
    ]


def overview():

    pipelines = pipeline_history()

    return {
        "platform": "CHRONOS",
        "mode": "local-development",
        "pipelines": {
            "total": len(pipelines),
            "passed": sum(
                p["status"] == "passed"
                for p in pipelines
            ),
            "blocked": sum(
                p["status"] == "blocked"
                for p in pipelines
            ),
            "running": sum(
                p["status"] == "running"
                for p in pipelines
            )
        },
        "regression_findings": sum(
            len(p.get("findings", []))
            for p in pipelines
        ),
        "security_findings": sum(
            len(p.get("security_findings", []))
            for p in pipelines
        ),
        "investigations": len(
            investigation_history()
        ),
        "latest_pipeline": (
            pipelines[0] if pipelines else None
        ),
        "deployment": state()
    }


class API(BaseHTTPRequestHandler):

    def respond(self, status, data):

        payload = json.dumps(
            data,
            ensure_ascii=False,
            allow_nan=False
        ).encode()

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
        self.send_header(
            "X-Content-Type-Options", "nosniff"
        )
        self.end_headers()

        self.wfile.write(payload)

    def valid_request(self):

        if self.headers.get("Host") not in ALLOWED_HOSTS:

            self.respond(403, {
                "error": "Unrecognized host"
            })

            return False

        origin = self.headers.get("Origin")

        if origin and origin not in ALLOWED_ORIGINS:

            self.respond(403, {
                "error": "Unrecognized origin"
            })

            return False

        return True

    def authorized(self):

        supplied = self.headers.get(
            "Authorization", ""
        )

        return hmac.compare_digest(
            supplied, "Bearer " + TOKEN
        )

    def do_GET(self):

        if not self.valid_request():
            return

        route = urlsplit(self.path).path

        if route == "/api/health":

            self.respond(200, {
                "status": "ok",
                "service": "chronos-intelligence"
            })

            return

        if not self.authorized():

            self.respond(401, {
                "error": "Authorization required"
            })

            return

        try:

            if route == "/api/v2/workspace":

                from urllib.parse import parse_qs
                from backend.services.workspace import workspace

                query = parse_qs(
                    urlsplit(self.path).query,
                    keep_blank_values=True
                )

                if (
                    set(query) - {"project_id"}
                    or any(len(v) != 1 for v in query.values())
                ):
                    self.respond(400, {
                        "error": "Invalid workspace query"
                    })
                    return

                project_id = query.get(
                    "project_id", [None]
                )[0]

                try:
                    result = workspace(project_id)
                except ValueError:
                    self.respond(400, {
                        "error": "Invalid or unknown project"
                    })
                    return

            elif re.fullmatch(
                r"/api/v2/jobs/[a-f0-9]{32}",
                route
            ):

                from backend.services.intelligence_jobs import get

                result = get(route.split("/")[-1])

            elif route == "/api/overview":
                result = overview()

            elif route == "/api/pipelines":
                result = pipeline_history()

            elif route == "/api/benchmarks":
                result = reports(
                    "benchmarks/run-*.json"
                )

            elif route == "/api/regressions":
                result = reports(
                    "pipelines/*/regression.json"
                )

            elif route == "/api/investigations":
                result = investigation_history()

            elif route == "/api/security":
                result = reports(
                    "pipelines/*/security.json"
                )

            elif route == "/api/deployments":
                result = deployment_history()

            elif route == "/api/deployment/status":

                result = state()

                active = result["active"]

                result["healthy"] = (
                    health(active["port"], timeout=3)
                    if active else False
                )

            elif route == "/api/jobs":
                result = reports("jobs/*.json")

            elif re.fullmatch(
                r"/api/pipelines/[a-f0-9]{16}",
                route
            ):

                run_id = route.split("/")[-1]

                directory = (
                    STORAGE / "pipelines" / run_id
                )

                result = {}

                for name in (
                    "pipeline",
                    "benchmark",
                    "regression",
                    "security"
                ):

                    path = directory / (name + ".json")

                    result[name] = (
                        read_json(path)
                        if path.exists() else None
                    )

                if result["pipeline"] is None:
                    raise FileNotFoundError()

            elif re.fullmatch(
                r"/api/jobs/[a-f0-9]{32}",
                route
            ):

                job_id = route.split("/")[-1]

                result = read_json(
                    STORAGE / "jobs" /
                    (job_id + ".json")
                )

                log = (
                    STORAGE / "jobs" /
                    (job_id + ".log")
                )

                if log.exists():

                    with log.open("rb") as handle:

                        handle.seek(0, 2)

                        size = handle.tell()

                        handle.seek(
                            max(0, size - 65536)
                        )

                        result["log"] = (
                            handle.read()
                            .decode(errors="replace")
                        )

                else:
                    result["log"] = ""

            else:

                self.respond(404, {
                    "error": "Endpoint not found"
                })

                return

            self.respond(200, result)

        except FileNotFoundError:

            self.respond(404, {
                "error": "Evidence not found"
            })

        except Exception as error:

            print(
                "[API ERROR]", repr(error),
                flush=True
            )

            self.respond(500, {
                "error": "Evidence retrieval failed"
            })

    def submit_intelligence(self):

        from backend.services.intelligence_jobs import submit

        try:

            if self.headers.get_content_type() != "application/json":

                self.respond(415, {
                    "error": "JSON required"
                })

                return

            if self.headers.get("Transfer-Encoding"):

                raise ValueError("Unsupported transfer encoding")

            size = int(
                self.headers.get("Content-Length", "0")
            )

            if not 0 < size <= 8192:

                self.respond(413, {
                    "error": "Invalid request size"
                })

                return

            self.connection.settimeout(10)

            payload = json.loads(
                self.rfile.read(size)
            )

            self.respond(
                202,
                submit(payload)
            )

        except ValueError:

            self.respond(400, {
                "error": "Invalid intelligence request"
            })

        except RuntimeError:

            self.respond(409, {
                "error": "Intelligence engine busy"
            })

        except Exception:

            self.respond(500, {
                "error": "Unable to submit intelligence job"
            })


    def do_POST(self):

        if not self.valid_request():
            return

        if not self.authorized():

            self.respond(401, {
                "error": "Authorization required"
            })

            return

        route = urlsplit(self.path).path

        if route == "/api/v2/jobs":

            self.submit_intelligence()
            return

        if route != "/api/jobs":

            self.respond(404, {
                "error": "Endpoint not found"
            })

            return

        try:

            if self.headers.get_content_type() != (
                "application/json"
            ):
                raise ValueError(
                    "JSON content required"
                )

            size = int(
                self.headers.get("Content-Length", "0")
            )

            if not 0 < size <= 4096:
                raise ValueError(
                    "Invalid request size"
                )

            data = json.loads(
                self.rfile.read(size)
            )

            if not isinstance(data, dict):
                raise ValueError("Expected JSON object")

            if set(data) - {"action", "run_id"}:
                raise ValueError("Unexpected fields")

            action = data.get("action")
            run_id = data.get("run_id")

            if not isinstance(action, str):
                raise ValueError("Invalid action")

            if action in ("deploy", "verify-release"):

                if not isinstance(run_id, str):
                    raise ValueError("Release ID required")

                if not re.fullmatch(
                    r"[a-f0-9]{16}", run_id
                ):
                    raise ValueError("Invalid release ID")

            elif run_id is not None:
                raise ValueError("Unexpected release ID")

            result = jobs.submit(
                action, run_id
            )

            self.respond(202, result)

        except ValueError as error:

            self.respond(400, {
                "error": str(error)
            })

        except RuntimeError as error:

            self.respond(409, {
                "error": str(error)
            })

        except Exception:

            self.respond(500, {
                "error": "Unable to create job"
            })


def main():

    server = ThreadingHTTPServer(
        ("127.0.0.1", PORT), API
    )

    jobs.recover()

    print(
        "CHRONOS API: http://127.0.0.1:8790",
        flush=True
    )

    server.serve_forever()


if __name__ == "__main__":
    main()
