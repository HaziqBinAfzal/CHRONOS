import { useEffect, useState } from "react";

export type View =
  | "intelligence"
  | "operations"
  | "security"
  | "remediation"
  | "releases"
  | "applications";

export const NAV: {
  id: View;
  title: string;
  symbol: string;
  description: string;
}[] = [
  {
    id: "intelligence",
    title: "Intelligence",
    symbol: "◎",
    description: "Investigate your engineering environment."
  },
  {
    id: "operations",
    title: "Operations",
    symbol: "⌘",
    description: "Inspect recorded workflow executions."
  },
  {
    id: "security",
    title: "Security",
    symbol: "⬡",
    description: "Inspect actual security assessments."
  },
  {
    id: "remediation",
    title: "Remediation",
    symbol: "◇",
    description: "Review remediation validation evidence."
  },
  {
    id: "releases",
    title: "Releases",
    symbol: "▱",
    description: "Inspect release governance records."
  },
  {
    id: "applications",
    title: "Applications",
    symbol: "▦",
    description: "Inspect application build and assurance evidence."
  }
];

type Records = {
  workflows: unknown[];
  security: unknown[];
  remediation: unknown[];
  releases: unknown[];
  applications: unknown[];
};

function object(value: unknown): Record<string, unknown> {
  return value && typeof value === "object"
    ? value as Record<string, unknown>
    : {};
}

function display(value: unknown): string {
  return typeof value === "string" ||
    typeof value === "number"
    ? String(value)
    : "Not recorded";
}

function recordStatus(value: unknown) {
  const item = object(value);

  return display(
    item.status ??
    item.overall_status ??
    item.decision ??
    item.verdict
  );
}

function recordId(value: unknown, index: number) {
  const item = object(value);

  return display(
    item.workflow_id ??
    item.scan_id ??
    item.patch_id ??
    item.release_id ??
    item.application_id ??
    item.id ??
    `Record ${index + 1}`
  );
}

export function CommandPalette({
  open,
  close,
  navigate
}: {
  open: boolean;
  close: () => void;
  navigate: (view: View) => void;
}) {
  const [query, setQuery] = useState("");

  const results = NAV.filter(item =>
    `${item.title} ${item.description}`
      .toLowerCase()
      .includes(query.toLowerCase())
  );

  useEffect(() => {
    if (open) setQuery("");
  }, [open]);

  if (!open) return null;

  return (
    <div
      className="command-overlay"
      onClick={close}
    >
      <section
        className="command-panel"
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        onClick={event => event.stopPropagation()}
      >
        <input
          autoFocus
          aria-label="Search commands"
          placeholder="Navigate your workspace..."
          value={query}
          onChange={event => setQuery(event.target.value)}
          onKeyDown={event => {
            if (event.key === "Enter" && results[0]) {
              navigate(results[0].id);
              close();
            }
          }}
        />

        <div className="os-label">WORKSPACES</div>

        {results.map(item => (
          <button
            key={item.id}
            className="command-result"
            onClick={() => {
              navigate(item.id);
              close();
            }}
          >
            <span>{item.symbol}</span>
            {item.title}
            <small>↗</small>
          </button>
        ))}

        {results.length === 0 && (
          <p className="muted">No matching workspace.</p>
        )}
      </section>
    </div>
  );
}

export function Operations({
  view,
  workspace,
  projectName,
  refresh,
  connected
}: {
  view: View;
  workspace: Records | null;
  projectName: string;
  refresh: () => void;
  connected: boolean;
}) {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("all");
  const [selected, setSelected] = useState<unknown>(null);

  const module = NAV.find(item => item.id === view);

  useEffect(() => {
    setSearch("");
    setFilter("all");
    setSelected(null);
  }, [view, projectName]);

  const key = view === "operations"
    ? "workflows"
    : view;

  const records = workspace && key !== "intelligence"
    ? workspace[key] || []
    : [];

  const statuses = Array.from(
    new Set(records.map(recordStatus))
  ).sort();

  const visible = records.filter(record => {
    const matchesQuery = JSON.stringify(record)
      .toLowerCase()
      .includes(search.toLowerCase());

    return matchesQuery &&
      (filter === "all" ||
       recordStatus(record) === filter);
  });

  function exportRecords() {
    const blob = new Blob(
      [JSON.stringify({
        project: projectName,
        workspace: view,
        exported_at: new Date().toISOString(),
        records: visible
      }, null, 2)],
      { type: "application/json" }
    );

    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");

    link.href = url;
    link.download = `${projectName}-${view}.json`;

    document.body.appendChild(link);
    link.click();
    link.remove();

    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <section className="os-workspace">
      <div className="os-label">
        {projectName} / ENGINEERING SYSTEMS
      </div>

      <div className="os-heading">
        <div>
          <h1>{module?.title}<span>.</span></h1>
          <p>{module?.description}</p>
        </div>

        <button
          className="os-button"
          onClick={refresh}
        >
          ↻ Refresh
        </button>
      </div>

      <div className="os-metrics">
        <div>
          <span>RECORDED RESULTS</span>
          <strong>{workspace ? records.length : "—"}</strong>
        </div>

        <div>
          <span>FILTERED RESULTS</span>
          <strong>{workspace ? visible.length : "—"}</strong>
        </div>

        <div>
          <span>OBSERVED STATUSES</span>
          <strong>{workspace ? statuses.length : "—"}</strong>
        </div>
      </div>

      <div className="os-label">
        HISTORICAL EVIDENCE · NOT LIVE TELEMETRY
      </div>

      <div className="os-toolbar">
        <input
          aria-label="Search records"
          placeholder="Search engineering records..."
          value={search}
          onChange={event => setSearch(event.target.value)}
        />

        <select
          aria-label="Filter record status"
          value={filter}
          onChange={event => setFilter(event.target.value)}
        >
          <option value="all">All statuses</option>

          {statuses.map(status => (
            <option key={status} value={status}>
              {status}
            </option>
          ))}
        </select>

        <button
          className="os-button"
          disabled={!workspace}
          onClick={exportRecords}
        >
          ↓ Export JSON
        </button>
      </div>

      <div className="os-record-list">
        {!workspace ? (
          <div className="os-empty">
            {connected
              ? "Loading repository evidence..."
              : "Repository evidence unavailable."}
          </div>
        ) : visible.length === 0 ? (
          <div className="os-empty">
            No matching engineering records.
          </div>
        ) : visible.map((record, index) => {
          const item = object(record);
          const status = recordStatus(record);

          return (
            <button
              key={`${recordId(record, index)}-${index}`}
              className="os-record"
              onClick={() => setSelected(record)}
            >
              <span className="os-record-symbol">
                {module?.symbol}
              </span>

              <div className="os-record-title">
                <strong>{recordId(record, index)}</strong>
                <small>
                  {display(
                    item.created_at ??
                    item.finished_at ??
                    item.updated_at
                  )}
                </small>
              </div>

              <span className="os-record-status">
                {status}
              </span>

              <span>↗</span>
            </button>
          );
        })}
      </div>

      {selected !== null && (
        <section className="os-inspector">
          <div className="os-heading">
            <strong>Engineering evidence</strong>

            <button
              className="os-button"
              onClick={() => setSelected(null)}
            >
              Close
            </button>
          </div>

          <pre>{JSON.stringify(selected, null, 2)}</pre>
        </section>
      )}
    </section>
  );
}
