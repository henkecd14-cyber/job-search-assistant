"use client";
import { useEffect, useMemo, useRef, useState, type ReactNode, type PointerEvent, type KeyboardEvent } from "react";
import { ChevronDown, ChevronUp, Columns3, Mail, ExternalLink } from "lucide-react";
import { FitBadge } from "./FitRing";
import { CompanyHover, type CompanyCard } from "./CompanyHover";

export const WIDTHS_KEY = "jobassist.colWidths";
export const HIDDEN_KEY = "jobassist.colHidden";
export const SORT_KEY = "jobassist.tableSort";
export const COLS_ONCE = "jobassist.colDefaults.v3";

export type ColId = "company" | "title" | "fit" | "pay" | "location" | "posted" | "contacted" | "email" | "apply" | "status" | "match" | "track";
export type SortDir = "asc" | "desc";
export type SortState = { key: ColId; dir: SortDir };

export type ColDef = {
  id: ColId;
  label: string;
  min: number;
  def: number;
  required?: boolean;
  numeric?: boolean;
  fixed?: boolean;
  sortable?: boolean;
  pinned?: "left";
};

export const TABLE_COLS: ColDef[] = [
  { id: "fit", label: "Fit", min: 56, def: 64, required: true, numeric: true, pinned: "left" },
  { id: "company", label: "Company", min: 80, def: 150, required: true },
  { id: "title", label: "Role", min: 120, def: 260, required: true },
  { id: "pay", label: "Salary", min: 72, def: 120, numeric: true },
  { id: "location", label: "Location", min: 64, def: 120 },
  { id: "posted", label: "Posted", min: 64, def: 96, numeric: true },
  { id: "contacted", label: "Contacted", min: 118, def: 140 },
  { id: "email", label: "Email", min: 44, def: 44, required: true, fixed: true, sortable: false },
  { id: "apply", label: "Apply", min: 44, def: 44, required: true, fixed: true, sortable: false },
  { id: "status", label: "Status", min: 72, def: 88 },
  { id: "match", label: "Match", min: 64, def: 80, numeric: true },
  { id: "track", label: "Track", min: 56, def: 72 },
];

/** Optional columns hidden until shown from the Columns menu. */
export const DEFAULT_HIDDEN: ColId[] = ["status", "match", "track"];

const DEFAULT_WIDTHS: Record<ColId, number> = Object.fromEntries(TABLE_COLS.map(c => [c.id, c.def])) as Record<ColId, number>;
const DEFAULT_SORT: SortState = { key: "fit", dir: "desc" };

function readJson<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return fallback;
    return JSON.parse(raw) as T;
  } catch { return fallback; }
}

export type SyncedTablePrefs = {
  widths: Record<ColId, number>;
  hidden: ColId[];
  sort: SortState;
  ready: boolean;
  onPatch: (partial: { widths?: Record<ColId, number>; hidden?: ColId[]; sort?: SortState }) => void;
};

