"use client";
import { useState } from "react";
import { SkillChip, TitleHover, type Glossary } from "./Glossary";

function CopyBtn({ text, label = "Copy" }: { text: string; label?: string }) {
  const [ok, setOk] = useState("");
  return (
    <button
      className="copy"
      onClick={async e => {
        e.preventDefault();
        try {
          await navigator.clipboard.writeText(text || "");
          setOk("Copied");
        } catch {
          setOk("Copy failed");
        }
        setTimeout(() => setOk(""), 1500);
      }}
    >{ok || label}</button>
  );
}

function Badge({ kind }: { kind: "real" | "ai" | "glossary" }) {
  const label = kind === "ai" ? "AI draft — review before use" : kind === "glossary" ? "Glossary + your data" : "Sourced from the public web";
  return <span className={`src-badge ${kind}`}>{label}</span>;
}

function Draft({ title, subject, body, timing, extra }: { title: string; subject?: string; body?: string; timing?: string; extra?: string }) {
  const text = [subject ? `Subject: ${subject}` : "", body || "", timing ? `\nWhen: ${timing}` : "", extra || ""].filter(Boolean).join("\n");
  return (
    <div className="draft">
      <div className="bar-row">
        <h3 style={{ margin: 0 }}>{title}</h3>
        <CopyBtn text={text} />
      </div>
      {subject && <div className="small"><b>Subject.</b> {subject}</div>}
      {body && <pre className="draft-body">{body}</pre>}
      {timing && <div className="small muted"><b>When to send.</b> {timing}</div>}
      {extra && <div className="small muted">{extra}</div>}
      <div className="small muted">Draft only. Nothing is sent.</div>
    </div>
  );
}

