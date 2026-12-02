"use client";
import { useCallback, useEffect, useRef, useState } from "react";

export const UI_PREFS_KEY = "jobassist.uiPrefs";
export const UI_PREFS_USER = "christina";

export type UiView = "table" | "cards";
export type UiSort = { key: string; dir: "asc" | "desc" };
export type UiFilters = {
  track: string; status: string; source: string; q: string; passed: string; gap: string; employer: string;
  inbox: string; contacted: string;
};

export type UiPrefs = {
  view: UiView;
  hidden: string[];
  widths: Record<string, number>;
  sort: UiSort;
  filters: UiFilters;
  theme: "dark" | "light";
  sidebarCollapsed: boolean;
  tab: string;
  nav: "jobs" | "gaps" | "saved";
  sel: string | null;
  [key: string]: unknown;
};

export const DEFAULT_UI_PREFS: UiPrefs = {
  view: "table",
  hidden: ["status", "match", "track"],
  widths: {
    company: 150, title: 260, fit: 64, pay: 120, location: 120, posted: 96, contacted: 140,
    email: 44, apply: 44, status: 88, match: 80, track: 72,
  },
  sort: { key: "fit", dir: "desc" },
  filters: { track: "", status: "", source: "", q: "", passed: "1", gap: "", employer: "", inbox: "", contacted: "" },
  theme: "dark",
  sidebarCollapsed: true,
  tab: "fit",
  nav: "jobs",
  sel: null,
};

const REQUIRED = new Set(["fit", "company", "title", "email", "apply"]);
const HIDABLE = new Set(["pay", "location", "posted", "contacted", "status", "match", "track"]);

function asRecord(v: unknown): Record<string, unknown> {
  return v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : {};
}

export function mergeUiPrefs(...layers: Array<unknown>): UiPrefs {
  const out: UiPrefs = {
    ...DEFAULT_UI_PREFS,
    hidden: [...DEFAULT_UI_PREFS.hidden],
    widths: { ...DEFAULT_UI_PREFS.widths },
    sort: { ...DEFAULT_UI_PREFS.sort },
    filters: { ...DEFAULT_UI_PREFS.filters },
  };
  for (const layer of layers) {
    const L = asRecord(layer);
    if (!Object.keys(L).length) continue;
    if (L.widths && typeof L.widths === "object") {
      const w = L.widths as Record<string, unknown>;
      for (const [k, v] of Object.entries({ ...out.widths, ...w })) {
        const n = Number(v);
        out.widths[k] = Number.isFinite(n) ? Math.max(44, Math.round(n)) : (DEFAULT_UI_PREFS.widths[k] ?? 80);
      }
    }
    if (Array.isArray(L.hidden)) {
      out.hidden = (L.hidden as unknown[]).filter((x): x is string => typeof x === "string" && HIDABLE.has(x) && !REQUIRED.has(x));
    }
    if (L.sort && typeof L.sort === "object") {
      const s = L.sort as UiSort;
      if (s.key && s.dir && !REQUIRED.has(s.key) || (s.key && s.key !== "email" && s.key !== "apply")) {
        if ((s.dir === "asc" || s.dir === "desc") && typeof s.key === "string") out.sort = { key: s.key, dir: s.dir };
      }
    }
    if (L.filters && typeof L.filters === "object") {
      const f = L.filters as Record<string, unknown>;
      out.filters = { ...out.filters };
      for (const k of Object.keys(out.filters) as (keyof UiFilters)[]) {
        if (k in f && f[k] != null) out.filters[k] = String(f[k]);
      }
    }
    if (L.view === "cards" || L.view === "table") out.view = L.view;
    if (L.theme === "light" || L.theme === "dark") out.theme = L.theme;
    if (typeof L.sidebarCollapsed === "boolean") out.sidebarCollapsed = L.sidebarCollapsed;
    if (typeof L.tab === "string" && L.tab) out.tab = ({ overview: "fit", xray: "fit", evidence: "fit", warnings: "fit", timeline: "prep", role: "fit", interview: "prep" } as Record<string, string>)[L.tab] || L.tab;
    // Ranked Feed and Queue merged into one "jobs" list; "queue" becomes the Not reviewed filter.
    if (L.nav === "queue") { out.nav = "jobs"; out.filters = { ...out.filters, inbox: "unreviewed" }; }
    else if (L.nav === "feed" || L.nav === "jobs") out.nav = "jobs";
    else if (L.nav === "gaps" || L.nav === "saved") out.nav = L.nav;
    if (L.sel === null || typeof L.sel === "string") out.sel = L.sel ? L.sel : null;
    for (const [k, v] of Object.entries(L)) {
      if (!(k in DEFAULT_UI_PREFS)) (out as Record<string, unknown>)[k] = v;
    }
  }
  return out;
}

export function readUiPrefsCache(): UiPrefs | null {
  if (typeof localStorage === "undefined") return null;
  try {
    const raw = localStorage.getItem(UI_PREFS_KEY);
    if (raw) return mergeUiPrefs(JSON.parse(raw));
  } catch { /* ignore */ }
  // One-time lift of older fragmented keys into the new blob (does not force new hidden/view).
  try {
    const bits: Record<string, unknown> = {};
    const w = localStorage.getItem("jobassist.colWidths");
    const h = localStorage.getItem("jobassist.colHidden");
    const s = localStorage.getItem("jobassist.tableSort");
    const v = localStorage.getItem("jobassist.view");
    const theme = localStorage.getItem("jobassist.theme");
    const side = localStorage.getItem("jobassist.sidebarCollapsed");
    const tab = localStorage.getItem("jobassist.ws.tab");
    const gap = localStorage.getItem("jobassist.ws.gap");
    const sel = localStorage.getItem("jobassist.ws.sel");
    if (w) bits.widths = JSON.parse(w);
    if (h) bits.hidden = JSON.parse(h);
    if (s) bits.sort = JSON.parse(s);
    if (v === "cards" || v === "table") bits.view = v;
    if (theme === "light" || theme === "dark") bits.theme = theme;
    if (side === "0" || side === "1") bits.sidebarCollapsed = side === "1";
    if (tab) bits.tab = tab;
    if (sel) bits.sel = sel;
    if (gap) bits.filters = { ...DEFAULT_UI_PREFS.filters, gap };
    if (!Object.keys(bits).length) return null;
    return mergeUiPrefs(bits);
  } catch {
    return null;
  }
}

