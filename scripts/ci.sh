#!/usr/bin/env bash

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

IMAGE="chronos-reference:ci"
CONTAINER=""

mkdir -p storage/artifacts
mkdir -p storage/reports

cleanup() {
    if [[ -n "$CONTAINER" ]]; then
        docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
    fi
}

trap cleanup EXIT

echo "=========================================="
echo " CHRONOS / CONTINUOUS INTEGRATION"
echo "=========================================="

echo ""
echo "=== STAGE 01 / SOURCE VALIDATION ==="

python3 -m compileall -q applications tests/unit

echo "[PASS] Source compilation"

echo ""
echo "=== STAGE 02 / CONTAINER BUILD ==="

docker build \
    --no-cache \
    -f infrastructure/docker/reference.Dockerfile \
    -t "$IMAGE" .

IMAGE_ID="$(docker image inspect "$IMAGE" --format '{{.Id}}')"

echo "[PASS] Image built: $IMAGE_ID"

echo ""
echo "=== STAGE 03 / FUNCTIONAL VALIDATION ==="

docker run --rm \
    --network none \
    --tmpfs /tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777 \
    --memory 256m \
    --cpus 1 \
    --pids-limit 64 \
    --read-only \
    --cap-drop ALL \
    --security-opt no-new-privileges:true \
    "$IMAGE" \
    python -m unittest discover -s tests/unit -v

echo "[PASS] Mandatory unit tests"

echo ""
echo "=== STAGE 04 / HTTP INTEGRATION ==="

CONTAINER="$(docker run -d \
    --memory 256m \
    --cpus 1 \
    --pids-limit 64 \
    --read-only \
    --cap-drop ALL \
    --security-opt no-new-privileges:true \
    -p 127.0.0.1::8080 \
    "$IMAGE")"

ADDRESS="$(docker port "$CONTAINER" 8080/tcp | head -n 1)"

export CHRONOS_TEST_URL="http://$ADDRESS"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"

python3 scripts/verify_http.py

docker rm -f "$CONTAINER" >/dev/null
CONTAINER=""

echo "[PASS] HTTP integration"

echo ""
echo "=== STAGE 05 / QUALITY GATE ==="

echo "[PASS] All mandatory validation stages completed"

echo ""
echo "=== STAGE 06 / RELEASE ARTIFACT ==="

ARTIFACT_DIR="$(mktemp -d storage/artifacts/ci-XXXXXXXX)"

docker save "$IMAGE" | gzip -n \
    > "$ARTIFACT_DIR/chronos-reference.tar.gz"

test -s "$ARTIFACT_DIR/chronos-reference.tar.gz"

gzip -t "$ARTIFACT_DIR/chronos-reference.tar.gz"

(
    cd "$ARTIFACT_DIR"

    sha256sum chronos-reference.tar.gz \
        > SHA256SUMS

    sha256sum -c SHA256SUMS
)

export CHRONOS_ARTIFACT_DIR="$ARTIFACT_DIR"
export CHRONOS_IMAGE_ID="$IMAGE_ID"

python3 scripts/create_evidence.py

if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
    printf 'artifact_dir=%s\n' "$ARTIFACT_DIR" >> "$GITHUB_OUTPUT"
fi

echo ""
echo "=== FINAL PIPELINE OUTPUT ==="
echo "Artifact: $ARTIFACT_DIR/chronos-reference.tar.gz"

ls -lh "$ARTIFACT_DIR"

echo ""
echo "=== CHRONOS CI PIPELINE PASSED ==="