export function useJobTablePrefs(sync?: SyncedTablePrefs) {
  const [widthsLocal, setWidthsLocal] = useState<Record<ColId, number>>(DEFAULT_WIDTHS);
  const [hiddenLocal, setHiddenLocal] = useState<ColId[]>([...DEFAULT_HIDDEN]);
  const [sortLocal, setSortLocal] = useState<SortState>(DEFAULT_SORT);
  const [readyLocal, setReadyLocal] = useState(false);

  useEffect(() => {
    if (sync) return;
    const w = { ...DEFAULT_WIDTHS, ...readJson<Partial<Record<ColId, number>>>(WIDTHS_KEY, {}) };
    const cleaned: Record<ColId, number> = { ...DEFAULT_WIDTHS };
    for (const c of TABLE_COLS) {
      const n = Number(w[c.id]);
      cleaned[c.id] = Number.isFinite(n) ? Math.max(c.min, Math.round(n)) : c.def;
    }
    setWidthsLocal(cleaned);
    const h = readJson<string[]>(HIDDEN_KEY, DEFAULT_HIDDEN).filter((id): id is ColId => TABLE_COLS.some(c => c.id === id && !c.required));
    setHiddenLocal(h);
    const so = readJson<SortState | null>(SORT_KEY, null);
    if (so && TABLE_COLS.some(c => c.id === so.key) && (so.dir === "asc" || so.dir === "desc")) setSortLocal(so);
    setReadyLocal(true);
  }, [sync]);

  useEffect(() => { if (!sync && readyLocal) localStorage.setItem(WIDTHS_KEY, JSON.stringify(widthsLocal)); }, [widthsLocal, readyLocal, sync]);
  useEffect(() => { if (!sync && readyLocal) localStorage.setItem(HIDDEN_KEY, JSON.stringify(hiddenLocal)); }, [hiddenLocal, readyLocal, sync]);
  useEffect(() => { if (!sync && readyLocal) localStorage.setItem(SORT_KEY, JSON.stringify(sortLocal)); }, [sortLocal, readyLocal, sync]);

  const widths = sync ? { ...DEFAULT_WIDTHS, ...sync.widths } : widthsLocal;
  const hidden = sync ? sync.hidden : hiddenLocal;
  const sort = sync ? sync.sort : sortLocal;
  const ready = sync ? sync.ready : readyLocal;

  const setWidth = (id: ColId, px: number, visual?: Record<ColId, number>) => {
    const col = TABLE_COLS.find(c => c.id === id);
    if (!col || col.fixed) return;
    const next: Record<ColId, number> = { ...widths };
    if (visual) {
      for (const [k, v] of Object.entries(visual)) {
        if (typeof v === "number" && Number.isFinite(v)) next[k as ColId] = v;
      }
    }
    next[id] = Math.max(col.min, Math.round(px));
    if (sync) sync.onPatch({ widths: next });
    else setWidthsLocal(next);
  };
  const resetWidths = () => {
    if (sync) sync.onPatch({ widths: { ...DEFAULT_WIDTHS } });
    else setWidthsLocal({ ...DEFAULT_WIDTHS });
  };
  const resetHidden = () => {
    if (sync) sync.onPatch({ hidden: [...DEFAULT_HIDDEN] });
    else setHiddenLocal([...DEFAULT_HIDDEN]);
  };
  const toggleCol = (id: ColId) => {
    const col = TABLE_COLS.find(c => c.id === id);
    if (!col || col.required || col.pinned) return;
    const next = hidden.includes(id) ? hidden.filter(x => x !== id) : [...hidden, id];
    if (sync) sync.onPatch({ hidden: next });
    else setHiddenLocal(next);
  };
  const applySort = (next: SortState) => {
    if (sync) sync.onPatch({ sort: next });
    else setSortLocal(next);
  };
  const toggleSort = (id: ColId) => {
    const col = TABLE_COLS.find(c => c.id === id);
    if (col && col.sortable === false) return;
    applySort(sort.key === id ? { key: id, dir: sort.dir === "desc" ? "asc" : "desc" } : { key: id, dir: col?.numeric ? "desc" : "asc" });
  };
  const pinned = TABLE_COLS.filter(c => c.pinned && !hidden.includes(c.id));
  const rest = TABLE_COLS.filter(c => !c.pinned && !hidden.includes(c.id));
  const visible = [...pinned, ...rest];
  return { widths, hidden, sort, setWidth, resetWidths, resetHidden, toggleCol, toggleSort, setSort: applySort, visible, ready };
}

export type TablePrefs = ReturnType<typeof useJobTablePrefs>;

function payValue(j: any): number | null {
  const unit = j.pay_unit === "hour" ? 2080 : 1;
  if (j.pay_max != null) return Number(j.pay_max) * unit;
  if (j.pay_min != null) return Number(j.pay_min) * unit;
  if (j.pay_estimate != null) return Number(j.pay_estimate);
  return null;
}

