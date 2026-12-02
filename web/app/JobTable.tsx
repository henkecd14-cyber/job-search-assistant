"use client";
import { useEffect, useMemo, useRef, useState, type ReactNode, type PointerEvent, type KeyboardEvent } from "react";
import { ChevronDown, ChevronUp, Columns3 } from "lucide-react";
import { FitBadge } from "./FitRing";

export const WIDTHS_KEY = "jobassist.colWidths";
export const HIDDEN_KEY = "jobassist.colHidden";
export const SORT_KEY = "jobassist.tableSort";
export const COLS_ONCE = "jobassist.colDefaults.v2";

export type ColId = "fit" | "title" | "company" | "pay" | "location" | "match" | "track" | "status";
export type SortDir = "asc" | "desc";
export type SortState = { key: ColId; dir: SortDir };

export type ColDef = {
  id: ColId;
  label: string;
  min: number;
  def: number;
  required?: boolean;
  numeric?: boolean;
};

export const TABLE_COLS: ColDef[] = [
  { id: "fit", label: "Fit", min: 56, def: 64, required: true, numeric: true },
  { id: "title", label: "Role", min: 140, def: 260, required: true },
  { id: "company", label: "Company", min: 90, def: 140 },
  { id: "pay", label: "Salary", min: 100, def: 120, numeric: true },
  { id: "location", label: "Location", min: 90, def: 120 },
  { id: "status", label: "Status", min: 72, def: 88 },
  { id: "match", label: "Match", min: 64, def: 80, numeric: true },
  { id: "track", label: "Track", min: 56, def: 72 },
];

/** Optional columns hidden until shown from the Columns menu. */
export const DEFAULT_HIDDEN: ColId[] = ["match", "track"];

const DEFAULT_WIDTHS: Record<ColId, number> = Object.fromEntries(TABLE_COLS.map(c => [c.id, c.def])) as Record<ColId, number>;
const DEFAULT_SORT: SortState = { key: "fit", dir: "desc" };

function readJson<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return fallback;
    return JSON.parse(raw) as T;
  } catch { return fallback; }
}

export function useJobTablePrefs() {
  const [widths, setWidths] = useState<Record<ColId, number>>(DEFAULT_WIDTHS);
  const [hidden, setHidden] = useState<ColId[]>([]);
  const [sort, setSort] = useState<SortState>(DEFAULT_SORT);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const w = { ...DEFAULT_WIDTHS, ...readJson<Partial<Record<ColId, number>>>(WIDTHS_KEY, {}) };
    const cleaned: Record<ColId, number> = { ...DEFAULT_WIDTHS };
    for (const c of TABLE_COLS) {
      const n = Number(w[c.id]);
      cleaned[c.id] = Number.isFinite(n) ? Math.max(c.min, Math.round(n)) : c.def;
    }
    setWidths(cleaned);
    if (!localStorage.getItem(COLS_ONCE)) {
      // One-time: adopt the quieter six-column default, even if a previous layout was saved.
      localStorage.setItem(COLS_ONCE, "1");
      setHidden([...DEFAULT_HIDDEN]);
    } else {
      const h = readJson<string[]>(HIDDEN_KEY, DEFAULT_HIDDEN).filter((id): id is ColId => TABLE_COLS.some(c => c.id === id && !c.required));
      setHidden(h);
    }
    const s = readJson<SortState | null>(SORT_KEY, null);
    if (s && TABLE_COLS.some(c => c.id === s.key) && (s.dir === "asc" || s.dir === "desc")) setSort(s);
    setReady(true);
  }, []);

  useEffect(() => { if (ready) localStorage.setItem(WIDTHS_KEY, JSON.stringify(widths)); }, [widths, ready]);
  useEffect(() => { if (ready) localStorage.setItem(HIDDEN_KEY, JSON.stringify(hidden)); }, [hidden, ready]);
  useEffect(() => { if (ready) localStorage.setItem(SORT_KEY, JSON.stringify(sort)); }, [sort, ready]);

  const setWidth = (id: ColId, px: number) => {
    const col = TABLE_COLS.find(c => c.id === id);
    if (!col) return;
    setWidths(p => ({ ...p, [id]: Math.max(col.min, Math.round(px)) }));
  };
  const resetWidths = () => setWidths({ ...DEFAULT_WIDTHS });
  const resetHidden = () => setHidden([...DEFAULT_HIDDEN]);
  const toggleCol = (id: ColId) => {
    const col = TABLE_COLS.find(c => c.id === id);
    if (!col || col.required) return;
    setHidden(p => p.includes(id) ? p.filter(x => x !== id) : [...p, id]);
  };
  const toggleSort = (id: ColId) => {
    setSort(p => p.key === id ? { key: id, dir: p.dir === "desc" ? "asc" : "desc" } : { key: id, dir: TABLE_COLS.find(c => c.id === id)?.numeric ? "desc" : "asc" });
  };
  const visible = TABLE_COLS.filter(c => !hidden.includes(c.id));
  return { widths, hidden, sort, setWidth, resetWidths, resetHidden, toggleCol, toggleSort, setSort, visible, ready };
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
  return (j.location || "").trim() || "—";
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
  if (key === "track") return j.track || "";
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
                {c.label}{c.required ? " (required)" : ""}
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

