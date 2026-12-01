import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:11434"

ROOT = Path(__file__).resolve().parents[1]

MODELS = [
    "qwen3.5:4b",
    "qwen3.5:9b"
]


def request(route, payload=None, timeout=300):

    data = (
        json.dumps(payload).encode()
        if payload is not None
        else None
    )

    req = Request(
        BASE + route,
        data=data,
        headers={"Content-Type": "application/json"}
    )

    with urlopen(req, timeout=timeout) as response:
        return json.loads(response.read())


def gpu_residency(model):

    models = request("/api/ps").get("models", [])

    for item in models:

        if item.get("name") == model or item.get("model") == model:

            total = item.get("size", 0)
            gpu = item.get("size_vram", 0)

            return {
                "loaded_bytes": total,
                "gpu_bytes": gpu,
                "gpu_residency_pct": round(
                    gpu / total * 100, 2
                ) if total else 0
            }

    return {
        "loaded_bytes": 0,
        "gpu_bytes": 0,
        "gpu_residency_pct": 0
    }


SCHEMA = {
    "type": "object",
    "properties": {
        "decision": {
            "type": "string",
            "enum": ["approve", "block", "review"]
        },
        "root_cause": {"type": "string"},
        "evidence_ids": {
            "type": "array",
            "items": {"type": "string"}
        },
        "recommendation": {"type": "string"}
    },
    "required": [
        "decision",
        "root_cause",
        "evidence_ids",
        "recommendation"
    ],
    "additionalProperties": False
}


PROMPT = """
You are a software release engineering analyst.

Analyze only the following synthetic test evidence.

E1: All 49 functional tests passed.
E2: Baseline median latency was 2.0 ms.
E3: Candidate median latency is 14.0 ms.
E4: Release policy permits at most 25 percent
    median latency increase.
E5: Commit inspection found an unnecessary CPU loop
    introduced in the transaction processing function.

Return a JSON object containing:

- decision
- root_cause
- evidence_ids
- recommendation

Cite only evidence identifiers provided above.
Do not invent facts.
Keep the answer concise.
"""


def evaluate(model):

    print("\n=== EVALUATING", model, "===", flush=True)

    started = time.perf_counter()

    result = request("/api/chat", {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": PROMPT
            }
        ],
        "stream": False,
        "think": False,
        "format": SCHEMA,
        "keep_alive": "2m",
        "options": {
            "temperature": 0,
            "num_ctx": 4096,
            "num_predict": 512
        }
    })

    elapsed = time.perf_counter() - started

    content = result["message"]["content"]

    answer = json.loads(content)

    evidence = answer.get("evidence_ids", [])

    checks = {
        "correct_release_decision":
            answer.get("decision") == "block",

        "valid_evidence_ids":
            bool(evidence) and set(evidence).issubset(
                {"E1", "E2", "E3", "E4", "E5"}
            ),

        "regression_evidence":
            {"E2", "E3", "E4"}.issubset(set(evidence)),

        "root_cause_evidence":
            "E5" in evidence,

        "root_cause_present":
            bool(answer.get("root_cause", "").strip()),

        "recommendation_present":
            bool(answer.get("recommendation", "").strip())
    }

    duration = result.get("eval_duration", 0)

    speed = (
        result.get("eval_count", 0)
        / (duration / 1e9)
        if duration else 0
    )

    report = {
        "model": model,
        "elapsed_seconds": round(elapsed, 3),
        "tokens_per_second": round(speed, 2),
        "generated_tokens": result.get("eval_count", 0),
        "gpu": gpu_residency(model),
        "checks": checks,
        "passed_checks": sum(checks.values()),
        "total_checks": len(checks),
        "answer": answer
    }

    print(json.dumps(report, indent=2))

    return report


available = {
    item["name"]
    for item in request("/api/tags")["models"]
}

initially_loaded = {
    item["name"]
    for item in request("/api/ps").get("models", [])
}

results = []

for model in MODELS:

    if model not in available:
        print("[SKIP] Model unavailable:", model)
        continue

    try:
        results.append(evaluate(model))

    except Exception as error:
        results.append({
            "model": model,
            "error": str(error)
        })
        print("[ERROR]", model, error)

    finally:
        if model not in initially_loaded:
            try:
                request("/api/generate", {
                    "model": model,
                    "keep_alive": 0
                })
            except Exception:
                pass


report = {
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "scenario": "synthetic software regression",
    "results": results
}

output = ROOT / "storage/ai/model-evaluation.json"

output.write_text(
    json.dumps(report, indent=2)
)

print("\n=== MODEL EVALUATION SUMMARY ===")

for result in results:

    if "error" in result:
        print(result["model"], "FAILED")
        continue

    print(
        result["model"],
        "| Evidence checks:",
        str(result["passed_checks"]) + "/" +
        str(result["total_checks"]),
        "| Tokens/sec:",
        result["tokens_per_second"],
        "| GPU residency:",
        str(result["gpu"]["gpu_residency_pct"]) + "%"
    )

print("\nEvidence saved:", output)

if not any(
    item.get("passed_checks") == item.get("total_checks")
    and "passed_checks" in item
    for item in results
):
    raise SystemExit(
        "No model passed all defined checks"
    )
