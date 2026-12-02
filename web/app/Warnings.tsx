"use client";
import { useEffect, useState } from "react";
import { ChevronDown } from "lucide-react";

export const WARN_KEY = "jobassist.warnExpanded";
type W = { id: string; severity: "high" | "medium" | "low"; title: string; detail: string; source: string };

function loadOpen(): string[] {
  try { const v = JSON.parse(localStorage.getItem(WARN_KEY) || "[]"); return Array.isArray(v) ? v.map(String) : []; } catch { return []; }
}

export function WarningsTab({ jobId }: { jobId: string }) {
  const [list, setList] = useState<W[] | null>(null);
  const [method, setMethod] = useState("");
  const [open, setOpen] = useState<string[]>([]);
  const [ready, setReady] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => { setOpen(loadOpen()); setReady(true); }, []);
  useEffect(() => { if (ready) localStorage.setItem(WARN_KEY, JSON.stringify(open)); }, [open, ready]);
  useEffect(() => {
    let live = true;
    setList(null); setErr("");
    fetch(`/api/warnings/${encodeURIComponent(jobId)}`, { cache: "no-store" })
      .then(r => r.ok ? r.json() : Promise.reject(new Error(r.statusText)))
      .then(d => { if (live) { setList(d.warnings || []); setMethod(d.method || ""); } })
      .catch(e => { if (live) setErr(e.message || "Could not load warnings."); });
    return () => { live = false; };
  }, [jobId]);

  const key = (w: W) => `${jobId}::${w.id}`;
  const toggle = (w: W) => setOpen(p => p.includes(key(w)) ? p.filter(x => x !== key(w)) : [...p, key(w)]);

  if (err) return <div className="small muted" role="alert" data-testid="tab-panel-warnings">{err}</div>;
  if (!list) return <div className="small muted" data-testid="tab-panel-warnings">Loading warnings…</div>;
  return (
    <div data-testid="tab-panel-warnings" className="warns">
      <div className="bar-row" style={{ marginBottom: 4 }}>
        <h3 className="text-sm font-medium m-0">Friction warnings</h3>
        <span className="tl-count" data-testid="warn-count">{list.length} {list.length === 1 ? "warning" : "warnings"}</span>
      </div>
      {!list.length && <div className="small muted tl-empty" data-testid="warn-empty">No friction warnings for this job. Nothing in its stored score, pay, or posting data needs a flag.</div>}
      {list.map(w => {
        const isOpen = open.includes(key(w));
        return (
          <div key={w.id} className={`warn-card sev-${w.severity}`} data-testid="warn-card" data-severity={w.severity}>
            <button type="button" className="warn-head" aria-expanded={isOpen} aria-controls={`warn-${w.id}`} onClick={() => toggle(w)} data-testid="warn-toggle">
              <span className={`sev-badge ${w.severity}`} data-testid="sev-badge">{w.severity}</span>
              <span className="warn-title">{w.title}</span>
              <ChevronDown size={16} className={`warn-chev ${isOpen ? "open" : ""}`} aria-hidden />
            </button>
            {isOpen && (
              <div className="warn-body" id={`warn-${w.id}`} data-testid="warn-body">
                <div className="small">{w.detail}</div>
                <div className="small muted">Source: {w.source}</div>
              </div>
            )}
          </div>
        );
      })}
      {!!method && <div className="small muted" style={{ marginTop: 8 }}>Severity method: {method}</div>}
    </div>
  );
}
