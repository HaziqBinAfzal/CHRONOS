"""Read-only local infrastructure telemetry."""

import argparse
import datetime
import fcntl
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

TARGET = (
    ROOT / "frontend/dist/chronos-v3/telemetry.json"
)

STORAGE = ROOT / "storage/telemetry"


def command(args, timeout=3):
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=True
        )

        return result.stdout.strip()

    except (
        OSError,
        subprocess.SubprocessError
    ):
        return None


def cpu_ticks():
    with open("/proc/stat") as source:
        values = list(
            map(int, source.readline().split()[1:9])
        )

    return (
        sum(values),
        values[3] + values[4]
    )


def cpu_usage():
    total_a, idle_a = cpu_ticks()

    time.sleep(0.25)

    total_b, idle_b = cpu_ticks()

    total = total_b - total_a
    idle = idle_b - idle_a

    if total <= 0:
        return None

    return round(
        max(0, min(100, 100 * (1 - idle / total))),
        2
    )


def memory():
    fields = {}

    with open("/proc/meminfo") as source:
        for line in source:
            name, value = line.split(":", 1)

            fields[name] = int(
                value.strip().split()[0]
            )

    total = fields["MemTotal"] * 1024

    available = (
        fields["MemAvailable"] * 1024
    )

    used = total - available

    return {
        "used_bytes": used,
        "total_bytes": total,
        "percent": round(used / total * 100, 2)
    }


def number(value):
    try:
        result = float(value)

        if not (float("-inf") < result < float("inf")):
            return None

        return result

    except (ValueError, TypeError):
        return None


def gpu():
    output = command([
        "nvidia-smi",
        "--query-gpu=index,name,utilization.gpu,"
        "memory.used,memory.total,temperature.gpu",
        "--format=csv,noheader,nounits"
    ])

    if output is None:
        return None

    devices = []

    for line in output.splitlines():
        values = [
            v.strip() for v in line.split(",")
        ]

        if len(values) != 6:
            continue

        index, name, usage, used, total, temp = values

        devices.append({
            "index": index,
            "name": name,
            "utilization_percent": number(usage),
            "memory_used_mib": number(used),
            "memory_total_mib": number(total),
            "temperature_c": number(temp)
        })

    return devices


def containers():
    output = command([
        "docker", "ps", "-a",
        "--format", "{{json .}}"
    ])

    if output is None:
        return None

    records = []

    try:
        for line in output.splitlines()[:200]:
            item = json.loads(line)

            records.append({
                "name": item.get("Names"),
                "image": item.get("Image"),
                "state": item.get("State"),
                "status": item.get("Status")
            })

    except (ValueError, TypeError):
        return None

    return records


def services():
    records = []

    for name, port in (
        ("Backend", 8790),
        ("Gateway", 8780),
        ("Frontend", 8791),
        ("Ollama", 11434)
    ):
        try:
            with socket.create_connection(
                ("127.0.0.1", port),
                timeout=0.4
            ):
                reachable = True

        except OSError:
            reachable = False

        records.append({
            "name": name,
            "port": port,
            "tcp_reachable": reachable
        })

    return records


def collect():
    disk = shutil.disk_usage(ROOT)

    result = {
        "schema_version": 1,
        "scope": "WSL Linux host",
        "cpu_percent": cpu_usage(),
        "logical_cpus": os.cpu_count(),
        "memory": memory(),
        "gpu": gpu(),
        "docker": containers(),
        "services": services(),
        "disk": {
            "total_bytes": disk.total,
            "used_bytes": disk.used,
            "percent": round(
                disk.used / disk.total * 100, 2
            )
        }
    }

    result["sampled_at"] = (
        datetime.datetime.now(
            datetime.timezone.utc
        ).isoformat()
    )

    return result


def publish(record):
    if not TARGET.parent.is_dir():
        raise RuntimeError(
            "V3 distribution directory missing"
        )

    fd, name = tempfile.mkstemp(
        prefix=".telemetry-",
        dir=TARGET.parent
    )

    try:
        with os.fdopen(fd, "w") as output:
            json.dump(
                record, output,
                allow_nan=False
            )

        os.replace(name, TARGET)

    finally:
        if os.path.exists(name):
            os.unlink(name)


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--once", action="store_true"
    )

    args = parser.parse_args()

    STORAGE.mkdir(parents=True, exist_ok=True)

    with open(STORAGE / "collector.lock", "a") as lock:
        try:
            fcntl.flock(
                lock,
                fcntl.LOCK_EX | fcntl.LOCK_NB
            )

        except BlockingIOError:
            raise SystemExit(
                "Telemetry collector already running"
            )

        while True:
            try:
                sample = collect()
                publish(sample)

                if args.once:
                    print(
                        json.dumps(sample, indent=2)
                    )
                    return

            except Exception as error:
                if args.once:
                    raise

                print(
                    "Collection failed:",
                    type(error).__name__,
                    flush=True
                )

            time.sleep(3)


if __name__ == "__main__":
    main()