export function locationOf(j: any): string {
  const scope = j.remote_scope;
  if (scope === "us") return "Remote US";
  if (scope === "global") return "Remote (global)";
  if (scope === "non_us") return "Remote (non-US)";
  if (scope === "onsite") return j.location ? `On-site · ${j.location}` : "On-site";
  return (j.location || "").trim() ? `${j.location.trim()} · check location` : "Remote not stated: check location";
}

/** Compact posted date from a real stored value only. Never invents a date. */
export function postedOf(j: any): { label: string; sort: number | null; full: string } {
  const raw = j?.posted_at;
  if ((raw == null || raw === "") && j?.found_at) {
    const m = String(j.found_at).match(/^(\d{4})-(\d{2})-(\d{2})/);
    if (m) {
      const dt = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
      const d = dt.toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
      return { label: `Found ${d}`, sort: dt.getTime(), full: `No posted date published. First seen in your feed ${d}.` };
    }
  }
  if (raw == null || raw === "") return { label: "—", sort: null, full: "Posted date unknown" };
  const s = String(raw).trim();
  if (!s) return { label: "—", sort: null, full: "Posted date unknown" };
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (m) {
    const y = Number(m[1]), mo = Number(m[2]), d = Number(m[3]);
    const dt = new Date(Date.UTC(y, mo - 1, d));
    if (Number.isNaN(dt.getTime()) || dt.getUTCFullYear() !== y || dt.getUTCMonth() !== mo - 1 || dt.getUTCDate() !== d)
      return { label: "—", sort: null, full: "Posted date unknown" };
    const label = dt.toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
    return { label, sort: Date.UTC(y, mo - 1, d), full: dt.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" }) };
  }
  const dt = new Date(s);
  if (Number.isNaN(dt.getTime())) return { label: "—", sort: null, full: "Posted date unknown" };
  const label = dt.toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "America/New_York" });
  const full = dt.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "America/New_York" });
  return { label, sort: dt.getTime(), full };
}

function sortValue(j: any, key: ColId): string | number | null {
  if (key === "fit") return j.fit_score ?? null;
  if (key === "title") return j.title || "";
  if (key === "company") return j.company || "";
  if (key === "pay") return payValue(j);
  if (key === "match") {
    const n = j.n_tools ?? ((j.have || 0) + (j.partial || 0) + (j.gap || 0));
    if (!n) return j.have ?? 0;
    return (j.have ?? 0) / n;
  }
  if (key === "location") return locationOf(j);
  if (key === "posted") return postedOf(j).sort;
  if (key === "track") return j.track || "";
  if (key === "contacted") return j.contacted?.yes ? (j.contacted.date || "1") : "";
  if (key === "status") return j.status || "new";
  return null;
}

export function sortJobs<T extends { id: string }>(jobs: T[], sort: SortState): T[] {
  const dir = sort.dir === "asc" ? 1 : -1;
  return [...jobs].sort((a, b) => {
    const va = sortValue(a, sort.key);
    const vb = sortValue(b, sort.key);
    if (va == null && vb == null) return 0;
    if (va == null) return 1;
    if (vb == null) return -1;
    if (typeof va === "number" && typeof vb === "number") return (va - vb) * dir;
    return String(va).localeCompare(String(vb), undefined, { sensitivity: "base", numeric: true }) * dir;
  });
}

function measureAutoFit(wrap: HTMLElement, id: ColId, min: number) {
  const cells = wrap.querySelectorAll<HTMLElement>(`[data-col="${id}"]`);
  const probe = document.createElement("span");
  probe.style.cssText = "position:absolute;left:-9999px;top:0;white-space:nowrap;visibility:hidden;";
  document.body.appendChild(probe);
  let max = min;
  cells.forEach(el => {
    const cs = getComputedStyle(el);
    probe.style.font = cs.font;
    probe.style.letterSpacing = cs.letterSpacing;
    probe.style.fontWeight = cs.fontWeight;
    probe.textContent = el.getAttribute("data-full") || el.textContent || "";
    const pad = 28;
    max = Math.max(max, Math.ceil(probe.offsetWidth + pad));
  });
  probe.remove();
  return Math.min(max, 560);
}

