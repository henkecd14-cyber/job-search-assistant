"use client";
import { useEffect, useState } from "react";

type ProviderRow = {
  provider: string;
  model?: string | null;
  calls: number;
  avg_latency_ms: number | null;
  input_tokens: number;
  output_tokens: number;
  est_cost_usd: number;
};

type WindowStats = {
  calls: number;
  ok: number;
  errors: number;
  avg_latency_ms: number | null;
  p95_latency_ms: number | null;
  input_tokens: number;
  output_tokens: number;
  est_cost_usd: number;
  by_provider: ProviderRow[];
};

type Usage = {
  langsmith: { enabled: boolean; reason: string; project?: string | null };
  prices_note: string;
  has_data: boolean;
  windows: { "24h": WindowStats; "7d": WindowStats };
};

const money = (n: number) =>
  n < 0.01 && n > 0 ? `$${n.toFixed(6)}` : `$${n.toFixed(4)}`;
const toks = (n: number) => n.toLocaleString("en-US");
const ms = (n: number | null) => (n == null ? "—" : `${n.toLocaleString("en-US")} ms`);

function WindowBlock({ label, w }: { label: string; w: WindowStats }) {
  if (!w.calls) {
    return (
      <div>
        <div className="text-xs font-semibold">{label}</div>
        <div className="small muted">No recorded LLM calls in this window.</div>
      </div>
    );
  }
  return (
    <div>
      <div className="text-xs font-semibold">{label}</div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))", gap: "8px 12px", marginTop: 6 }}>
        <Stat k="Calls" v={`${w.calls}${w.errors ? ` (${w.errors} failed)` : ""}`} />
        <Stat k="Avg latency" v={ms(w.avg_latency_ms)} />
        <Stat k="p95 latency" v={ms(w.p95_latency_ms)} />
        <Stat k="Input tokens" v={toks(w.input_tokens)} />
        <Stat k="Output tokens" v={toks(w.output_tokens)} />
        <Stat k="Est. cost" v={`${money(w.est_cost_usd)} est.`} />
      </div>
      {w.by_provider.length > 0 && (
        <div className="small muted mt-2">
          {w.by_provider.map(p => (
            <div key={`${p.provider}-${p.model || ""}`}>
              {p.provider}{p.model ? ` · ${p.model}` : ""}: {p.calls} call{p.calls === 1 ? "" : "s"}, {toks(p.input_tokens + p.output_tokens)} tokens, {money(p.est_cost_usd)} est.
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function Stat({ k, v }: { k: string; v: string }) {
  return (
    <div>
      <div className="small muted">{k}</div>
      <div className="font-mono" style={{ fontSize: 13, fontWeight: 600 }}>{v}</div>
    </div>
  );
}

export function AiUsage() {
  const [data, setData] = useState<Usage | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetch("/api/llm-usage", { cache: "no-store" })
      .then(async r => {
        const body = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(body.detail || body.message || r.statusText || "Request failed");
        return body as Usage;
      })
      .then(d => { if (!cancelled) setData(d); })
      .catch(e => { if (!cancelled) setErr(e instanceof Error ? e.message : String(e)); });
    return () => { cancelled = true; };
  }, []);

  return (
    <section data-testid="ai-usage" style={{ marginTop: 18, paddingTop: 14, borderTop: "1px solid var(--line)" }}>
      <h3 className="m-0 text-sm font-medium">AI usage</h3>
      {err && <div className="small muted mt-2">Could not load usage: {err}</div>}
      {!err && !data && <div className="small muted mt-2">Loading usage…</div>}
      {data && (
        <>
          <p className="small muted mt-1" style={{ marginBottom: 10 }}>
            {data.langsmith.enabled
              ? `LangSmith is on${data.langsmith.project ? ` (project ${data.langsmith.project})` : ""}.`
              : "LangSmith is off — no API key is set, so nothing is sent there."}
            {" "}{data.langsmith.reason}
          </p>
          {!data.has_data && (
            <p className="small muted">No LLM calls have been recorded yet. Numbers appear here after a coach draft, rationale, or other model call.</p>
          )}
          {data.has_data && (
            <div style={{ display: "grid", gap: 14 }}>
              <WindowBlock label="Last 24 hours" w={data.windows["24h"]} />
              <WindowBlock label="Last 7 days" w={data.windows["7d"]} />
            </div>
          )}
          <p className="small muted mt-2">{data.prices_note}</p>
        </>
      )}
    </section>
  );
}
