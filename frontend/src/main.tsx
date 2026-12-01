import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "./intelligence.css";
import "./obsidian.css";
import { NAV, Operations, CommandPalette } from "./Operations";
import type { View } from "./Operations";

const PROJECTS = [
  { id: "98dcc8bfc8c7c70d", name: "CHRONOS" },
  { id: "ffe1918aba652502", name: "STRATUM" },
];

type Evidence = {
  path: string;
  symbol?: string;
  start_line: number;
  end_line: number;
  source?: string;
};

type Investigation = {
  question: string;
  answer: { answer: string; status: string };
  citations: Array<Evidence & { id: string }>;
  evidence: Record<string, Evidence>;
  model: string;
  elapsed_seconds: number;
  tokens_per_second: number;
  indexed_at: string;
  limitations: string[];
};

type Message = {
  id: string;
  question: string;
  result?: Investigation;
  error?: string;
};

type Workspace = {
  project_id: string;
  workflows: unknown[];
  security: unknown[];
  remediation: unknown[];
  releases: unknown[];
  applications: unknown[];
};

async function api(path: string, options?: RequestInit) {
  const response = await fetch(path, {
    ...options,
    signal: AbortSignal.timeout(30000),
    headers: {
      Accept: "application/json",
      ...options?.headers,
    },
  });

  const data = await response.json();

  if (!response.ok) {
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : typeof data.error === "string"
          ? data.error
          : `Request failed (${response.status})`
    );
  }

  return data;
}

function Core({ active }: { active: boolean }) {
  return (
    <div className={`core ${active ? "active" : ""}`}>
      <div className="core-halo" />
      <div className="orbit orbit-one" />
      <div className="orbit orbit-two" />
      <div className="orbit orbit-three" />
      <div className="core-center">
        <svg viewBox="0 0 60 60" fill="none">
          <path d="M30 7 51 19v22L30 53 9 41V19Z" />
          <path d="M30 7v23L9 41M30 30l21 11M9 19l21 11 21-11" />
        </svg>
      </div>
    </div>
  );
}