export function ColumnMenu({ prefs }: { prefs: TablePrefs }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const on = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: Event) => { if ((e as any).key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", on);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", on); document.removeEventListener("keydown", onKey); };
  }, [open]);
  return (
    <div className="more-wrap" ref={box} data-testid="col-menu-wrap">
      <button type="button" className="btn ghost" data-testid="col-menu-btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(v => !v)}>
        <Columns3 size={14} /> Columns
      </button>
      {open && (
        <div className="more-menu col-menu" role="menu" data-testid="col-menu">
          {TABLE_COLS.map(c => {
            const shown = !prefs.hidden.includes(c.id);
            return (
              <label key={c.id} className="col-menu-item" role="menuitemcheckbox" aria-checked={shown} data-testid={`col-toggle-${c.id}`}>
                <input type="checkbox" checked={shown} disabled={!!c.required} onChange={() => prefs.toggleCol(c.id)} />
                {c.label}{c.pinned ? " (pinned)" : c.required ? " (required)" : ""}
              </label>
            );
          })}
          <button type="button" className="col-menu-item col-menu-action" data-testid="btn-reset-col-widths" onClick={() => { prefs.resetWidths(); setOpen(false); }}>
            Reset column widths
          </button>
        </div>
      )}
    </div>
  );
}


