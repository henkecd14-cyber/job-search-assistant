"use client";
import { useEffect, useRef, useState } from "react";
import { Check, TriangleAlert } from "lucide-react";
import { Fold } from "./Fold";

const KINDS: { id: string; label: string; limit?: number }[] = [
  { id: "hiring_manager", label: "Hiring manager email" },
  { id: "linkedin", label: "LinkedIn note", limit: 300 },
  { id: "recruiter_reply", label: "Recruiter reply" },
  { id: "referral", label: "Referral ask" },
];

const SHORT: Record<string, string> = {
  gpt4o_openai: "GPT-4o / OpenAI", percentages: "Percentages", company_claims: "Worked with", hybrid_search: "Hybrid search",
  guarantee: "Guaranteed", hallucination_free: "Non-hallucinatory", bedrock_prod: "Bedrock", dollar_figures: "$ figures",
};
type Rule = { id: string; label: string; status: "pass" | "flag"; message: string; matches: { text: string }[]; note?: string | null };
type Draft = { subject: string; body: string; model?: string; provider?: string; fallback_reason?: string | null; audit: Rule[] };

const api = (p: string, body?: any) =>
  fetch(`/api/${p}`, body ? { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) } : { cache: "no-store" }).then(async r => {
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error((data && (data.detail || data.message)) || r.statusText || "Request failed");
    return data;
  });

