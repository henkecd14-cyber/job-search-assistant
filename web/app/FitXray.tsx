"use client";
import { useEffect, useState } from "react";
import { Fold } from "./Fold";

type Row = { key: string; label: string; weight: number; value_pct: number; points: number; max_points: number; help: string; detail?: string };
type Xray = {
  available: boolean; reason?: string; components: Row[]; subtotal: number; total: number; stored_total: number | null;
  reconciles: boolean; formula: string; formula_template: string; clamped: boolean;
  watchlist: { term: string; boost: number } | null; penalties: { why: string; points: number }[];
};
const COLORS: Record<string, string> = { skills: "#34D399", semantic: "#60A5FA", title: "#A78BFA", pay: "#FBBF24" };
const f1 = (n: number) => n.toFixed(1);

export function FitXrayTab({ jobId }: { jobId: string }) {
  const [x, setX] = useState<Xray | null>(null);
  const [err, setErr] = useState("");
  const [view, setView] = useState<"breakdown" | "formula">("breakdown");
  useEffect(() => {
    let live = true;
    setX(null); setErr("");
    fetch(`/api/fit-xray/${encodeURIComponent(jobId)}`, { cache: "no-store" })
      .then(r => r.ok ? r.json() : Promise.reject(new Error(r.statusText)))
      .then(d => { if (live) setX(d); })
      .catch(e => { if (live) setErr(e.message || "Could not load the X-ray."); });
    return () => { live = false; };
  }, [jobId]);

  if (err) return <div className="small muted" data-testid="tab-panel-xray">{err}</div>;
  if (!x) return <div className="small muted" data-testid="tab-panel-xray">Loading score…</div>;
  if (!x.available) return <div className="small muted" data-testid="tab-panel-xray">{x.reason}</div>;

  const wl = x.watchlist?.boost || 0;
  const pen = x.penalties.reduce((a, p) => a + p.points, 0);
  return (
    <div data-testid="tab-panel-xray" className="xray">
      <div className="bar-row" style={{ marginBottom: 6 }}>
        <h3 className="text-sm font-medium m-0">Score breakdown</h3>
        <div className="seg" role="tablist" data-testid="xray-view">
          <button type="button" className={view === "breakdown" ? "on" : ""} data-testid="xray-view-breakdown" onClick={() => setView("breakdown")}>Breakdown</button>
          <button type="button" className={view === "formula" ? "on" : ""} data-testid="xray-view-formula" onClick={() => setView("formula")}>Formula</button>
        </div>
        <span className="xray-total" data-testid="xray-total">{f1(x.total)}<span className="muted"> / 100</span></span>
      </div>
      <p className="small muted" style={{ margin: "0 0 8px" }}>Points from the ranker for this posting.</p>

      <div className="xray-stack" data-testid="xray-stack" aria-label="Points by component">
        {x.components.map(c => (
          <div key={c.key} title={`${c.label}: ${f1(c.points)} pts`} style={{ width: `${Math.max(0, c.points)}%`, background: COLORS[c.key] }} />
        ))}
        {wl > 0 && <div title={`Watchlist +${wl}`} style={{ width: `${wl}%`, background: "var(--rose)" }} />}
      </div>

      {view === "breakdown" && (
        <div data-testid="xray-breakdown">
          {x.components.map(c => (
            <div className="xray-row" key={c.key} data-testid={`xray-${c.key}`} title={c.help}>
              <div className="xray-name"><i style={{ background: COLORS[c.key] }} />{c.label}<span className="muted"> {Math.round(c.weight * 100)}%</span></div>
              <div className="xray-bar"><div style={{ width: `${c.value_pct}%`, background: COLORS[c.key] }} /></div>
              <div className="xray-num"><b>{f1(c.points)}</b><span className="muted"> / {c.max_points.toFixed(0)}</span></div>
              <div className="xray-sub muted">{c.value_pct.toFixed(0)}%{c.detail ? ` · ${c.detail}` : ""}</div>
            </div>
          ))}
          <div className="xray-row xray-sum"><div className="xray-name">Subtotal</div><div className="xray-bar" /><div className="xray-num"><b>{f1(x.subtotal)}</b></div></div>
          {wl > 0 && (
            <div className="xray-row" data-testid="xray-watchlist">
              <div className="xray-name"><i style={{ background: "var(--rose)" }} />Watchlist boost<span className="muted"> {x.watchlist!.term}</span></div>
              <div className="xray-bar" /><div className="xray-num"><b>+{wl}</b></div>
            </div>
          )}
          {x.penalties.map(p => (
            <div className="xray-row" key={p.why} data-testid="xray-penalty">
              <div className="xray-name"><i style={{ background: "var(--rose)" }} />Penalty<span className="muted"> {p.why}</span></div>
              <div className="xray-bar" /><div className="xray-num"><b>{p.points}</b></div>
            </div>
          ))}
          {wl === 0 && x.penalties.length === 0 && (
            <div className="small muted" data-testid="xray-none">No watchlist boost or penalties on this job.</div>
          )}
          <div className="xray-row xray-sum"><div className="xray-name">Fit score</div><div className="xray-bar" /><div className="xray-num"><b>{f1(x.total)}</b></div></div>
        </div>
      )}

      {view === "formula" && (
        <div data-testid="xray-formula" className="xray-formula">
          <div className="kicker">Formula</div>
          <code>{x.formula_template}</code>
          <div className="kicker" style={{ marginTop: 10 }}>This job</div>
          <code data-testid="xray-formula-job">{x.formula}</code>
          <div className="small muted" style={{ marginTop: 8 }}>
            {x.components.map(c => `${c.label} = ${c.value_pct.toFixed(1)}% of ${c.max_points.toFixed(0)} pts`).join(" · ")}
          </div>
          {x.clamped && <div className="small muted">Total was clamped to 0–100.</div>}
        </div>
      )}
      <Fold title="How this score is calculated" testId="fold-xray-method">
        <div className="small muted" data-testid="xray-other-note">
          Other factors is the 10% slot. In the current scorer it is computed from the posting&apos;s pay (1.0 well above your floor, 0.8 meets it, 0.5 unlisted).
          {x.stored_total != null && !x.reconciles && <> Stored score is {f1(x.stored_total)}; weights changed since it was computed.</>}
        </div>
        {view === "formula" ? null : (
          <div className="xray-formula" style={{ marginTop: 8 }}>
            <code>{x.formula_template}</code>
            <div className="kicker" style={{ marginTop: 8 }}>This job</div>
            <code data-testid="xray-formula-job-copy">{x.formula}</code>
          </div>
        )}
      </Fold>
    </div>
  );
}