export function CoachPanel({
  jobId, glossary, coach, busy, onGenerate, openCard, only,
}: {
  jobId: string; glossary: Glossary | null; coach: any; busy: string; onGenerate: () => void; openCard?: string | null;
  only?: "company" | "role" | "interview" | "outreach";
}) {
  const show = (k: "company" | "role" | "interview" | "outreach") => !only || only === k;
  const company = coach?.company;
  const p = company?.profile || {};
  const brief = coach?.brief?.brief;
  const role = brief?.role;
  const fit = brief?.fit;
  const interview = brief?.interview;
  const outreach = brief?.outreach;

  return (
    <div className="coach" data-testid={only ? `coach-${only}` : "coach-panel"}>
      {!only && (
        <>
      <div className="bar-row">
        <h3 style={{ margin: 0 }}>Landing this role</h3>
        <button className="primary" disabled={!!busy} data-testid="btn-coach" onClick={onGenerate}>
          {brief ? "Refresh brief" : "Prepare interview & outreach"}
        </button>
        <span className="small muted">{busy}</span>
      </div>
      <div className="small muted" style={{ marginBottom: 8 }}>
        Company facts are taken from public sources and cached with links — nothing is invented. Role and fit notes come from the glossary and your resume match. Interview questions and emails are AI drafts for you to edit; the assistant never sends them.
      </div>
        </>
      )}

      {show("company") && <div className="coach-block" data-testid="company-profile">
        <div className="bar-row"><h3 style={{ margin: 0 }}>Company</h3><Badge kind="real" /></div>
        {!company && <p className="small muted">No sourced profile yet. Click the button to research this company from public pages (and generate drafts).</p>}
        {company && (
          <>
            {company.is_staffing && (
              <div className="staffing-flag" data-testid="staffing-flag">
                Flagged as a staffing or recruiting firm, not a direct employer
                {p.employer_type_reason ? ` — ${p.employer_type_reason}` : "."} Confirm who the end client is before you invest much time.
              </div>
            )}
            <dl className="facts">
              {p.what_they_do && <><dt>What they do</dt><dd>{p.what_they_do}</dd></>}
              {p.industry && <><dt>Industry</dt><dd>{p.industry}</dd></>}
              {p.size && <><dt>Size</dt><dd>{p.size}</dd></>}
              {p.hq && <><dt>HQ</dt><dd>{p.hq}</dd></>}
              {p.funding_or_public && <><dt>Funding / public</dt><dd>{p.funding_or_public}</dd></>}
              {p.employer_type && <><dt>Employer type</dt><dd>{p.employer_type}{p.employer_type_reason && !company.is_staffing ? ` — ${p.employer_type_reason}` : ""}</dd></>}
              {p.glassdoor && (p.glassdoor.rating || p.glassdoor.url) && (
                <><dt>Glassdoor</dt><dd>
                  {p.glassdoor.rating ? `Rating ${p.glassdoor.rating}` : ""}
                  {p.glassdoor.n_reviews ? ` (${p.glassdoor.n_reviews} reviews)` : ""}
                  {p.glassdoor.url && <> · <a href={p.glassdoor.url} target="_blank" rel="noreferrer">source ↗</a></>}
                </dd></>
              )}
              {p.website && <><dt>Website</dt><dd><a href={p.website} target="_blank" rel="noreferrer">{p.website}</a></dd></>}
            </dl>
            {p.note && <div className="small muted">{p.note}</div>}
            {!!(company.sources || []).length && (
              <div className="small sources">Sources: {(company.sources || []).map((s: any, i: number) => (
                <span key={s.url || i}>{i ? " · " : ""}<a href={s.url} target="_blank" rel="noreferrer">{s.title || s.url}</a></span>
              ))}</div>
            )}
            {!(p.what_they_do || p.industry || p.hq) && <div className="small muted">No firm facts could be sourced. Nothing was invented.</div>}
          </>
        )}
      </div>}

      {show("role") && role && (
        <div className="coach-block" data-testid="role-explainer">
          <div className="bar-row"><h3 style={{ margin: 0 }}>The role</h3><Badge kind="glossary" /></div>
          <div className="small muted">Seniority in this title: {role.seniority}</div>
          <TitleHover title={role.family} family={role.family} glossary={glossary}>
            <b className="title-hover">{role.family}</b>
          </TitleHover>
          <p className="small">{role.day_to_day}</p>
          {role.this_posting_pay && <p className="small">{role.this_posting_pay}</p>}
          {role.family_pay?.label && <p className="small pay">{role.family_pay.label}</p>}
          <p className="small"><b>How your background maps.</b> {role.maps}</p>
        </div>
      )}

      {show("role") && fit && (
        <div className="coach-block" data-testid="fit-gaps">
          <div className="bar-row"><h3 style={{ margin: 0 }}>Why it fits — and the gaps</h3><Badge kind="glossary" /></div>
          <p className="small">{fit.summary}</p>
          <div className="chips" style={{ margin: "6px 0" }}>
            {(fit.matched || []).map((m: any) => (
              <SkillChip key={m.skill} name={m.skill} glossary={glossary} className={`chip ${m.status === "HAVE" ? "v-strong" : "v-possible"}`} />
            ))}
          </div>
          {(fit.gaps || []).length > 0 && (
            <ul className="gap-advice">
              {fit.gaps.map((g: any) => (
                <li key={g.skill}>
                  <SkillChip name={g.skill} glossary={glossary} className="chip flag" open={openCard === `skill:${g.skill}`} />
                  <span className="small"> {g.how_to_address}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {show("interview") && interview && !interview.error && (
        <div className="coach-block" data-testid="interview-coach">
          <div className="bar-row"><h3 style={{ margin: 0 }}>Interview prep</h3><Badge kind="ai" /></div>
          {interview.model && <div className="small muted">Drafted by {interview.model}. Grounded in your resume lines; review before you rely on a story.</div>}
          {!!(interview.stages || []).length && <p className="small"><b>Likely stages.</b> {(interview.stages || []).join(" → ")}</p>}
          <ol className="q-list">
            {(interview.questions || []).map((q: any, i: number) => (
              <li key={i}>
                <div className="small"><span className={`chip ${q.type === "technical" ? "tA" : "tB"}`}>{q.type || "question"}</span> {q.q}</div>
                {q.star && (
                  <div className="star small">
                    {q.star.situation && <div><b>S.</b> {q.star.situation}</div>}
                    {q.star.task && <div><b>T.</b> {q.star.task}</div>}
                    {q.star.action && <div><b>A.</b> {q.star.action}</div>}
                    {q.star.result && <div><b>R.</b> {q.star.result}</div>}
                  </div>
                )}
                {q.from_resume && <div className="muted small">From your background: {q.from_resume}</div>}
              </li>
            ))}
          </ol>
          {!!(interview.ask_them || []).length && (
            <>
              <h3>Questions to ask them</h3>
              <ul className="small">{interview.ask_them.map((x: string) => <li key={x}>{x}</li>)}</ul>
            </>
          )}
          {!!(interview.red_flags || []).length && (
            <>
              <h3>Red flags to probe</h3>
              <ul className="small">{interview.red_flags.map((x: string) => <li key={x}>{x}</li>)}</ul>
            </>
          )}
        </div>
      )}

      {show("outreach") && outreach && !outreach.error && (
        <div className="coach-block" data-testid="outreach-drafts">
          <div className="bar-row"><h3 style={{ margin: 0 }}>Outreach drafts</h3><Badge kind="ai" /></div>
          <div className="small muted">Written for Alex Rivera. No phone number is included. Copy, edit, and send yourself — the assistant never sends mail or LinkedIn messages.</div>
          {outreach.cold_email && <Draft title="Cold email to the hiring manager" subject={outreach.cold_email.subject} body={outreach.cold_email.body} timing={outreach.cold_email.timing} />}
          {outreach.linkedin_note && (
            <Draft
              title="LinkedIn connection note"
              body={outreach.linkedin_note.body}
              timing={outreach.linkedin_note.timing}
              extra={outreach.linkedin_note.chars != null ? `${outreach.linkedin_note.chars} characters (limit 300).` : ""}
            />
          )}
          {outreach.referral_ask && <Draft title="Referral ask to a contact" subject={outreach.referral_ask.subject} body={outreach.referral_ask.body} timing={outreach.referral_ask.timing} />}
          {outreach.recruiter_reply && <Draft title="Recruiter reply" subject={outreach.recruiter_reply.subject} body={outreach.recruiter_reply.body} timing={outreach.recruiter_reply.timing} />}
          {outreach.thank_you && <Draft title="Thank-you note" subject={outreach.thank_you.subject} body={outreach.thank_you.body} timing={outreach.thank_you.timing} />}
          {outreach.follow_up && <Draft title="Follow-up" body={outreach.follow_up.body} timing={outreach.follow_up.when} />}
          {outreach.negotiation && (
            <div className="draft">
              <h3 style={{ margin: 0 }}>Negotiation pointers</h3>
              {outreach.negotiation.pay_context && <div className="small">{outreach.negotiation.pay_context}</div>}
              <ul className="small">{(outreach.negotiation.pointers || []).map((x: string) => <li key={x}>{x}</li>)}</ul>
              <div className="small muted">Based only on pay already in this list or on the posting. Draft advice, not a sent message.</div>
            </div>
          )}
        </div>
      )}

      {!only && !brief && !company && (
        <div className="small muted">Click “Prepare interview & outreach” to research the company and draft a brief for this job. The top 10 are pre-generated when possible.</div>
      )}
      {only === "company" && !company && (
        <div className="small muted">No sourced profile yet. Click “Prepare interview & outreach” to research this company from public pages. Nothing is invented if a fact cannot be sourced.</div>
      )}
      {only === "role" && !role && !fit && (
        <div className="small muted">Role notes appear after a brief is prepared, or from the glossary and this posting’s fit breakdown below.</div>
      )}
      {only === "interview" && (!interview || interview.error) && (
        <div className="small muted">{interview?.error || "No interview brief yet. Click “Prepare interview & outreach” to draft likely questions and STAR talking points. Draft only — nothing is sent."}</div>
      )}
      {only === "outreach" && (!outreach || outreach.error) && (
        <div className="small muted">{outreach?.error || "No outreach drafts yet. Click “Prepare interview & outreach” to generate emails and a LinkedIn note. Drafts only — the assistant never sends them."}</div>
      )}
    </div>
  );
}
