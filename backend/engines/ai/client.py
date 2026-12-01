"""Local structured inference. No shell or deployment access."""

import json
import time

from urllib.request import Request, urlopen


BASE = "http://127.0.0.1:11434"
MODEL = "qwen3.5:4b"


def infer(system, prompt, schema):

    payload = {
        "model": MODEL,
        "stream": False,
        "think": False,
        "format": schema,
        "keep_alive": "5m",
        "messages": [
            {
                "role": "system",
                "content": system
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        "options": {
            "temperature": 0,
            "num_ctx": 8192,
            "num_predict": 1536
        }
    }

    started = time.perf_counter()

    request = Request(
        BASE + "/api/chat",
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json"
        }
    )

    with urlopen(request, timeout=300) as response:

        result = json.loads(response.read())

    if result.get("done_reason") == "length":
        raise ValueError("AI response truncated")

    answer = json.loads(
        result["message"]["content"]
    )

    duration = result.get("eval_duration", 0)

    return {
        "model": MODEL,
        "answer": answer,
        "elapsed_seconds": round(
            time.perf_counter() - started, 3
        ),
        "tokens_per_second": round(
            result.get("eval_count", 0)
            / (duration / 1e9), 2
        ) if duration else 0
    }