function App() {
  const [project, setProject] = useState(PROJECTS[0].id);
  const [view, setView] = useState<View>("intelligence");
  const [commandOpen, setCommandOpen] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    const listener = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) &&
          event.key.toLowerCase() === "k") {
        event.preventDefault();
        setCommandOpen(value => !value);
      }

      if (event.key === "Escape") {
        setCommandOpen(false);
      }
    };

    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, []);
  const [question, setQuestion] = useState("");
  const [history, setHistory] = useState<Record<string, Message[]>>({});
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [connection, setConnection] = useState("Connecting");
  const [busy, setBusy] = useState(false);
  const [phase, setPhase] = useState("");
  const [drawer, setDrawer] = useState<Evidence | null>(null);
  const [showEvidence, setShowEvidence] = useState(false);
  const [error, setError] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const inFlight = useRef(false);

  const messages = history[project] || [];
  const projectName =
    PROJECTS.find(p => p.id === project)?.name || "";

  useEffect(() => {
    let cancelled = false;

    setWorkspace(null);
    setConnection("Connecting");
    setError("");

    api(`/api/v2/workspace?project_id=${project}`)
      .then(data => {
        if (cancelled) return;

        if (data.project_id !== project) {
          throw new Error("Workspace context mismatch");
        }

        setWorkspace(data);
        setConnection("Connected");
      })
      .catch(e => {
        if (cancelled) return;
        setConnection("Unavailable");
        setError(String(e.message));
      });

    return () => { cancelled = true; };
  }, [project, refreshKey]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [history, phase]);

  function updateMessage(
    projectId: string,
    messageId: string,
    patch: Partial<Message>
  ) {
    setHistory(previous => ({
      ...previous,
      [projectId]: (previous[projectId] || []).map(message =>
        message.id === messageId
          ? { ...message, ...patch }
          : message
      ),
    }));
  }

  async function investigate(value: string) {
    const text = value.trim();

    if (
      !text ||
      text.length > 1000 ||
      inFlight.current ||
      connection !== "Connected"
    ) return;

    inFlight.current = true;

    const context = project;
    const messageId = crypto.randomUUID();

    setQuestion("");
    setError("");
    setBusy(true);
    setPhase("Submitting investigation");

    setHistory(previous => ({
      ...previous,
      [context]: [
        ...(previous[context] || []),
        { id: messageId, question: text },
      ],
    }));

    try {
      const job = await api("/api/v2/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action: "ask",
          project_id: context,
          question: text,
        }),
      });

      if (!/^[a-f0-9]{32}$/.test(job.job_id)) {
        throw new Error("Invalid job identifier");
      }

      const deadline = Date.now() + 300000;

      while (Date.now() < deadline) {
        const record = await api(
          `/api/v2/jobs/${job.job_id}`
        );

        if (
          record.project_id !== context ||
          record.deployment_authorized !== false
        ) {
          throw new Error("Unexpected execution context");
        }

        setPhase(
          record.message || `Job ${record.status}`
        );

        if (record.status === "failed") {
          throw new Error(
            record.message || "Investigation failed"
          );
        }

        if (record.status === "completed") {
          const result = record.result?.data;

          if (
            !result ||
            result.project_id !== context ||
            typeof result.answer?.answer !== "string"
          ) {
            throw new Error("Invalid investigation response");
          }

          updateMessage(context, messageId, { result });
          return;
        }

        await new Promise(resolve =>
          setTimeout(resolve, 1200)
        );
      }

      throw new Error(
        "Polling timed out. The backend job may still be running."
      );

    } catch (e) {
      updateMessage(context, messageId, {
        error: e instanceof Error
          ? e.message
          : "Investigation failed",
      });

    } finally {
      setBusy(false);
      setPhase("");
      inFlight.current = false;
    }
  }

  const suggestions = [
    "Explain the architecture of this repository.",
    "Identify important security boundaries.",
    "Explain how this project validates software releases.",
  ];

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark">◇</span>
          <span>CHRONOS <small>OS</small></span>
        </div>

        <div className="eyebrow sidebar-label">
          ENGINEERING INTELLIGENCE
        </div>

        <button
          className="new-session"
          disabled={busy}
          onClick={() => {
            setView("intelligence");
            setHistory(previous => ({
              ...previous, [project]: [],
            }));
            setDrawer(null);
          }}
        >
          <span>＋</span> New session
        </button>

        <div className="eyebrow sidebar-label">
          REPOSITORIES
        </div>

        {PROJECTS.map(p => (
          <button
            key={p.id}
            disabled={busy}
            className={`repository ${project === p.id ? "selected" : ""}`}
            onClick={() => {
              setProject(p.id);
              setDrawer(null);
            }}
          >
            <span className="repo-icon">◈</span>
            {p.name}
            {project === p.id && (
              <span className="selection-dot" />
            )}
          </button>
        ))}

        <div className="eyebrow sidebar-label os-navigation-label">
          ENGINEERING SYSTEMS
        </div>

        <nav className="os-navigation">
          {NAV.map(item => (
            <button
              key={item.id}
              className={`os-nav ${view === item.id ? "active" : ""}`}
              aria-current={view === item.id ? "page" : undefined}
              onClick={() => {
                setView(item.id);
                setDrawer(null);
              }}
            >
              <span>{item.symbol}</span>
              {item.title}
            </button>
          ))}
        </nav>

        <div className="sidebar-footer">
          <span className={`status-dot ${connection === "Connected" ? "online" : ""}`} />
          <div>
            <strong>{connection}</strong>
            <small>Local intelligence engine</small>
          </div>
        </div>
      </aside>

      <CommandPalette
        open={commandOpen}
        close={() => setCommandOpen(false)}
        navigate={setView}
      />

      <main className="main">
        <header className="topbar">
          <div>
            <span className="muted">Workspace</span>
            <span className="slash"> / </span>
            <strong>{projectName}</strong>
          </div>

          <button
            className="text-button"
            aria-label="Open command palette"
            onClick={() => setCommandOpen(true)}
          >
            Command ⌘ K
          </button>
        </header>

        {view === "intelligence" && (
          <button
            className="os-evidence-toggle"
            onClick={() => setShowEvidence(v => !v)}
          >
            Engineering records {showEvidence ? "−" : "+"}
          </button>
        )}

        {view !== "intelligence" && (
          <Operations
            key={`${project}-${view}`}
            view={view}
            workspace={workspace}
            projectName={projectName}
            refresh={() => setRefreshKey(v => v + 1)}
            connected={connection === "Connected"}
          />
        )}

        {view === "intelligence" && showEvidence && (
          <section className="records">
            <div className="eyebrow">
              RECORDED ENGINEERING EVIDENCE
            </div>

            {workspace ? (
              <div className="record-grid">
                {[
                  ["Workflows", workspace.workflows],
                  ["Security", workspace.security],
                  ["Remediation", workspace.remediation],
                  ["Releases", workspace.releases],
                  ["Applications", workspace.applications],
                ].map(([label, records]) => (
                  <details key={String(label)}>
                    <summary>
                      {String(label)}
                      <strong>
                        {Array.isArray(records) ? records.length : "—"}
                      </strong>
                    </summary>
                    <pre>{JSON.stringify(records, null, 2)}</pre>
                  </details>
                ))}
              </div>
            ) : (
              <p>Workspace records unavailable.</p>
            )}
            <small>Historical records, not live health metrics.</small>
          </section>
        )}

        <div className="conversation" hidden={view !== "intelligence"}>
          {messages.length === 0 ? (
            <section className="welcome">
              <Core active={busy} />

              <div className="eyebrow">
                PRIVATE · LOCAL · EVIDENCE-GROUNDED
              </div>

              <h1>Build beyond<br /><em>limits.</em></h1>

              <p>
                Your code. Your infrastructure. Your intelligence.
              </p>

              <div className="suggestions">
                {suggestions.map((item, index) => (
                  <button
                    key={item}
                    disabled={busy || connection !== "Connected"}
                    onClick={() => investigate(item)}
                  >
                    <span className="suggestion-number">
                      0{index + 1}
                    </span>
                    <span>{item}</span>
                    <span>↗</span>
                  </button>
                ))}
              </div>
            </section>
          ) : (
            <section className="messages">
              {messages.map(message => (
                <article key={message.id}>
                  <div className="user-message">
                    {message.question}
                  </div>

                  <div className="assistant-message">
                    <div className="answer-heading">
                      <span className="brand-mark">◇</span>
                      CHRONOS
                    </div>

                    {message.error ? (
                      <p className="error">{message.error}</p>
                    ) : message.result ? (
                      <>
                        <p className="answer">
                          {message.result.answer.answer}
                        </p>

                        <div className="citations">
                          {(message.result.citations || []).map(citation => (
                            <button
                              key={citation.id}
                              onClick={() =>
                                setDrawer(
                                  message.result?.evidence?.[citation.id]
                                  || citation
                                )
                              }
                            >
                              <span>{citation.id}</span>
                              {citation.path.split("/").pop()}
                              <small>
                                L{citation.start_line}–{citation.end_line}
                              </small>
                            </button>
                          ))}
                        </div>

                        <div className="answer-meta">
                          {message.result.model}
                          {" · "}
                          {message.result.elapsed_seconds?.toFixed(2)}s
                          {" · "}
                          {message.result.citations?.length || 0} citations
                        </div>

                        <details className="limitations">
                          <summary>
                            Evidence limitations
                          </summary>
                          <p>
                            Indexed: {message.result.indexed_at}
                          </p>
                          {(message.result.limitations || []).map(item => (
                            <p key={item}>{item}</p>
                          ))}
                        </details>
                      </>
                    ) : (
                      <div className="thinking" role="status">
                        <span className="pulse" />
                        {phase || "Awaiting result"}
                      </div>
                    )}
                  </div>
                </article>
              ))}
              <div ref={bottom} />
            </section>
          )}
        </div>

        <footer className="composer-area" hidden={view !== "intelligence"}>
          {error && <p className="error">{error}</p>}

          <form
            className="composer"
            onSubmit={e => {
              e.preventDefault();
              investigate(question);
            }}
          >
            <textarea
              aria-label="Engineering question"
              placeholder={`Ask about ${projectName}...`}
              value={question}
              maxLength={1000}
              rows={2}
              onChange={e => setQuestion(e.target.value)}
              onKeyDown={e => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  investigate(question);
                }
              }}
            />

            <div className="composer-tools">
              <span className="context-label">
                ◈ {projectName}
              </span>

              <span className="composer-note">
                Evidence-grounded investigation
              </span>

              <button
                type="submit"
                className="send"
                aria-label="Send investigation"
                disabled={
                  busy ||
                  !question.trim() ||
                  connection !== "Connected"
                }
              >
                {busy ? "···" : "↑"}
              </button>
            </div>
          </form>

          <div className="disclaimer">
            Local AI · Independent queries · Human review required
          </div>
        </footer>
      </main>

      {view === "intelligence" && drawer && (
        <aside className="source-drawer">
          <div className="drawer-heading">
            <span className="eyebrow">SOURCE EVIDENCE</span>
            <button
              className="text-button"
              aria-label="Close source evidence"
              onClick={() => setDrawer(null)}
            >×</button>
          </div>
          <h3>{drawer.path}</h3>
          <p className="muted">
            Lines {drawer.start_line}–{drawer.end_line}
          </p>
          <pre>
            {drawer.source || "Source excerpt unavailable."}
          </pre>
        </aside>
      )}
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
