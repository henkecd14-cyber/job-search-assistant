"use client";
import { useEffect, useRef, useState } from "react";
import { Download, RotateCcw } from "lucide-react";
import { Fold } from "./Fold";

export const TL_KEY = "jobassist.timeline";
type Filters = { q: string; start: string; end: string; groups: string[] };
const EMPTY: Filters = { q: "", start: "", end: "", groups: [] };
type Ev = { id: string; month: string; skill: string; skills: string[]; groups: string[]; text: string; source: string; kind: string; job_match?: string[]; context?: string };
type Month = { month: string; label: string; events: Ev[] };
type Data = {
  months: Month[]; count: number; total: number; groups: string[]; group_counts: Record<string, number>; skipped: string[]; method: string;
  evidence: null | { rows: { skill: string; status: string; count: number }[]; covered: number; required: number; method: string };
};

function loadFilters(): Filters {
  try {
    const v = JSON.parse(localStorage.getItem(TL_KEY) || "null");
    if (v && typeof v === "object") return { q: String(v.q || ""), start: String(v.start || ""), end: String(v.end || ""), groups: Array.isArray(v.groups) ? v.groups.map(String) : [] };
  } catch { /* ignore */ }
  return EMPTY;
}

export function qs(jobId: string, f: Filters) {
  const p = new URLSearchParams({ job_id: jobId });
  if (f.q.trim()) p.set("q", f.q.trim());
  if (f.start) p.set("start", f.start);
  if (f.end) p.set("end", f.end);
  if (f.groups.length) p.set("groups", f.groups.join(","));
  return p.toString();
}

