"use client";
import { SkillChip, type Glossary } from "./Glossary";

type Cite = { rid?: string; kind?: string; line?: number; text?: string };
type Row = { skill: string; jd?: string; cites: Cite[]; status?: string; kind: "matched" | "gap" };

export function EvidenceTab({ fit, glossary }: { fit: any; glossary: Glossary | null }) {
  const rows: Row[] = [];
  for (const m of fit?.matched || []) {
    if (!m?.skill) continue;
    rows.push({ skill: m.skill, jd: m.jd, cites: Array.isArray(m.cite) ? m.cite : [], status: m.status, kind: "matched" });
  }
  for (const g of fit?.gaps || []) {
    const skill = typeof g === "string" ? g : g?.skill;
    if (!skill) continue;
    rows.push({ skill, jd: typeof g === "string" ? undefined : g?.jd, cites: [], status: "GAP", kind: "gap" });
  }
  return (
    <div data-testid="tab-panel-evidence">
      <p className="small muted mb-3">
        Each requirement is shown only with resume or build lines the scorer already cited (for example [R8], [R94]).
        If the scorer did not cite a line, that is stated. Nothing is invented.
      </p>
      {!rows.length && <div className="ev-missing">No scored requirements are available for this posting yet.</div>}
      {rows.map((row, i) => (
        <div className="ev-row" key={`${row.kind}-${row.skill}-${i}`} data-testid={`evidence-row-${row.skill}`}>
          <div className="ev-pane">
            <h4>Job requirement</h4>
            <SkillChip name={row.skill} glossary={glossary} className={`chip ${row.kind === "gap" ? "gaps" : "matched"}`} />
            {row.jd
              ? <p className="small mt-2" style={{ marginTop: 8 }}>“{row.jd}”</p>
              : <p className="ev-missing">No job-description snippet was stored for this skill.</p>}
          </div>
          <div className="ev-pane">
            <h4>Your evidence</h4>
            {row.cites.length === 0 && (
              <p className="ev-missing" data-testid="evidence-missing">
                No resume or build line was cited for this requirement.
              </p>
            )}
            {row.cites.map((c, j) => (
              <div className="ev-cite" key={c.rid || j}>
                <span className="rid">[{c.rid || "R?"}]</span>
                {c.kind ? <span className="muted"> · {c.kind}{c.line != null ? ` line ${c.line}` : ""}</span> : null}
                <div>{c.text || "Citation recorded, but the line text was not stored."}</div>
              </div>
            ))}
          </div>
        </div>
      ))}
      {!!(fit?.semantic_cites || []).length && (
        <div className="mt-4">
          <h3 className="text-sm font-medium mb-2">Closest resume / build lines (semantic match)</h3>
          <p className="small muted mb-2">These are the lines the ranker found most similar to the posting. They are not a claim that every line is a direct requirement match.</p>
          {(fit.semantic_cites as Cite[]).slice(0, 6).map((c, i) => (
            <div className="ev-cite" key={c.rid || i}>
              <span className="rid">[{c.rid || "R?"}]</span>
              {c.kind ? <span className="muted"> · {c.kind}{c.line != null ? ` line ${c.line}` : ""}</span> : null}
              <div>{c.text}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