function postingUrl(url?: string | null): string | null {
  const u = (url || "").trim();
  if (!/^https?:\/\//i.test(u)) return null;
  try {
    const p = new URL(u);
    if (p.protocol !== "http:" && p.protocol !== "https:") return null;
    const host = p.hostname.toLowerCase();
    if (host === "mail.google.com" || host.endsWith(".mail.google.com")) return null;
    return u;
  } catch { return null; }
}

function mailtoHref(email: string, title?: string) {
  const q = title ? `?subject=${encodeURIComponent(title)}` : "";
  return `mailto:${email}${q}`;
}

function layoutWidths(cols: ColDef[], widths: Record<ColId, number>, avail: number, shrinkToFit = true) {
  const next = {} as Record<ColId, number>;
  let sum = 0;
  const flex: ColDef[] = [];
  for (const c of cols) {
    next[c.id] = Math.max(c.min, widths[c.id] ?? c.def);
    sum += next[c.id];
    if (!c.fixed) flex.push(c);
  }
  if (!(avail > 0)) return next;
  if (sum < avail) {
    // Default layout: Role absorbs leftover space. After a manual resize,
    // keep the user's widths so Role can be dragged narrower than the leftover.
    if (shrinkToFit) {
      const grow = flex.find(c => c.id === "title") || flex[0];
      if (grow) next[grow.id] += avail - sum;
    }
    return next;
  }
  if (!shrinkToFit) return next;
  let overflow = sum - avail;
  const rank = (c: ColDef) => {
    if (c.fixed) return 99;
    if (c.id === "title") return 8;
    if (c.id === "company") return 7;
    if (c.id === "fit") return 6;
    if (c.id === "contacted") return 5; // keep "Contacted" readable; shrink role/pay/location first
    return 0;
  };
  const order = [...flex].sort((a, b) => rank(a) - rank(b) || (next[b.id] - b.min) - (next[a.id] - a.min));
  for (const c of order) {
    if (overflow <= 0) break;
    const take = Math.min(next[c.id] - c.min, overflow);
    next[c.id] -= take;
    overflow -= take;
  }
  return next;
}


function RowEmail({ job }: { job: any }) {
  const email = typeof job.contact_email === "string" ? job.contact_email.trim() : "";
  const name = (job.contact_name || "").trim();
  if (!email || !email.includes("@")) {
    const company = String(job.company || "").replace(/^\(recruiter:\s*/i, "").replace(/\)$/, "");
    const href = `https://www.linkedin.com/search/results/people/?keywords=${encodeURIComponent(`${company} recruiter`)}`;
    const label = "No public email. Find a recruiter on LinkedIn";
    return (
      <a className="row-action muted" data-testid="btn-row-email" href={href} target="_blank" rel="noreferrer" title={label} aria-label={label}
        onClick={e => e.stopPropagation()}>
        <Mail size={14} aria-hidden />
      </a>
    );
  }
  const label = `${name ? `Email ${name}` : `Email ${email}`}${job.contact_source ? ` (${job.contact_source})` : ""}`;
  return (
    <a className="row-action" data-testid="btn-row-email" href={mailtoHref(email, job.title)} title={label} aria-label={label}
      onClick={e => e.stopPropagation()}>
      <Mail size={14} aria-hidden />
    </a>
  );
}

function RowContacted({ job, onOpen }: { job: any; onOpen?: () => void }) {
  const c = job.contacted || {};
  if (!c.yes) return <span className="muted" data-testid="contacted-no">No</span>;
  const href = /^https:\/\//i.test(String(c.link || "")) ? String(c.link) : null;
  const label = c.label || "Yes";
  const tip = href ? "Open the last contact" : "See contact history";
  if (href) {
    return (
      <a className="contacted-yes" data-testid="contacted-yes" href={href} target="_blank" rel="noreferrer" title={tip}
        onClick={e => e.stopPropagation()}>{label}</a>
    );
  }
  return (
    <button type="button" className="contacted-yes linklike" data-testid="contacted-yes" title={tip}
      onClick={e => { e.stopPropagation(); onOpen?.(); }}>{label}</button>
  );
}

function RowApply({ job }: { job: any }) {
  const href = postingUrl(job.apply_url || job.url);
  if (!href) {
    return (
      <button type="button" className="row-action" data-testid="btn-row-apply" disabled title="No application link on file" aria-label="No application link on file">
        <ExternalLink size={14} aria-hidden />
      </button>
    );
  }
  return (
    <a className="row-action" data-testid="btn-row-apply" href={href} target="_blank" rel="noopener noreferrer" title="Open application" aria-label={`Open application for ${job.title || "this job"}`}
      onClick={e => e.stopPropagation()}>
      <ExternalLink size={14} aria-hidden />
    </a>
  );
}

export function JobTable({
  jobs, selectedId, onOpen, renderPay, prefs, companies, onViewCompany,
}: {
  jobs: any[];
  selectedId?: string | null;
  onOpen: (id: string, focus?: boolean) => void;
  renderPay: (job: any) => ReactNode;
  prefs: TablePrefs;
  companies?: Record<string, CompanyCard>;
  onViewCompany?: (jobId: string) => void;
}) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const [availW, setAvailW] = useState(0);
  const allowShrink = useRef(true);
  const laid = layoutWidths(prefs.visible, prefs.widths, availW, allowShrink.current);

  useEffect(() => {
    const atDefault = TABLE_COLS.every(c => Math.abs((prefs.widths[c.id] ?? c.def) - c.def) <= 1);
    if (atDefault) allowShrink.current = true;
  }, [prefs.widths]);

  const laidRef = useRef(laid);
  laidRef.current = laid;
  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const measure = () => setAvailW(Math.floor(el.clientWidth));
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const drag = useRef<{ id: ColId; startX: number; startW: number; startLaid: Record<ColId, number> } | null>(null);
  const [dragging, setDragging] = useState<ColId | null>(null);
  const rows = useMemo(() => sortJobs(jobs, prefs.sort), [jobs, prefs.sort]);

  const setWidthRef = useRef(prefs.setWidth);
  setWidthRef.current = prefs.setWidth;
  useEffect(() => {
    const move = (e: globalThis.PointerEvent) => {
      if (!drag.current) return;
      const dx = e.clientX - drag.current.startX;
      setWidthRef.current(drag.current.id, drag.current.startW + dx, drag.current.startLaid);
    };
    const up = () => { drag.current = null; setDragging(null); };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
    };
  }, []);

  const startDrag = (id: ColId, e: PointerEvent<HTMLElement>) => {
    if (e.button != null && e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
    allowShrink.current = false;
    drag.current = { id, startX: e.clientX, startW: laidRef.current[id] ?? prefs.widths[id], startLaid: { ...laidRef.current } };
    setDragging(id);
  };

  const onHandleKey = (id: ColId, e: KeyboardEvent<HTMLElement>) => {
    const step = e.shiftKey ? 24 : 8;
    allowShrink.current = false;
    if (e.key === "ArrowRight") { e.preventDefault(); e.stopPropagation(); prefs.setWidth(id, (laidRef.current[id] ?? prefs.widths[id]) + step, laidRef.current); }
    if (e.key === "ArrowLeft") { e.preventDefault(); e.stopPropagation(); prefs.setWidth(id, (laidRef.current[id] ?? prefs.widths[id]) - step, laidRef.current); }
    if (e.key === "Home") { e.preventDefault(); e.stopPropagation(); const c = TABLE_COLS.find(x => x.id === id); if (c) prefs.setWidth(id, c.min); }
    if (e.key === "End") { e.preventDefault(); e.stopPropagation(); prefs.setWidth(id, Math.min(560, prefs.widths[id] * 1.5)); }
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault(); e.stopPropagation();
      if (wrapRef.current) prefs.setWidth(id, measureAutoFit(wrapRef.current, id, TABLE_COLS.find(c => c.id === id)!.min));
    }
  };

  const autoFit = (id: ColId) => {
    if (!wrapRef.current) return;
    allowShrink.current = false;
    prefs.setWidth(id, measureAutoFit(wrapRef.current, id, TABLE_COLS.find(c => c.id === id)!.min));
  };

  const total = prefs.visible.reduce((s, c) => s + laid[c.id], 0);

  const pretty = (st: string) => st.replaceAll("_", " ");

  return (
    <div className={`job-table-wrap ${dragging ? "is-resizing" : ""}`} ref={wrapRef} data-testid="job-table">
      <table className="job-table" style={{ width: total, minWidth: total }} role="presentation">
        <colgroup>
          {prefs.visible.map(c => <col key={c.id} style={{ width: laid[c.id] }} data-col-id={c.id} />)}
        </colgroup>
        <thead>
          <tr>
            {prefs.visible.map(c => {
              const active = prefs.sort.key === c.id;
              const sortable = c.sortable !== false;
              return (
                <th key={c.id} aria-sort={sortable ? (active ? (prefs.sort.dir === "asc" ? "ascending" : "descending") : "none") : undefined} data-col={c.id} data-full={c.label} style={{ width: laid[c.id] }} className={c.fixed ? "th-fixed" : c.pinned ? "th-pinned" : undefined}>
                  {sortable ? (
                    <button type="button" className={`th-sort ${active ? "on" : ""}`} data-testid={`th-sort-${c.id}`} onClick={() => prefs.toggleSort(c.id)}>
                      <span className="th-label">{c.label}</span>
                      <span className="th-arrow" aria-hidden>{active ? (prefs.sort.dir === "asc" ? <ChevronUp size={12} /> : <ChevronDown size={12} />) : <ChevronDown size={12} className="th-arrow-idle" />}</span>
                    </button>
                  ) : (
                    <span className="th-sort th-static" data-testid={`th-${c.id}`}>
                      <span className="th-label">{c.label}</span>
                    </span>
                  )}
                  {!c.fixed && (
                    <span
                      className={`col-resizer ${dragging === c.id ? "on" : ""}`}
                      role="separator"
                      aria-orientation="vertical"
                      aria-label={`Resize ${c.label} column. Arrow keys change the width, Enter auto-fits.`}
                      aria-valuemin={c.min}
                      aria-valuenow={prefs.widths[c.id]}
                      tabIndex={0}
                      data-testid={`col-resize-${c.id}`}
                      onPointerDown={e => startDrag(c.id, e)}
                      onDoubleClick={e => { e.preventDefault(); e.stopPropagation(); autoFit(c.id); }}
                      onKeyDown={e => onHandleKey(c.id, e)}
                    />
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody role="listbox" aria-label="Ranked opportunities" data-testid="job-feed">
          {rows.map((j, i) => {
            const selected = selectedId === j.id;
            const nTools = j.n_tools ?? ((j.have || 0) + (j.partial || 0) + (j.gap || 0));
            const match = nTools ? `${j.have ?? 0}/${nTools}` : `${j.have ?? 0}/–`;
            const cells: Record<ColId, { node: ReactNode; full: string }> = {
              fit: { node: <FitBadge score={j.fit_score || 0} size={24} animate={selected} playKey={selected ? j.id : `static:${j.id}`} />, full: String(j.fit_score ?? "") },
              title: { node: <>{j.stale && <span className="chip flag" style={{ marginRight: 4 }} title={`Posted ${j.age_days} days ago: may be closed`}>Stale</span>}{j.title}</>,
                       full: j.stale ? `${j.title} (posted ${j.age_days} days ago: may be closed)` : j.title },
              company: { node: (
                <CompanyHover company={j.company} card={companies?.[j.company]} onView={onViewCompany ? () => onViewCompany(j.id) : undefined}>
                  {j.is_staffing === true && <span className="chip staffing" style={{ marginRight: 4 }} title="Staffing agency or vendor listing. Direct employers rank higher.">Agency</span>}
                  {j.company}
                </CompanyHover>
              ), full: j.is_staffing === true ? `${j.company} (staffing agency / vendor)` : j.company },
              pay: { node: renderPay(j), full: "" },
              location: { node: locationOf(j), full: locationOf(j) },
              posted: { node: postedOf(j).label, full: postedOf(j).full },
              contacted: { node: <RowContacted job={j} onOpen={() => onOpen(j.id, true)} />, full: j.contacted?.yes ? `${j.contacted.label} (${j.contacted.source === "manual" ? "logged by you" : j.contacted.source === "status" ? "your status" : "from your sent mail"})` : "No contact found in your sent mail or log" },
              match: { node: match, full: nTools ? `${j.have ?? 0} of ${nTools} tools match` : match },
              track: { node: j.track || "—", full: j.track ? `Track ${j.track}` : "—" },
              status: { node: pretty(j.status || "new"), full: pretty(j.status || "new") },
              email: { node: <RowEmail job={j} />, full: j.contact_email ? `Email ${j.contact_name || j.contact_email}` : "No contact on file" },
              apply: { node: <RowApply job={j} />, full: postingUrl(j.apply_url || j.url) ? "Open application" : "No application link on file" },
            };
            return (
              <tr
                key={j.id}
                role="option"
                aria-selected={selected}
                tabIndex={selected || (!selectedId && i === 0) ? 0 : -1}
                className={selected ? "sel" : ""}
                data-testid="job-row"
                data-job-id={j.id}
                onClick={() => onOpen(j.id, true)}
                onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); onOpen(j.id, true); } }}
              >
                {prefs.visible.map(c => {
                  const cell = cells[c.id];
                  return (
                    <td key={c.id} className={`td-${c.id}${c.fixed ? " td-action" : ""}${c.pinned ? " td-pinned" : ""}`} data-col={c.id} data-full={cell.full} title={c.fixed ? undefined : (cell.full || undefined)}
                      onClick={c.fixed ? (e => e.stopPropagation()) : undefined}
                      onPointerDown={c.fixed ? (e => e.stopPropagation()) : undefined}
                      onKeyDown={c.fixed ? (e => e.stopPropagation()) : undefined}>
                      <div className="td-clip">{cell.node}</div>
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
