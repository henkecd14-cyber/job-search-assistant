"use client";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";

export type CompanyCard = {
  name: string;
  display_name?: string | null;
  industry?: string | null;
  size?: string | null;
  hq?: string | null;
  website?: string | null;
  blurb?: string | null;
  funding?: string | null;
  glassdoor_rating?: number | null;
  glassdoor_reviews?: number | null;
  jobs?: number;
  best_fit?: number | null;
};

const DELAY = 300;

function safeHttp(url?: string | null): string | null {
  if (!url) return null;
  const u = url.trim();
  if (!/^https?:\/\//i.test(u)) return null;
  try { const parsed = new URL(u); if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null; return parsed.href; }
  catch { return null; }
}

export function CompanyHover({
  company, card, onView, children,
}: {
  company: string;
  card?: CompanyCard | null;
  onView?: () => void;
  children: ReactNode;
}) {
  const [on, setOn] = useState(false);
  const [pos, setPos] = useState({ top: 0, left: 0 });
  const anchor = useRef<HTMLSpanElement | null>(null);
  const box = useRef<HTMLDivElement | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const clear = () => { if (timer.current) { clearTimeout(timer.current); timer.current = null; } };
  const show = () => { clear(); timer.current = setTimeout(() => setOn(true), DELAY); };
  const hide = () => { clear(); setOn(false); };

  const place = () => {
    const a = anchor.current;
    if (!a) return;
    const r = a.getBoundingClientRect();
    const w = 320;
    const h = box.current?.offsetHeight || 200;
    const left = Math.min(Math.max(8, r.left), window.innerWidth - w - 8);
    let top = r.bottom + 8;
    if (top + h > window.innerHeight - 8 && r.top - 8 - h > 8) top = r.top - 8 - h;
    setPos({ top, left });
  };

  useLayoutEffect(() => { if (on) place(); }, [on, card]);
  useEffect(() => {
    if (!on) return;
    const ev = () => place();
    window.addEventListener("scroll", ev, true);
    window.addEventListener("resize", ev);
    return () => { window.removeEventListener("scroll", ev, true); window.removeEventListener("resize", ev); };
  }, [on]);
  useEffect(() => () => clear(), []);

  const site = safeHttp(card?.website);
  const name = (card?.display_name || company || "").trim();
  const hasFacts = !!(card && (card.industry || card.size || card.hq || site || card.blurb || card.funding || card.glassdoor_rating));
  const jobs = card?.jobs;
  const best = card?.best_fit;

  return (
    <>
      <span
        ref={anchor}
        className="co-hover"
        tabIndex={0}
        data-testid="company-hover"
        onMouseEnter={show}
        onMouseLeave={hide}
        onFocus={show}
        onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget as Node) && !box.current?.contains(e.relatedTarget as Node)) hide(); }}
      >
        {children}
      </span>
      {on && typeof document !== "undefined" && createPortal(
        <div
          ref={box}
          className="hover-card company-card"
          data-testid="company-hover-card"
          style={{ top: pos.top, left: pos.left, width: 320 }}
          onMouseEnter={() => { clear(); setOn(true); }}
          onMouseLeave={hide}
        >
          <div className="hc-kicker">Company</div>
          <div className="hc-name">{name || "—"}</div>
          {hasFacts && (
            <dl className="co-facts">
              {card?.industry && <><dt>Industry</dt><dd>{card.industry}</dd></>}
              {card?.size && <><dt>Size</dt><dd>{card.size}</dd></>}
              {card?.hq && <><dt>HQ</dt><dd>{card.hq}</dd></>}
              {card?.glassdoor_rating != null && <><dt>Glassdoor</dt><dd>{Number(card.glassdoor_rating).toFixed(1)} / 5{card.glassdoor_reviews ? ` · ${card.glassdoor_reviews.toLocaleString("en-US")} reviews` : ""}</dd></>}
              {site && <><dt>Website</dt><dd><a href={site} target="_blank" rel="noreferrer" onClick={e => e.stopPropagation()}>{site.replace(/^https?:\/\//i, "").replace(/\/$/, "")}</a></dd></>}
            </dl>
          )}
          {card?.blurb && <p className="co-blurb">{card.blurb}</p>}
          {card?.funding && <p className="co-blurb small muted">{card.funding}</p>}
          {(jobs != null || best != null) && (
            <div className="hc-extra">
              {jobs != null ? `${jobs} job${jobs === 1 ? "" : "s"} in your list` : ""}
              {best != null ? `${jobs != null ? " · " : ""}best fit ${Number(best).toFixed(1)}` : ""}
            </div>
          )}
          {onView && (
            <button type="button" className="co-view" data-testid="company-view-link" onClick={e => { e.preventDefault(); e.stopPropagation(); hide(); onView(); }}>
              View company
            </button>
          )}
          {!hasFacts && !card?.blurb && (
            <p className="small muted" style={{ margin: "6px 0 0" }}>No public company details found yet.</p>
          )}
        </div>,
        document.body,
      )}
    </>
  );
}
