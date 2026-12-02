"use client";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

type Skill = {
  id: string; name: string; blurb: string; why: string; status?: string; group?: string; fallback?: boolean;
};
type Title = {
  family: string; day_to_day: string; maps: string; fallback?: boolean;
  n?: number; n_passing?: number; examples?: string[];
  pay?: { label: string; min: number; max: number; median: number; n: number } | null;
};
export type Glossary = {
  skills: Skill[];
  titles: Title[];
  skill_by_name: Record<string, Skill>;
  title_by_family: Record<string, Title>;
};

function lookupSkill(g: Glossary | null, name: string): Skill {
  return (g?.skill_by_name && g.skill_by_name[name]) || {
    id: name, name, blurb: `${name} is a tool or practice mentioned in a posting.`,
    why: "Check the JD snippet — there is no pre-written note for this name yet.", fallback: true,
  };
}
function lookupTitle(g: Glossary | null, family: string): Title {
  return (g?.title_by_family && g.title_by_family[family]) || {
    family, day_to_day: `A ${family} role, as titled in the posting. Open the job for the actual day-to-day work.`,
    maps: "Compare the fit breakdown with this posting. A written mapping will appear once this family is added to the glossary.",
    fallback: true,
  };
}

export function HoverCard({
  open, testId, className = "", children, card, as: Tag = "span",
}: {
  open?: boolean; testId?: string; className?: string; children: any; card: any; as?: any;
}) {
  const [on, setOn] = useState(!!open);
  const [pos, setPos] = useState({ top: 0, left: 0, flip: false });
  const anchor = useRef<HTMLElement | null>(null);
  const box = useRef<HTMLDivElement | null>(null);

  const place = () => {
    const a = anchor.current;
    if (!a) return;
    const r = a.getBoundingClientRect();
    const w = 360;
    const h = box.current?.offsetHeight || 240;
    let left = Math.min(Math.max(8, r.left), window.innerWidth - w - 8);
    let top = r.bottom + 8;
    let flip = false;
    if (top + h > window.innerHeight - 8 && r.top - 8 - h > 8) {
      top = r.top - 8 - h;
      flip = true;
    }
    setPos({ top, left, flip });
  };

  useLayoutEffect(() => {
    if (on || open) place();
  }, [on, open, card]);

  useEffect(() => {
    if (!(on || open)) return;
    const ev = () => place();
    window.addEventListener("scroll", ev, true);
    window.addEventListener("resize", ev);
    return () => {
      window.removeEventListener("scroll", ev, true);
      window.removeEventListener("resize", ev);
    };
  }, [on, open]);

  const show = on || !!open;
  return (
    <>
      <Tag
        ref={anchor}
        className={`hoverable ${className}`}
        data-testid={testId}
        tabIndex={0}
        onMouseEnter={() => { setOn(true); }}
        onMouseLeave={() => { setOn(false); }}
        onFocus={() => setOn(true)}
        onBlur={() => setOn(false)}
      >
        {children}
      </Tag>
      {show && typeof document !== "undefined" && createPortal(
        <div
          ref={box}
          className={`hover-card ${pos.flip ? "flip" : ""}`}
          data-testid={testId ? `${testId}-card` : "hover-card"}
          style={{ top: pos.top, left: pos.left }}
          onMouseEnter={() => setOn(true)}
          onMouseLeave={() => setOn(false)}
        >
          {card}
        </div>,
        document.body,
      )}
    </>
  );
}

export function SkillChip({
  name, glossary, extra, className = "", open, testId,
}: {
  name: string; glossary: Glossary | null; extra?: string; className?: string; open?: boolean; testId?: string;
}) {
  const s = lookupSkill(glossary, name);
  const card = (
    <>
      <div className="hc-kicker">{s.status ? `Your status: ${s.status}` : "Skill"}{s.group ? ` · ${s.group}` : ""}{s.fallback ? " · generic note" : ""}</div>
      <div className="hc-name">{s.name}</div>
      <p>{s.blurb}</p>
      <div className="hc-why"><b>Why it matters for you.</b> {s.why}</div>
      {extra && <div className="hc-extra">{extra}</div>}
    </>
  );
  return (
    <HoverCard open={open} testId={testId || `skill-${name}`} className={`skill-chip ${className}`} card={card}>
      {name}{extra ? ` · ${extra}` : ""}
    </HoverCard>
  );
}