export function TimelineTab({ jobId }: { jobId: string }) {
  const [f, setF] = useState<Filters>(EMPTY);
  const [ready, setReady] = useState(false);
  const [data, setData] = useState<Data | null>(null);
  const [err, setErr] = useState("");
  const [showCounts, setShowCounts] = useState(false);
  const timer = useRef<any>(null);

  useEffect(() => { setF(loadFilters()); setReady(true); }, []);
  useEffect(() => { if (ready) localStorage.setItem(TL_KEY, JSON.stringify(f)); }, [f, ready]);

  useEffect(() => {
    if (!ready) return;
    clearTimeout(timer.current);
    let live = true;
    timer.current = setTimeout(() => {
      fetch(`/api/timeline?${qs(jobId, f)}`, { cache: "no-store" })
        .then(r => r.ok ? r.json() : Promise.reject(new Error(r.statusText)))
        .then(d => { if (live) { setData(d); setErr(""); } })
        .catch(e => { if (live) setErr(e.message || "Could not load the timeline."); });
    }, 180);
    return () => { live = false; clearTimeout(timer.current); };
  }, [jobId, f, ready]);

  const toggle = (g: string) => setF(p => ({ ...p, groups: p.groups.includes(g) ? p.groups.filter(x => x !== g) : [...p.groups, g] }));
  const dirty = !!(f.q || f.start || f.end || f.groups.length);
  const reset = () => setF(EMPTY);

  if (err) return <div className="small muted" data-testid="tab-panel-timeline" role="alert">{err}</div>;
  if (!data) return <div className="small muted" data-testid="tab-panel-timeline">Loading timeline…</div>;

  return (
    <div data-testid="tab-panel-timeline" className="tl">
      <div className="bar-row" style={{ marginBottom: 4 }}>
        <h3 className="text-sm font-medium m-0">Evidence timeline</h3>
        <span className="tl-count" data-testid="tl-count" aria-live="polite">{data.count} of {data.total} events</span>
      </div>
      <p className="small muted" style={{ margin: "0 0 8px" }}>From your resume (dated roles) and files on this machine (file times, database). Newest first.</p>

      {data.evidence && (
        <div className="tl-evidence" data-testid="tl-evidence">
          <b>{data.evidence.covered} of {data.evidence.required}</b> of this job&apos;s tools appear in at least one event.
          <button type="button" className="tl-link" aria-expanded={showCounts} onClick={() => setShowCounts(v => !v)}>{showCounts ? "Hide counts" : "Show counts"}</button>
          {showCounts && (
            <div className="chips" style={{ marginTop: 6 }} data-testid="tl-evidence-counts">
              {data.evidence.rows.map(r => (
                <span key={r.skill} className={`chip ${r.count ? "matched" : "gaps"}`} title={`${r.count} event(s) mention ${r.skill}`}>{r.skill} · {r.count}</span>
              ))}
            </div>
          )}
          <Fold title="How these counts are defined" testId="fold-tl-method">
            <div className="small muted">Method: {data.evidence.method}</div>
          </Fold>
        </div>
      )}

      <div className="tl-filters">
        <input type="search" className="tl-input" data-testid="tl-search" aria-label="Search timeline events" placeholder="Search events, skills, sources"
          value={f.q} onChange={e => setF({ ...f, q: e.target.value })} />
        <div className="tl-dates">
          <label>From <input type="month" data-testid="tl-start" aria-label="Start month" value={f.start} max={f.end || undefined} onChange={e => setF({ ...f, start: e.target.value })} /></label>
          <label>To <input type="month" data-testid="tl-end" aria-label="End month" value={f.end} min={f.start || undefined} onChange={e => setF({ ...f, end: e.target.value })} /></label>
        </div>
        <div className="chips" role="group" aria-label="Skill groups" data-testid="tl-groups">
          {data.groups.map(g => (
            <button key={g} type="button" className={`chip tl-group ${f.groups.includes(g) ? "on" : ""}`} aria-pressed={f.groups.includes(g)}
              data-testid={`tl-group-${g}`} onClick={() => toggle(g)}>{g} <span className="tl-n">{data.group_counts[g] ?? 0}</span></button>
          ))}
        </div>
        <div className="bar-row" style={{ margin: "6px 0 0" }}>
          <button type="button" className="btn ghost" data-testid="tl-reset" onClick={reset} disabled={!dirty}><RotateCcw size={13} /> Reset timeline filters</button>
          <a className={`btn ghost ${data.count ? "" : "disabled"}`} data-testid="tl-export" href={data.count ? `/api/timeline.csv?${qs(jobId, f)}` : undefined}
            aria-disabled={!data.count} download>
            <Download size={13} /> Export CSV
          </a>
        </div>
      </div>

      {data.total === 0 && <div className="small muted tl-empty" data-testid="tl-empty-none">No timeline events yet. Add dated roles to profile/resume.txt, or run the app to create local milestones.</div>}
      {data.total > 0 && data.count === 0 && (
        <div className="tl-empty" data-testid="tl-empty-filtered">
          <div className="small">No events match these filters.</div>
          <button type="button" className="btn ghost" onClick={reset}>Reset timeline filters</button>
        </div>
      )}

      <div data-testid="tl-months">
        {data.months.map(m => (
          <section key={m.month} className="tl-month" data-testid={`tl-month-${m.month}`} aria-label={m.label}>
            <h4 className="tl-month-h">{m.label} <span className="tl-n">{m.events.length}</span></h4>
            {m.events.map(e => {
              const hit = (e.job_match || []).length > 0;
              return (
                <article key={e.id} className={`tl-ev ${hit ? "hit" : ""}`} data-testid="tl-event" data-match={hit ? "1" : "0"}>
                  <div className="tl-ev-top">
                    <span className={`tl-kind k-${e.kind}`}>{e.kind === "resume" ? "Resume" : e.kind === "builds" ? "Build" : "Local file"}</span>
                    {e.groups.map(g => <span key={g} className="tl-gb">{g}</span>)}
                    {hit && <span className="tl-need" title="This event mentions a tool this job asks for">Needed for this role</span>}
                  </div>
                  <div className="tl-text">{e.text}</div>
                  {!!(e.job_match || []).length && (
                    <div className="chips" style={{ marginTop: 4 }}>
                      {e.job_match!.map(s => <span key={s} className="chip skill tl-hl">{s}</span>)}
                    </div>
                  )}
                  <div className="tl-src">{e.source}</div>
                </article>
              );
            })}
          </section>
        ))}
      </div>
      {!!data.skipped.length && <div className="small muted" style={{ marginTop: 8 }}>Left out on purpose: {data.skipped.length} entr{data.skipped.length === 1 ? "y" : "ies"} with no month stated.</div>}
    </div>
  );
}
