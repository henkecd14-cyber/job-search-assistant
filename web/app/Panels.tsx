"use client";
import { useEffect, useState } from "react";
import { ExternalLink } from "lucide-react";

const api = (p: string, body?: any) =>
  fetch(`/api/${p}`, body ? { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) } : { cache: "no-store" }).then(async r => {
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error((data && (data.detail || data.message)) || r.statusText || "Request failed");
    return data;
  });

const safe = (u?: string | null) => (u && /^https?:\/\//i.test(u) ? u : null);
const host = (u: string) => u.replace(/^https?:\/\/(www\.)?/i, "").split("/")[0];
const stripCites = (s: string) => s.replace(/\s*\[R\d+\](\[R\d+\])*/g, "").replace(/\s+([.,])/g, "$1").trim();
const NF = <span className="muted">Not found</span>;

function Row({ label, children }: { label: string; children: any }) {
  return <><dt>{label}</dt><dd>{children ?? NF}</dd></>;
}

/** Fit tab header: a short "Why this job" plus key facts. Details live in the sections below it. */
export function FitSummary({ job, payText, postedText, contact }: { job: any; payText: string; postedText: string; contact: any }) {
  const r = job?.fit?.rationale || {};
  const why = typeof r.why === "string" ? stripCites(r.why) : "";
  const verdict = ({ strong: "Strong match", possible: "Possible match", weak: "Weak match" } as Record<string, string>)[r.verdict] || null;
  const remote = ({ us: "Remote (US)", global: "Remote (global)", non_us: "Remote (outside US)", onsite: "On-site" } as Record<string, string>)[job.remote_scope] || job.location || null;
  return (
    <section className="fit-summary mb-3" data-testid="fit-summary">
      <h3 className="text-sm font-medium m-0 mb-1">Why this job{verdict ? <span className="chip ml-2">{verdict}</span> : null}</h3>
      <p className="small m-0 mb-2">{why || "No summary yet. The score below shows how it was ranked."}</p>
      <dl className="co-facts">
        <Row label="Pay">{payText}</Row>
        <Row label="Location">{remote}</Row>
        <Row label="Type">{job.employment || null}</Row>
        <Row label="Posted">{postedText}</Row>
        <Row label="Employer">{job.is_staffing === true ? "Staffing agency" : job.is_staffing === false ? "Direct employer" : null}</Row>
        <Row label="Contact">{contact}</Row>
      </dl>
    </section>
  );
}

export function CompanyTab({ company }: { company: string }) {
  const [card, setCard] = useState<any>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let live = true;
    setCard(null); setErr("");
    api(`company-card?company=${encodeURIComponent(company)}`).then(d => { if (live) setCard(d); }).catch(e => live && setErr(e.message));
    return () => { live = false; };
  }, [company]);
  if (err) return <p className="small muted">Could not load company details: {err}</p>;
  if (!card) return <p className="small muted">Loading company details…</p>;
  const recruiterOnly = /^\(recruiter/i.test(company);
  const gd = card.glassdoor;
  const site = safe(card.website);
  return (
    <div data-testid="tab-panel-company">
      <h3 className="text-sm font-medium m-0 mb-1">{card.display_name || company}</h3>
      {recruiterOnly && <p className="small muted">This job came from a recruiter who did not name the company.</p>}
      <p className="small m-0 mb-2">{card.what_they_do || <span className="muted">What they do: not found.</span>}</p>
      <dl className="co-facts mb-3">
        <Row label="Size">{card.size}</Row>
        <Row label="Funding / stage">{card.funding}</Row>
        <Row label="HQ">{card.hq}</Row>
        <Row label="Remote">{card.remote_policy}</Row>
        <Row label="Glassdoor">{gd ? (
          <a href={safe(gd.url) || undefined} target="_blank" rel="noreferrer">
            {gd.rating != null ? `${Number(gd.rating).toFixed(1)} / 5` : "Reviews"}{gd.n_reviews ? ` · ${Number(gd.n_reviews).toLocaleString("en-US")} reviews` : ""}
          </a>) : null}</Row>
        <Row label="Culture">{card.culture}</Row>
        <Row label="Tech stack">{(card.tech_stack || []).length ? <>{card.tech_stack.join(", ")}{card.tech_stack_source ? <span className="muted"> ({card.tech_stack_source.toLowerCase()})</span> : null}</> : null}</Row>
        <Row label="Website">{site ? <a href={site} target="_blank" rel="noreferrer">{host(site)}</a> : null}</Row>
        <Row label="Careers">{safe(card.careers) ? <a href={card.careers} target="_blank" rel="noreferrer">Careers page</a> : null}</Row>
        <Row label="LinkedIn">{safe(card.linkedin) ? <a href={card.linkedin} target="_blank" rel="noreferrer">Company page</a> : null}</Row>
      </dl>
      <h4 className="quiet-label">Recent news</h4>
      {(card.news || []).length ? (
        <ul className="small mb-3">{card.news.map((n: any, i: number) => (
          <li key={i}><a href={n.url} target="_blank" rel="noreferrer">{n.title}</a> <span className="muted">{[n.source, n.date].filter(Boolean).join(" · ")}</span></li>
        ))}</ul>
      ) : <p className="small muted mb-3">Not found</p>}
      <h4 className="quiet-label">Hiring contacts</h4>
      {(card.contacts || []).length ? (
        <ul className="small mb-3" data-testid="company-contacts">{card.contacts.map((c: any, i: number) => (
          <li key={i}><a href={`mailto:${c.email}`}>{c.name ? `${c.name} · ` : ""}{c.email}</a>{" "}
            <span className="muted">{c.source}{safe(c.source_url) ? <> · <a href={c.source_url} target="_blank" rel="noreferrer">source</a></> : null}{c.checked ? ` · checked ${c.checked}` : ""}</span></li>
        ))}</ul>
      ) : <p className="small muted mb-3">Not found. No public recruiter email on their posts or website.</p>}
      <p className="small muted m-0">
        {card.fetched_at ? `Details checked ${String(card.fetched_at).slice(0, 10)}. ` : ""}
        Sources: {(card.sources || []).length ? card.sources.slice(0, 6).map((s: any, i: number) => (
          <a key={i} href={s.url} target="_blank" rel="noreferrer" className="mr-2">{host(s.url)}<ExternalLink size={10} aria-hidden /></a>
        )) : "none yet"}
      </p>
    </div>
  );
}