export function writeUiPrefsCache(prefs: UiPrefs) {
  try {
    localStorage.setItem(UI_PREFS_KEY, JSON.stringify(prefs));
    // Keep legacy keys in sync so older screenshots/scripts still work.
    localStorage.setItem("jobassist.colWidths", JSON.stringify(prefs.widths));
    localStorage.setItem("jobassist.colHidden", JSON.stringify(prefs.hidden));
    localStorage.setItem("jobassist.tableSort", JSON.stringify(prefs.sort));
    localStorage.setItem("jobassist.view", prefs.view);
    localStorage.setItem("jobassist.theme", prefs.theme);
    localStorage.setItem("jobassist.sidebarCollapsed", prefs.sidebarCollapsed ? "1" : "0");
    if (prefs.tab) localStorage.setItem("jobassist.ws.tab", prefs.tab);
    if (prefs.sel) localStorage.setItem("jobassist.ws.sel", prefs.sel);
    else localStorage.removeItem("jobassist.ws.sel");
    if (prefs.filters?.gap) localStorage.setItem("jobassist.ws.gap", prefs.filters.gap);
    else localStorage.removeItem("jobassist.ws.gap");
  } catch { /* ignore */ }
}

async function api(path: string, body?: unknown) {
  const r = await fetch(`/api/${path}`, {
    method: body !== undefined ? "POST" : "GET",
    headers: { "content-type": "application/json" },
    body: body !== undefined ? JSON.stringify(body) : undefined,
    cache: "no-store",
  });
  if (!r.ok) throw new Error(`${path} ${r.status}`);
  return r.json();
}

export async function fetchUiPrefs() {
  return api("ui-prefs") as Promise<{ prefs: UiPrefs; seeded: boolean; updated_at: string | null }>;
}

export async function saveUiPrefs(prefs: UiPrefs, replace = false) {
  return api("ui-prefs", { prefs, user_id: UI_PREFS_USER, replace }) as Promise<{ prefs: UiPrefs; seeded: boolean }>;
}

export function useUiPrefs() {
  const [prefs, setPrefs] = useState<UiPrefs>(DEFAULT_UI_PREFS);
  const [ready, setReady] = useState(false);
  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pending = useRef<UiPrefs | null>(null);
  const readyRef = useRef(false);

  const flush = useCallback((next?: UiPrefs) => {
    const blob = next || pending.current;
    if (!blob) return;
    pending.current = null;
    saveUiPrefs(blob).catch(() => { /* offline: cache already written */ });
  }, []);

  const schedule = useCallback((next: UiPrefs) => {
    pending.current = next;
    writeUiPrefsCache(next);
    if (saveTimer.current) clearTimeout(saveTimer.current);
    saveTimer.current = setTimeout(() => flush(next), 400);
  }, [flush]);

  const patch = useCallback((partial: Record<string, unknown>) => {
    setPrefs(p => {
      const n = mergeUiPrefs(p, partial);
      writeUiPrefsCache(n);
      if (!readyRef.current) return n;
      // Width drags are debounced; view / hidden / sort / filters flush immediately.
      const immediate = ["view", "hidden", "sort", "filters", "theme", "nav"].some(k => k in partial);
      if (immediate) {
        if (saveTimer.current) clearTimeout(saveTimer.current);
        pending.current = n;
        flush(n);
      } else {
        schedule(n);
      }
      return n;
    });
  }, [schedule, flush]);

  const replaceWith = useCallback((next: UiPrefs) => {
    const n = mergeUiPrefs(next);
    setPrefs(n);
    writeUiPrefsCache(n);
    if (saveTimer.current) clearTimeout(saveTimer.current);
    pending.current = n;
    flush(n);
  }, [flush]);

  useEffect(() => {
    const cached = readUiPrefsCache();
    if (cached) setPrefs(cached);
    let cancel = false;
    (async () => {
      try {
        const r = await fetchUiPrefs();
        if (cancel) return;
        if (r.seeded) {
          const m = mergeUiPrefs(r.prefs);
          setPrefs(m);
          writeUiPrefsCache(m);
        } else if (cached) {
          const m = mergeUiPrefs(cached);
          setPrefs(m);
          writeUiPrefsCache(m);
          await saveUiPrefs(m);
        } else {
          const m = mergeUiPrefs({});
          setPrefs(m);
          writeUiPrefsCache(m);
        }
      } catch {
        if (!cancel) {
          const m = mergeUiPrefs(cached || {});
          setPrefs(m);
          writeUiPrefsCache(m);
        }
      } finally {
        if (!cancel) {
          readyRef.current = true;
          setReady(true);
        }
      }
    })();
    const onHide = () => flush();
    window.addEventListener("pagehide", onHide);
    document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") onHide(); });
    return () => {
      cancel = true;
      window.removeEventListener("pagehide", onHide);
      if (saveTimer.current) clearTimeout(saveTimer.current);
      flush();
    };
  }, [flush]);

  return { prefs, ready, patch, replaceWith, flush };
}
