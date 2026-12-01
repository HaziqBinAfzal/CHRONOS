# CHRONOS

### Evidence-grounded DevOps and engineering intelligence.

CHRONOS is a local-first engineering intelligence platform
combining repository analysis, local AI reasoning, DevSecOps,
performance engineering, controlled remediation and release
governance within a unified conversational workspace.

## Architecture

```mermaid
flowchart TD
    A[Repository] --> B[Source Ingestion]
    B --> C[Fingerprint and Semantic Index]
    C --> D[Engineering Investigation]
    D --> E[Security Engines]
    D --> F[Software Validation]
    D --> G[Specialist Intelligence]
    E --> H[Evidence Synthesis]
    F --> H
    G --> H
    H --> I[Central Intelligence]
    I --> J[Factual Assurance]
    J --> K[Conversational Workspace]
    L[Performance Evidence] --> K
    M[Remediation Evidence] --> K
    N[Artifact Provenance] --> K
    K --> O[Persistent Conversation Memory]
```

## Capabilities

- Autonomous supported GitHub repository ingestion.
- Source fingerprint verification and semantic indexing.
- Six specialist engineering investigation capabilities.
- Central AI synthesis with evidence references.
- Deterministic evidence-first answers and fallback.
- Gitleaks, Semgrep and Trivy security assessments.
- Software bills of materials and dependency intelligence.
- Approval-controlled isolated software validation.
- Supported dependency remediation candidates.
- Reference application performance qualification.
- Historical artifact provenance and release governance.
- Finding-specific conversational memory.
- Persistent investigation and browser session recovery.

## Technology stack

Python, JavaScript, SQLite, Git, Docker, Ollama,
Gitleaks, Semgrep, Trivy and Playwright.

## Local workspace

The existing provisioned development environment can be operated
using:

```bash
./chronos restart
./chronos services
```

Open:

http://localhost:8791/intelligence/index.html

A clean installation requires provisioning the local dependencies,
scanner images, vulnerability databases, AI models and frontend
assets. Clean-machine installation is not yet independently verified.

## Local verification

```bash
python3 -m unittest discover -s tests/unit -q
node --check frontend/public/intelligence/app.js
```

Historical development acceptance includes:

| Verification | Recorded result |
|---|---|
| Backend unit tests | 49/49 |
| Consolidated engineering checks | 29/29 |
| Linked conversation acceptance | 4/4 |
| Backend conversation recovery | 4/4 |
| Historical artifact provenance | 2 artifacts |
| Recovered benchmark measurements | 200 |
| Final browser acceptance | Passed |

## Governance

AI recommendations do not authorize deployments.

Candidate patches are isolated from the original source.
Historical evidence is distinguished from current-source
qualification. Human review remains required.

## Limitations

CHRONOS is an engineering prototype, not a production-certified
platform.

Performance and remediation execution are limited to supported
adapters. Historical benchmark decisions remain blocked where
regression policies are not satisfied.

Full application compatibility, unrestricted semantic conversation
memory, general-purpose automated patching and clean-machine
installation are not fully established.

Local engineering records are unsigned.

## Privacy

Local investigation records, imported repositories, credentials,
databases, runtime logs and generated evidence are excluded from Git.
