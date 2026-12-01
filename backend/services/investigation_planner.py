"""Deterministic, evidence-aware investigation planning."""

GENERAL_INTENTS = {
    "",
    "check",
    "check it",
    "analyze",
    "analyze it",
    "review",
    "review it",
    "investigate",
    "audit",
    "audit it"
}

SPECIALISTS = {
    "architecture": (
        "Identify application entry points, major components, "
        "data flow, interfaces, trust boundaries and architectural "
        "dependencies. Cite concrete implementation evidence."
    ),
    "security": (
        "Examine authentication, authorization, input validation, "
        "unsafe deserialization, secret handling and trust boundaries. "
        "Distinguish potential weaknesses from confirmed exploits."
    ),
    "quality": (
        "Identify concrete reliability weaknesses, error handling "
        "problems, maintainability risks and missing validation. "
        "Recommend specific source-level improvements."
    ),
    "dependencies": (
        "Examine dependency manifests, version constraints, "
        "build configuration and reproducibility. Do not invent "
        "dependency vulnerabilities."
    ),
    "performance": (
        "Identify potential source-level performance bottlenecks, "
        "resource usage risks and suitable benchmark workloads. "
        "Do not claim measured performance without measurements."
    ),
    "release": (
        "Examine testing, build reproducibility, deployment controls, "
        "release configuration and missing readiness evidence. "
        "Do not authorize deployment."
    )
}


def plan(question, technologies=None):

    question = str(question or "").strip()
    normalized = question.lower().rstrip(".!?")

    technologies = sorted(set(
        str(item) for item in (technologies or [])
    ))

    selected = []

    keywords = {
        "architecture": [
            "architecture", "structure", "component", "design"
        ],
        "security": [
            "security", "vulnerability", "risk", "authentication"
        ],
        "quality": [
            "quality", "bug", "weakness", "improve", "reliability"
        ],
        "dependencies": [
            "dependency", "dependencies", "package", "version"
        ],
        "performance": [
            "performance", "speed", "latency", "memory", "slow"
        ],
        "release": [
            "release", "deployment", "production", "readiness"
        ]
    }

    comprehensive = (
        normalized in GENERAL_INTENTS
        or any(term in normalized for term in (
            "entire", "comprehensive", "full audit", "everything"
        ))
    )

    if comprehensive:

        selected = list(SPECIALISTS)

    else:

        selected = [
            name
            for name, terms in keywords.items()
            if any(term in normalized for term in terms)
        ]

        if not selected:
            selected = ["architecture"]

    tasks = []

    for name in selected:

        prompt = SPECIALISTS[name]

        if technologies:
            prompt += (
                "\nDiscovered technologies: "
                + ", ".join(technologies)[:200]
            )

        if question:
            prompt += (
                "\nUser request: " + question[:300]
            )

        tasks.append({
            "specialist": name,
            "question": prompt[:1000],
            "mode": "source-analysis",
            "execution_authorized": False
        })

    return {
        "schema_version": 1,
        "intent": (
            "comprehensive"
            if comprehensive
            else "focused"
        ),
        "technologies": technologies,
        "tasks": tasks,
        "deployment_authorized": False
    }