export function JobTable({
  jobs, selectedId, onOpen, renderPay, prefs,
}: {
  jobs: any[];
  selectedId?: string | null;
  onOpen: (id: string, focus?: boolean) => void;
  renderPay: (job: any) => ReactNode;
  prefs: TablePrefs;
}) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const drag = useRef<{ id: ColId; startX: number; startW: number } | null>(null);
  const [dragging, setDragging] = useState<ColId | null>(null);
  const rows = useMemo(() => sortJobs(jobs, prefs.sort), [jobs, prefs.sort]);

  const setWidthRef = useRef(prefs.setWidth);
  setWidthRef.current = prefs.setWidth;
  useEffect(() => {
    const move = (e: globalThis.PointerEvent) => {
      if (!drag.current) return;
      const dx = e.clientX - drag.current.startX;
      setWidthRef.current(drag.current.id, drag.current.startW + dx);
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
    drag.current = { id, startX: e.clientX, startW: prefs.widths[id] };
    setDragging(id);
  };

  const onHandleKey = (id: ColId, e: KeyboardEvent<HTMLElement>) => {
    const step = e.shiftKey ? 24 : 8;
    if (e.key === "ArrowRight") { e.preventDefault(); e.stopPropagation(); prefs.setWidth(id, prefs.widths[id] + step); }
    if (e.key === "ArrowLeft") { e.preventDefault(); e.stopPropagation(); prefs.setWidth(id, prefs.widths[id] - step); }
    if (e.key === "Home") { e.preventDefault(); e.stopPropagation(); const c = TABLE_COLS.find(x => x.id === id); if (c) prefs.setWidth(id, c.min); }
    if (e.key === "End") { e.preventDefault(); e.stopPropagation(); prefs.setWidth(id, Math.min(560, prefs.widths[id] * 1.5)); }
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault(); e.stopPropagation();
      if (wrapRef.current) prefs.setWidth(id, measureAutoFit(wrapRef.current, id, TABLE_COLS.find(c => c.id === id)!.min));
    }
  };

  const autoFit = (id: ColId) => {
    if (!wrapRef.current) return;
    prefs.setWidth(id, measureAutoFit(wrapRef.current, id, TABLE_COLS.find(c => c.id === id)!.min));
  };

  const total = prefs.visible.reduce((s, c) => s + prefs.widths[c.id], 0);

  const pretty = (st: string) => st.replaceAll("_", " ");

  return (
    <div className={`job-table-wrap ${dragging ? "is-resizing" : ""}`} ref={wrapRef} data-testid="job-table">
      <table className="job-table" style={{ width: total, minWidth: total }} role="presentation">
        <colgroup>
          {prefs.visible.map(c => <col key={c.id} style={{ width: prefs.widths[c.id] }} data-col-id={c.id} />)}
        </colgroup>
        <thead>
          <tr>
            {prefs.visible.map(c => {
              const active = prefs.sort.key === c.id;
              return (
                <th key={c.id} aria-sort={active ? (prefs.sort.dir === "asc" ? "ascending" : "descending") : "none"} data-col={c.id} data-full={c.label} style={{ width: prefs.widths[c.id] }}>
                  <button type="button" className={`th-sort ${active ? "on" : ""}`} data-testid={`th-sort-${c.id}`} onClick={() => prefs.toggleSort(c.id)}>
                    <span className="th-label">{c.label}</span>
                    <span className="th-arrow" aria-hidden>{active ? (prefs.sort.dir === "asc" ? <ChevronUp size={12} /> : <ChevronDown size={12} />) : <ChevronDown size={12} className="th-arrow-idle" />}</span>
                  </button>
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
              title: { node: j.title, full: j.title },
              company: { node: j.company, full: j.company },
              pay: { node: renderPay(j), full: "" },
              location: { node: locationOf(j), full: locationOf(j) },
              match: { node: match, full: nTools ? `${j.have ?? 0} of ${nTools} tools match` : match },
              track: { node: j.track || "—", full: j.track ? `Track ${j.track}` : "—" },
              status: { node: pretty(j.status || "new"), full: pretty(j.status || "new") },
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
                    <td key={c.id} className={`td-${c.id}`} data-col={c.id} data-full={cell.full} title={cell.full || undefined}>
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