export function TitleHover({
  title, family, glossary, children, open, testId, className = "",
}: {
  title: string; family?: string; glossary: Glossary | null; children?: any; open?: boolean; testId?: string; className?: string;
}) {
  const fam = family || title;
  const t = lookupTitle(glossary, fam);
  const card = (
    <>
      <div className="hc-kicker">Title family{t.fallback ? " · generic note" : ""}{t.n ? ` · ${t.n} in this list` : ""}</div>
      <div className="hc-name">{t.family}</div>
      {title && title !== t.family && <div className="hc-extra">This posting: {title}</div>}
      <p>{t.day_to_day}</p>
      {t.pay?.label && <div className="hc-pay">{t.pay.label}</div>}
      <div className="hc-why"><b>How your background maps.</b> {t.maps}</div>
    </>
  );
  return (
    <HoverCard open={open} testId={testId || `title-${fam}`} className={`title-hover ${className}`} card={card}>
      {children ?? title}
    </HoverCard>
  );
}

export function GlossaryPanel({
  glossary, open, onToggle, query, onQuery,
}: {
  glossary: Glossary | null; open: boolean; onToggle: () => void; query: string; onQuery: (s: string) => void;
}) {
  const q = query.trim().toLowerCase();
  const skills = (glossary?.skills || []).filter(s => !q || `${s.name} ${s.blurb} ${s.why}`.toLowerCase().includes(q));
  const titles = (glossary?.titles || []).filter(t => !q || `${t.family} ${t.day_to_day} ${t.maps} ${(t.examples || []).join(" ")}`.toLowerCase().includes(q));
  return (
    <div className="panel" data-testid="glossary-panel">
      <div className="bar-row">
        <h2 style={{ margin: 0 }}>Glossary</h2>
        <button onClick={onToggle} data-testid="glossary-toggle">{open ? "Hide glossary" : "Show glossary"}</button>
        {open && (
          <input
            type="search"
            data-testid="glossary-search"
            placeholder="Search skills and titles"
            value={query}
            onChange={e => onQuery(e.target.value)}
            style={{ flex: 1, minWidth: 180, font: "13px Inter,sans-serif", padding: "6px 8px", border: "1px solid var(--line)", borderRadius: 6 }}
          />
        )}
      </div>
      <div className="small muted" style={{ marginTop: 4 }}>
        Plain-English notes for every tool in the taxonomy and every title family in this list. Hover a skill chip or a job title anywhere on the dashboard for the same text. Typical pay is shown only from listed salaries already in the database.
      </div>
      {open && (
        <div className="glossary-grid" data-testid="glossary-body">
          <div>
            <h3>Skills ({skills.length})</h3>
            {skills.map(s => (
              <div className="gloss-item" key={s.name} data-testid={`gloss-skill-${s.name}`}>
                <div className="bar-row">
                  <span className={`chip ${s.status === "HAVE" ? "v-strong" : s.status === "PARTIAL" ? "v-possible" : "flag"}`}>{s.status || ""}</span>
                  <b>{s.name}</b>
                </div>
                <p>{s.blurb}</p>
                <p className="why"><b>Why it matters for you.</b> {s.why}</p>
              </div>
            ))}
            {!skills.length && <div className="muted small">No skills match that search.</div>}
          </div>
          <div>
            <h3>Title families ({titles.length})</h3>
            {titles.map(t => (
              <div className="gloss-item" key={t.family} data-testid={`gloss-title-${t.family}`}>
                <div className="bar-row">
                  <b>{t.family}</b>
                  <span className="muted small">{t.n_passing ?? 0} passing · {t.n ?? 0} in list{t.fallback ? " · generic note" : ""}</span>
                </div>
                <p>{t.day_to_day}</p>
                {t.pay?.label && <p className="pay">{t.pay.label}</p>}
                <p className="why"><b>How your background maps.</b> {t.maps}</p>
              </div>
            ))}
            {!titles.length && <div className="muted small">No titles match that search.</div>}
          </div>
        </div>
      )}
    </div>
  );
}