export function OutreachStudio({ jobId, company, initialKind }: { jobId: string; company: string; initialKind?: string }) {
  const [kind, setKind] = useState(initialKind && KINDS.some(k => k.id === initialKind) ? initialKind : "hiring_manager");
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [copied, setCopied] = useState("");
  const timer = useRef<any>(null);
  const spec = KINDS.find(k => k.id === kind)!;
  const d = drafts[kind];

  useEffect(() => {
    let live = true;
    setDrafts({}); setErr("");
    api(`outreach/${encodeURIComponent(jobId)}`).then(r => { if (live) setDrafts(r.drafts || {}); }).catch(() => {});
    return () => { live = false; };
  }, [jobId]);

  const fullText = (x: Draft) => [x.subject ? `Subject: ${x.subject}` : "", x.body].filter(Boolean).join("\n\n");

  const generate = async () => {
    setBusy("Drafting with the LLM…"); setErr("");
    try {
      const r = await api("outreach-draft", { job_id: jobId, kind });
      setDrafts(p => ({ ...p, [kind]: r }));
    } catch (e: any) { setErr(e?.message || "Draft failed."); }
    finally { setBusy(""); }
  };

  const edit = (patch: Partial<Draft>) => {
    const next = { ...d, ...patch } as Draft;
    setDrafts(p => ({ ...p, [kind]: next }));
    clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      try {
        const r = await api("claims-audit", { text: [next.subject, next.body].filter(Boolean).join("\n"), job_id: jobId });
        setDrafts(p => (p[kind] ? { ...p, [kind]: { ...p[kind], audit: r.results } } : p));
      } catch { /* keep the previous audit */ }
    }, 350);
  };

  const copy = async () => {
    try { await navigator.clipboard.writeText(fullText(d)); setCopied("Copied"); } catch { setCopied("Copy failed"); }
    setTimeout(() => setCopied(""), 1500);
  };
  const download = () => {
    const blob = new Blob([fullText(d) + "\n"], { type: "text/plain" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${company.replace(/[^\w]+/g, "_")}_${kind}.txt`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  const n = d?.body.length ?? 0;
  const over = !!spec.limit && n > spec.limit;
  const flags = d?.audit.filter(r => r.status === "flag").length ?? 0;

  return (
    <div className="studio" data-testid="outreach-studio">
      <div className="studio-banner" data-testid="studio-banner">AI draft, review before use. Never sent automatically.</div>
      <div className="seg studio-kinds" role="tablist" data-testid="studio-kinds">
        {KINDS.map(k => (
          <button key={k.id} type="button" className={kind === k.id ? "on" : ""} data-testid={`studio-kind-${k.id}`} onClick={() => setKind(k.id)}>{k.label}</button>
        ))}
      </div>
      <div className="bar-row" style={{ margin: "8px 0" }}>
        <button className="btn primary" disabled={!!busy} data-testid="studio-generate" onClick={generate}>{d ? "Regenerate" : "Generate draft"}</button>
        <span className="small muted">{busy}</span>
        {d && <span className="small muted" data-testid="studio-meta">{d.provider} · {d.model}{d.fallback_reason ? " · fallback used" : ""}</span>}
      </div>
      {err && <div className="small" style={{ color: "var(--rose)" }} data-testid="studio-error">{err}</div>}
      {!d && !busy && <div className="small muted">Pick a draft type and generate. It is written from your resume and build lines, then audited below. You edit it and copy it yourself.</div>}

      {d && (
        <>
          {spec.id !== "linkedin" && (
            <input className="studio-subject" data-testid="studio-subject" aria-label="Subject" placeholder="Subject" value={d.subject} onChange={e => edit({ subject: e.target.value })} />
          )}
          <textarea className="studio-text" data-testid="studio-body" aria-label="Draft text" value={d.body} rows={spec.id === "linkedin" ? 4 : 5} onChange={e => edit({ body: e.target.value })} />
          <div className="bar-row" style={{ margin: "6px 0 0" }}>
            <span className={`studio-count ${over ? "over" : ""}`} data-testid="studio-count">{spec.limit ? `${n} / ${spec.limit}` : `${n} chars`}</span>
            {over && <span className="small" style={{ color: "var(--rose)" }}>over the LinkedIn limit</span>}
            <span style={{ flex: 1 }} />
            <button className="btn" data-testid="studio-copy" onClick={copy}>{copied || "Copy"}</button>
            <button className="btn" data-testid="studio-download" onClick={download}>Download .txt</button>
          </div>

          <div className="audit" data-testid="claims-audit">
            <div className="bar-row" style={{ marginBottom: 4 }}>
              <h3 className="text-sm font-medium m-0">Claims audit</h3>
              <span className={`audit-sum ${flags ? "flag" : "ok"}`} data-testid="audit-summary">{flags ? `${flags} to check` : "All clear"}</span>
            </div>
            <div className="audit-chips" data-testid="audit-chips">
              {d.audit.map(r => (
                <span key={r.id} className={`audit-chip ${r.status}`} data-testid={`audit-${r.id}`} data-status={r.status} title={r.label}>
                  {r.status === "pass" ? <Check size={12} /> : <TriangleAlert size={12} />}{SHORT[r.id] || r.id}
                </span>
              ))}
            </div>
            {d.audit.filter(r => r.status === "flag").map(r => (
              <div key={r.id} className={`audit-row ${r.status}`} data-testid={`audit-detail-${r.id}`}>
                <span className="audit-ico"><TriangleAlert size={14} /></span>
                <div>
                  <div className="audit-label">{r.label}</div>
                  <div className="small">
                    {r.message}{" "}
                    {r.matches.slice(0, 3).map((m, i) => <mark key={i}>{m.text.length > 70 ? m.text.slice(0, 70) + "…" : m.text}</mark>)}
                  </div>
                  {r.note && <div className="small muted">{r.note}</div>}
                </div>
              </div>
            ))}
            <Fold title="Audit notes" testId="fold-audit" summary={!flags ? <span className="small muted">All clear. Deterministic rules, no model.</span> : null}>
              {d.audit.filter(r => r.note && r.status !== "flag").map(r => (
                <div key={r.id} className={`audit-row ${r.status}`} data-testid={`audit-detail-${r.id}`}>
                  <span className="audit-ico">{r.status === "pass" ? <Check size={14} /> : <TriangleAlert size={14} />}</span>
                  <div>
                    <div className="audit-label">{r.label}</div>
                    {r.note && <div className="small muted">{r.note}</div>}
                  </div>
                </div>
              ))}
              <div className="small muted" style={{ marginTop: 6 }}>Deterministic rules, no model. Flags are prompts to verify, not blocks.</div>
            </Fold>
          </div>
        </>
      )}
    </div>
  );
}