const today = () => new Date().toLocaleDateString("en-CA", { timeZone: "America/New_York" });

/** Contact history for a job: sent mail found automatically plus entries she logs. Never sends anything. */
export function ContactLog({ job, onChange }: { job: any; onChange?: () => void }) {
  const [events, setEvents] = useState<any[]>(job?.contact_events || []);
  const [form, setForm] = useState({ date: today(), channel: "Email", note: "", link: "" });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  useEffect(() => { setEvents(job?.contact_events || []); }, [job?.id, job?.contact_events]);
  const reload = async () => {
    const d = await api(`contacts?job_id=${encodeURIComponent(job.id)}&company=${encodeURIComponent(job.company || "")}`);
    setEvents(d.events || []); onChange?.();
  };
  const add = async () => {
    setBusy(true); setMsg("");
    try {
      await api("contacts", { job_id: job.id, company: job.company, occurred_at: form.date, channel: form.channel, note: form.note, link: form.link || null });
      setForm({ ...form, note: "", link: "" }); await reload(); setMsg("Saved.");
    } catch (e: any) { setMsg(e.message); } finally { setBusy(false); }
  };
  const del = async (id: number) => { await api("contacts/delete", { id }); await reload(); };
  return (
    <section className="mb-3" data-testid="contact-log">
      <h3 className="text-sm font-medium m-0 mb-1">Contact history</h3>
      {events.length ? (
        <ul className="small mb-2">
          {events.map(e => (
            <li key={e.id}>
              <b>{e.date_label || "—"}</b> · {e.channel}
              {e.to_email ? ` to ${e.to_email}` : ""}{e.subject ? ` · “${e.subject}”` : ""}{e.note ? ` · ${e.note}` : ""}
              {" "}<span className="muted">({e.manual ? "you logged" : e.source === "outlook" ? "Outlook sent mail" : e.source === "gmail" ? "Gmail sent mail" : "sent mail"})</span>
              {safe(e.link) && <> · <a href={e.link} target="_blank" rel="noreferrer">Open</a></>}
              {e.manual && <button type="button" className="btn ghost ml-1" style={{ padding: "0 6px", fontSize: 11 }} onClick={() => del(e.id)}>Remove</button>}
            </li>
          ))}
        </ul>
      ) : <p className="small muted mb-2">No contact yet. Found automatically from your sent mail, or log it below.</p>}
      <div className="flex gap-2 items-end flex-wrap small">
        <label>Date<input type="date" className="block rounded-md border px-2 py-1" style={{ borderColor: "var(--line)" }} value={form.date} onChange={e => setForm({ ...form, date: e.target.value })} /></label>
        <label>How<select className="block rounded-md border px-2 py-1" style={{ borderColor: "var(--line)" }} value={form.channel} onChange={e => setForm({ ...form, channel: e.target.value })}>
          {["Email", "LinkedIn", "Applied", "Call"].map(c => <option key={c}>{c}</option>)}</select></label>
        <label className="flex-1">Note<input className="block w-full rounded-md border px-2 py-1" style={{ borderColor: "var(--line)" }} value={form.note} placeholder="Optional" onChange={e => setForm({ ...form, note: e.target.value })} /></label>
        <label className="flex-1">Link<input className="block w-full rounded-md border px-2 py-1" style={{ borderColor: "var(--line)" }} value={form.link} placeholder="LinkedIn message or application URL" onChange={e => setForm({ ...form, link: e.target.value })} /></label>
        <button type="button" className="btn primary" disabled={busy || !form.date} data-testid="btn-log-contact" onClick={add}>Log contact</button>
      </div>
      {msg && <p className="small muted mt-1">{msg}</p>}
    </section>
  );
}
