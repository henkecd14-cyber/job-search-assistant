"use client";
import { useEffect, useRef, useState } from "react";
import {
  BookOpen, Bookmark, BookmarkCheck, Clock, CloudDownload, Database, Download, Funnel, Gauge,
  Inbox, Info, ListChecks, Menu, Moon, PauseCircle, PanelLeft, Radar,
  RefreshCw, ScanSearch, Search, Settings as SettingsIcon, SlidersHorizontal,
  Sun, X, Zap,
} from "lucide-react";
import { GlossaryPanel, SkillChip, TitleHover, type Glossary } from "./Glossary";
import { CoachPanel } from "./Coach";
import { FitBadge, FitRing } from "./FitRing";
import { EvidenceTab } from "./Evidence";
import { FitXrayTab } from "./FitXray";
import { OutreachStudio } from "./OutreachStudio";
import { AiUsage } from "./AiUsage";
import { TimelineTab } from "./Timeline";
import { WarningsTab } from "./Warnings";
import { JobTable, ColumnMenu, useJobTablePrefs, sortJobs, WIDTHS_KEY, HIDDEN_KEY, SORT_KEY, locationOf } from "./JobTable";
import { Fold } from "./Fold";

type Job = {
  id: string; title: string; company: string; location: string; remote_scope: string; employment: string;
  pay_min: number | null; pay_max: number | null; pay_unit: string | null; track: string; filter_pass: boolean; fit_score: number;
  sources: string[]; status: string; url: string; posted_at: string; have: number; partial: number; gap: number;
  verdict?: string; sent_to_me: boolean; flags: string[]; on_watchlist?: boolean;
  watchlist_boost?: number | null; watchlist_term?: string | null;
  pay_estimate?: number | null; pay_estimate_n?: number | null; follow_up_on?: string | null; title_family?: string;
  skills?: string[]; gap_skills?: string[]; is_staffing?: boolean | null; n_tools?: number | null;
};
type Detail = Job & { description: string; fit: any; filter_flags: any[]; history: any[]; sightings: any[];
  follow_up_note?: string | null; recruiters?: any[] };
type Settings = { min_annual: number; min_hourly: number; remote_only: boolean; tracks: string[]; pay_unknown: string; watchlist: string[] };
type Tab = "overview" | "xray" | "evidence" | "timeline" | "warnings" | "prep" | "outreach";
type NavId = "feed" | "queue" | "gaps" | "saved";
type ViewMode = "cards" | "table";

const STATUSES = ["new", "sent_to_me", "viewed", "interested", "drafted", "applied", "interview", "offer", "rejected", "skipped"];
const STATUS_MAIN = ["new", "interested", "skipped", "applied", "interview", "offer"];
const STATUS_MORE = ["sent_to_me", "viewed", "drafted", "rejected"];
const prettyStatus = (st: string) => st.replaceAll("_", " ");
const shortSkill = (s: string) => s.split(" / ")[0].split(" (")[0];

const STATUS_HELP: Record<string, string> = {
  new: "Just found. You haven't looked at it yet.",
  sent_to_me: "This one arrived in your Dice email (recruiter or alert).",
  viewed: "You opened it. No decision yet.",
  interested: "You want to pursue it. Drafts start from here. Nothing is sent. Shortcut: S.",
  drafted: "A draft exists for you to edit. The assistant never sends it.",
  applied: "You applied yourself. The assistant never sets this for you.",
  interview: "You have an interview scheduled.",
  offer: "You received an offer.",
  rejected: "They declined, or you decided against it after applying.",
  skipped: "Not for you. Stays in your tracker so it won't keep asking. Shortcut: X.",
};
const FIT_HELP: Record<string, string> = {
  skills: "40% of the score. How many tools in the posting you already have, versus gaps.",
  semantic: "30%. How close the posting is to your resume and recent builds (local embeddings, not an API).",
  title: "20%. How well the job title matches track A (AI engineering) or B (Geneva / APX / Addepar).",
  pay: "10%. Full credit if it's well above your minimum, partial if it meets the floor, half if pay isn't listed.",
};
const SRC_LABEL: Record<string, string> = { dice: "Dice", dice_gmail: "Dice email", hn: "Hacker News", wellfound: "Wellfound", linkedin: "LinkedIn", efc: "eFinancialCareers" };
const TABS: { id: Tab; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "xray", label: "Fit X-ray" },
  { id: "evidence", label: "Evidence" },
  { id: "timeline", label: "Timeline" },
  { id: "warnings", label: "Warnings" },
  { id: "prep", label: "Prep" },
  { id: "outreach", label: "Outreach" },
];
const TAB_ALIASES: Record<string, Tab> = { company: "overview", role: "overview", interview: "prep", prep: "prep", evidence: "evidence", outreach: "outreach", overview: "overview", xray: "xray", timeline: "timeline", warnings: "warnings", friction: "warnings" };
const LS = { sel: "jobassist.ws.sel", gap: "jobassist.ws.gap", tab: "jobassist.ws.tab" };
const WS_KEYS = [LS.sel, LS.gap, LS.tab, "jobassist.warnExpanded", "jobassist.timeline", "jobassist.view", WIDTHS_KEY, HIDDEN_KEY, SORT_KEY];
const VIEW_KEY = "jobassist.view";
const VIEW_ONCE = "jobassist.viewListDefault.v1";
const fit1 = (n: number | null | undefined) => (n == null ? "n/a" : Number(n).toFixed(1));

const api = (p: string, body?: any) =>
  fetch(`/api/${p}`, body ? { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) } : { cache: "no-store" }).then(async r => {
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error((data && (data.detail || data.message)) || r.statusText || "Request failed");
    return data;
  });

function payRange(j: { pay_min?: number | null; pay_max?: number | null; pay_unit?: string | null; pay_estimate?: number | null; pay_estimate_n?: number | null }) {
  const hourly = j.pay_unit === "hour";
  const fmt = (n: number) => hourly ? `$${Math.round(n)}` : `$${Math.round(n).toLocaleString("en-US")}`;
  const compact = (n: number) => hourly ? `$${Math.round(n)}` : `$${Math.round(n / 1000)}k`;
  const unit = hourly ? "/ hr" : "/ yr";
  if (j.pay_min != null && j.pay_max != null && j.pay_min !== j.pay_max)
    return { text: `${compact(j.pay_min)}–${compact(j.pay_max)} ${unit}`, kind: "listed" as const, full: `${fmt(j.pay_min)} – ${fmt(j.pay_max)} ${unit}` };
  if (j.pay_max != null) return { text: `${compact(j.pay_max)} ${unit}`, kind: "listed" as const, full: `${fmt(j.pay_max)} ${unit}` };
  if (j.pay_min != null) return { text: `${compact(j.pay_min)}+ ${unit}`, kind: "listed" as const, full: `${fmt(j.pay_min)}+ ${unit}` };
  if (j.pay_estimate)
    return { text: `~$${Math.round(j.pay_estimate / 1000)}k / yr`, kind: "estimate" as const, extra: j.pay_estimate_n ? `Estimate from ${j.pay_estimate_n} similar roles` : "Estimate" };
  return { text: "Pay unlisted · Ask recruiter", kind: "unlisted" as const };
}

function componentPct(fit: any, key: string): number | null {
  const v = fit?.components?.[key];
  if (v == null) return null;
  const n = Number(v);
  if (!Number.isFinite(n)) return null;
  return Math.round(n * 100);
}
function compCaption(key: string, pct: number) {
  if (key === "skills") return pct >= 80 ? "Strong alignment" : pct >= 65 ? "Solid tool overlap" : "Gaps to close";
  if (key === "semantic") return pct >= 80 ? "High overlap" : pct >= 65 ? "Good overlap" : "Partial overlap";
  if (key === "title") return pct >= 80 ? "Excellent fit" : pct >= 65 ? "Clear track match" : "Loose title match";
  if (key === "pay") return pct >= 80 ? "Meets your floor" : pct >= 50 ? "Near your floor" : "Below or unlisted";
  return "";
}
function trackShort(s: Settings) {
  const t = (s.tracks || []).filter(x => x === "A" || x === "B");
  if (t.includes("A") && t.includes("B")) return "Tracks A+B";
  if (t.includes("A")) return "Track A";
  if (t.includes("B")) return "Track B";
  return "All tracks";
}
function filterLabel(s: Settings) {
  const payBit = `$${Math.round(s.min_annual / 1000)}k or $${s.min_hourly}/hr+`;
  const remote = s.remote_only ? "Remote US" : "Remote not required";
  return `${remote}, ${payBit}, ${trackShort(s)}`;
}
function filterChipLabel(s: Settings) {
  const t = (s.tracks || []).filter(x => x === "A" || x === "B");
  const tracks = t.includes("A") && t.includes("B") ? "A+B" : t.includes("A") ? "A" : t.includes("B") ? "B" : "All";
  return `${tracks} · pay≥$${Math.round(s.min_annual / 1000)}k`;
}
function remoteLabel(scope?: string) {
  if (scope === "us") return "Remote US";
  if (scope === "global") return "Remote (global)";
  if (scope === "non_us") return "Remote (non-US)";
  if (scope === "onsite") return "On-site";
  return null;
}
function postedLabel(iso?: string) {
  if (!iso) return null;
  const m = String(iso).match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (m) {
    const dt = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
    return "Posted " + dt.toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
  }
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  return "Posted " + d.toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "America/New_York" });
}
function formatWhen(iso?: string | null) {
  if (!iso) return null;
  const d = new Date(iso.replace(" ", "T"));
  if (Number.isNaN(d.getTime())) return null;
  const tz = "America/New_York";
  const sameDay = d.toLocaleDateString("en-US", { timeZone: tz }) === new Date().toLocaleDateString("en-US", { timeZone: tz });
  return d.toLocaleString("en-US", sameDay
    ? { timeZone: tz, hour: "numeric", minute: "2-digit" }
    : { timeZone: tz, month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function Tip({ text, children, testId, as: Tag = "span", className = "", show = false, ...rest }: any) {
  return (
    <Tag className={`tip ${show ? "show" : ""} ${className}`} data-tip={text} data-testid={testId} tabIndex={0} aria-label={undefined} {...rest}>
      {children}
      {typeof text === "string" && text && <span className="sr-only"> ({text})</span>}
    </Tag>
  );
}
function Seg({ options, value, onChange, testId }: { options: { value: string; label: string }[]; value: string; onChange: (v: string) => void; testId?: string }) {
  return (
    <div className="seg" role="tablist" data-testid={testId}>
      {options.map(o => (
        <button key={o.value} type="button" aria-pressed={value === o.value} className={value === o.value ? "on" : ""} onClick={() => onChange(o.value)}>{o.label}</button>
      ))}
    </div>
  );
}
function StatusSeg({ value, onChange, testId, includeAll = false }: { value: string; onChange: (v: string) => void; testId?: string; includeAll?: boolean }) {
  const [more, setMore] = useState(false);
  const main = [
    ...(includeAll ? [{ value: "", label: "Any status" }] : []),
    ...STATUS_MAIN.map(st => ({ value: st, label: prettyStatus(st) })),
  ];
  const extra = STATUS_MORE.map(st => ({ value: st, label: prettyStatus(st) }));
  const inMore = STATUS_MORE.includes(value);
  return (
    <div className="flex items-center gap-1 flex-wrap" data-testid={testId}>
      <Seg value={inMore ? "__more__" : value} onChange={v => { setMore(false); onChange(v); }} options={main} />
      <div className="more-wrap">
        <button type="button" className={`btn ghost`} style={{ padding: "4px 10px", fontSize: 12 }}
          aria-expanded={more} data-testid={testId ? `${testId}-more` : undefined}
          onClick={() => setMore(v => !v)}>
          {inMore ? prettyStatus(value) : "More"}
        </button>
        {more && (
          <div className="more-menu" data-testid={testId ? `${testId}-menu` : "status-more-menu"}>
            {extra.map(o => (
              <button key={o.value} type="button" className={value === o.value ? "on" : ""} onClick={() => { onChange(o.value); setMore(false); }}>{o.label}</button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
function PayChip({ job }: { job: Parameters<typeof payRange>[0] }) {
  const p = payRange(job);
  const cls = p.kind === "unlisted" ? "pay-unlisted" : p.kind === "estimate" ? "pay-estimate" : "pay-listed";
  return <span className={`chip ${cls}`} title={p.kind === "estimate" ? p.extra : p.kind === "unlisted" ? "Pay was not listed on the posting" : (p.full || p.text)}>{p.text}{p.kind === "estimate" ? " · est." : ""}</span>;
}

export default function Page() {
  const [health, setHealth] = useState<any>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [sel, setSel] = useState<Detail | null>(null);
  const [f, setF] = useState({ track: "", status: "", source: "", q: "", passed: "1", gap: "", employer: "" });
  const [run, setRun] = useState<any>(null);
  const [dec, setDec] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState("");
  const [flash, setFlash] = useState("");
  const [loadError, setLoadError] = useState("");
  const [loading, setLoading] = useState(true);
  const [showHow, setShowHow] = useState(false);
  const [showNotes, setShowNotes] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [showMatrix, setShowMatrix] = useState(false);
  const [showReview, setShowReview] = useState(false);
  const [showSearch, setShowSearch] = useState(false);
  const [searchQ, setSearchQ] = useState("");
  const [searchIdx, setSearchIdx] = useState(0);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [form, setForm] = useState<Settings | null>(null);
  const [gaps, setGaps] = useState<any>(null);
  const [digestMsg, setDigestMsg] = useState("");
  const [tipCol, setTipCol] = useState<string | null>(null);
  const [glossary, setGlossary] = useState<Glossary | null>(null);
  const [showGlossary, setShowGlossary] = useState(false);
  const [glossQ, setGlossQ] = useState("");
  const [coach, setCoach] = useState<any>(null);
  const [coachBusy, setCoachBusy] = useState("");
  const [openCard, setOpenCard] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("overview");
  const [dark, setDark] = useState(false);
  const [nav, setNav] = useState<NavId>("feed");
  const [view, setView] = useState<ViewMode>("table");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(true);
  const [inspectorOpen, setInspectorOpen] = useState(true);
  const [hydrated, setHydrated] = useState(false);
  const [announce, setAnnounce] = useState("");
  const [showReset, setShowReset] = useState(false);
  const [moreFilters, setMoreFilters] = useState(false);
  const [wsKey, setWsKey] = useState(0);
  const restoreSel = useRef<string | null>(null);
  const tablePrefs = useJobTablePrefs();
  const selRef = useRef<Detail | null>(null);
  const jobsRef = useRef<Job[]>([]);
  const fRef = useRef({ gap: "" } as { gap: string });
  const viewRef = useRef<ViewMode>("table");
  const sortRef = useRef(tablePrefs.sort);
  const navRef = useRef<NavId>("feed");
  selRef.current = sel;
  jobsRef.current = jobs;
  fRef.current = f as any;
  viewRef.current = view;
  sortRef.current = tablePrefs.sort;
  navRef.current = nav;

  const visibleJobs = (() => {
    let list = jobs;
    if (nav === "queue") list = list.filter(j => (j.status || "new") === "new" || j.status === "sent_to_me");
    if (nav === "saved") list = list.filter(j => j.status === "interested");
    if (f.employer === "direct") list = list.filter(j => j.is_staffing === false);
    if (f.employer === "staffing") list = list.filter(j => j.is_staffing === true);
    return list;
  })();

  const load = async () => {
    const qs = new URLSearchParams(Object.entries(f).filter(([k, v]) => v && k !== "employer")).toString();
    try {
      const [h, js, st, gp, gl] = await Promise.all([api("health"), api(`jobs?${qs}`), api("settings"), api("gaps"), api("glossary")]);
      setHealth(h); setJobs(js); setSettings(st); setGaps(gp); setGlossary(gl); if (!form) setForm(st);
      setLoadError("");
      const cur = selRef.current;
      const list: Job[] = js;
      const vis = navRef.current === "queue" ? list.filter(j => (j.status || "new") === "new" || j.status === "sent_to_me")
        : navRef.current === "saved" ? list.filter(j => j.status === "interested") : list;
      const want = restoreSel.current;
      restoreSel.current = null;
      if (!cur && want && vis.find((j: Job) => j.id === want)) open(want);
      else if (vis[0] && !vis.find((j: Job) => j.id === cur?.id)) open(vis[0].id);
      else if (!cur && vis[0]) open(vis[0].id);
    } catch (e: any) {
      setLoadError(e?.message || "Could not load the dashboard.");
    } finally {
      setLoading(false);
    }
  };
  const open = async (id: string, focusCard = false) => {
    try {
      const [d, c] = await Promise.all([api(`jobs/${encodeURIComponent(id)}`), api(`coach/${encodeURIComponent(id)}`).catch(() => null)]);
      setSel(d);
      setCoach(c);
      setInspectorOpen(true);
      requestAnimationFrame(() => {
        const el = document.querySelector(`[data-testid="job-card"][data-job-id="${CSS.escape(id)}"], [data-testid="job-row"][data-job-id="${CSS.escape(id)}"]`) as HTMLElement | null;
        if (focusCard) el?.focus({ preventScroll: true });
        const behavior = matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
        const stacked = window.innerWidth < 1024;
        const insp = document.querySelector('[data-testid="inspector"]') as HTMLElement | null;
        if (stacked && focusCard && insp) insp.scrollIntoView({ block: "start", behavior: behavior as ScrollBehavior });
        else el?.scrollIntoView({ block: "nearest", behavior: behavior as ScrollBehavior });
      });
    } catch (e: any) {
      setLoadError(e?.message || "Could not open that job.");
    }
  };
  const generateCoach = async () => {
    if (!sel) return;
    setCoachBusy("Preparing company profile and drafts…");
    try { setCoach(await api(`coach/${encodeURIComponent(sel.id)}`, { refresh: !!coach?.brief, research: true })); }
    finally { setCoachBusy(""); }
  };

  useEffect(() => { load(); }, [f]);
  useEffect(() => {
    (async () => {
      try {
        const rs = await api("runs");
        const p = rs.find((r: any) => !r.finished);
        if (p) { const st = await api(`runs/${p.id}`); if (st.paused_for_review) setRun(st); }
      } catch { /* ignore */ }
    })();
    const sp = new URLSearchParams(location.search);
    const q = sp.get("tip");
    if (q) setTipCol(q);
    if (sp.get("settings") === "1") setShowSettings(true);
    if (sp.get("glossary") === "1") setShowGlossary(true);
    const card = sp.get("card");
    if (card) setOpenCard(card);
    const gq = sp.get("gq");
    if (gq) { setShowGlossary(true); setGlossQ(gq); }
    const tb = sp.get("tab");
    const lsTab = localStorage.getItem(LS.tab) || "";
    if (tb && TAB_ALIASES[tb]) setTab(TAB_ALIASES[tb]);
    else if (lsTab && TAB_ALIASES[lsTab]) setTab(TAB_ALIASES[lsTab]);
    const gap = sp.get("gap");
    const lsGap = localStorage.getItem(LS.gap) || "";
    if (gap) setF(prev => ({ ...prev, gap }));
    else if (sp.get("nogap") !== "1" && lsGap) setF(prev => ({ ...prev, gap: lsGap }));
    restoreSel.current = sp.get("job") || localStorage.getItem(LS.sel);
    if (sp.get("how") === "1") setShowHow(true);
    if (sp.get("notes") === "1") setShowNotes(true);
    if (sp.get("review") === "1") setShowReview(true);
    if (sp.get("search") === "1") setShowSearch(true);
    const viewParam = sp.get("view");
    if (viewParam === "table" || viewParam === "list") setView("table");
    else if (viewParam === "cards") setView("cards");
    else if (!localStorage.getItem(VIEW_ONCE)) {
      // One-time reset of a saved Cards preference so this deploy opens in list view.
      localStorage.setItem(VIEW_ONCE, "1");
      localStorage.setItem(VIEW_KEY, "table");
      setView("table");
    } else {
      const savedView = localStorage.getItem(VIEW_KEY);
      if (savedView === "cards" || savedView === "table") setView(savedView);
      else setView("table");
    }
    const savedTheme = localStorage.getItem("jobassist.theme");
    const themeParam = sp.get("theme");
    const startDark = themeParam === "dark" || (themeParam !== "light" && savedTheme === "dark");
    if (startDark) { setDark(true); document.documentElement.classList.add("dark"); }
    else { setDark(false); document.documentElement.classList.remove("dark"); }
    if (sp.get("matrix") === "1") { setShowMatrix(true); setNav("gaps"); }
    else if (sp.get("matrix") === "0") setShowMatrix(false);
    else if (localStorage.getItem("jobassist.matrixOpen") === "1") { setShowMatrix(true); setNav("gaps"); }
    else setShowMatrix(false);
    if (sp.get("sidebar") === "0") setSidebarCollapsed(true);
    else if (sp.get("sidebar") === "1") setSidebarCollapsed(false);
    else if (localStorage.getItem("jobassist.sidebarCollapsed") === "0") setSidebarCollapsed(false);
    else setSidebarCollapsed(true);
    setHydrated(true);
  }, []);

  // Persist workspace state (selected job, gap filter, inspector tab)
  useEffect(() => { if (hydrated) localStorage.setItem(LS.tab, tab); }, [tab, hydrated]);
  useEffect(() => { if (hydrated) { if (f.gap) localStorage.setItem(LS.gap, f.gap); else localStorage.removeItem(LS.gap); } }, [f.gap, hydrated]);
  useEffect(() => { if (hydrated && sel?.id) localStorage.setItem(LS.sel, sel.id); }, [sel?.id, hydrated]);
  useEffect(() => { if (hydrated) localStorage.setItem(VIEW_KEY, view); }, [view, hydrated]);
  // Screen-reader announcement on selection
  useEffect(() => { if (sel) setAnnounce(`${sel.company} selected. Fit score ${fit1(sel.fit_score)}.`); }, [sel?.id]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      const typing = t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable || t.tagName === "SELECT");
      const meta = e.metaKey || e.ctrlKey;
      if (meta && (e.key === "k" || e.key === "K")) { e.preventDefault(); setShowSearch(true); return; }
      if (meta && e.key === ",") { e.preventDefault(); setShowSettings(true); return; }
      if (e.key === "Escape") {
        e.preventDefault();
        if (showSearch) { setShowSearch(false); return; }
        if (showSettings) { setShowSettings(false); return; }
        if (showGlossary) { setShowGlossary(false); return; }
        if (showHow) { setShowHow(false); return; }
        if (showNotes) { setShowNotes(false); return; }
        if (showReset) { setShowReset(false); return; }
        if (moreFilters) { setMoreFilters(false); return; }
        if (typing) { (t as HTMLElement).blur(); return; }
        // First Esc closes the inspector; the next one clears the active gap filter.
        if (inspectorOpen && selRef.current) { setInspectorOpen(false); return; }
        if (fRef.current.gap) { setF(prev => ({ ...prev, gap: "" })); setAnnounce("Gap filter cleared."); }
        return;
      }
      if (showSearch || showReset) return;
      if (typing || showSettings || showGlossary) return;
      const onRow = !!t?.closest?.('[data-testid="job-card"], [data-testid="job-row"]');
      const onResize = !!t?.closest?.('.col-resizer, [role="separator"]');
      if (e.key === "Enter" && onRow) {
        e.preventDefault();
        const id = (t.closest('[data-testid="job-card"], [data-testid="job-row"]') as HTMLElement).dataset.jobId;
        if (id) open(id, true);
        return;
      }
      if (onResize && (e.key === "ArrowLeft" || e.key === "ArrowRight" || e.key === "ArrowUp" || e.key === "ArrowDown" || e.key === "Home" || e.key === "End" || e.key === "Enter" || e.key === " ")) return;
      const onControl = !!t && !onRow && (t.tagName === "BUTTON" || t.tagName === "A" || t.tagName === "SUMMARY" || t.getAttribute?.("role") === "tab" || onResize);
      const list = visibleList();
      const cur = selRef.current;
      const idx = Math.max(0, list.findIndex(j => j.id === cur?.id));
      if (e.key === "j" || e.key === "J" || e.key === "ArrowDown") {
        e.preventDefault();
        const n = list[Math.min(list.length - 1, idx + 1)];
        if (n) open(n.id, true);
      }
      if (e.key === "k" || e.key === "K" || e.key === "ArrowUp") {
        e.preventDefault();
        const n = list[Math.max(0, idx - 1)];
        if (n) open(n.id, true);
      }
      if ((e.key === "s" || e.key === "S") && cur) { e.preventDefault(); setStatus(cur.id, "interested"); }
      if ((e.key === "x" || e.key === "X") && cur) { e.preventDefault(); setStatus(cur.id, "skipped"); }
      if ((e.key === " " || e.code === "Space") && !onControl) { e.preventDefault(); setInspectorOpen(v => !v); }
      if (e.key === "Enter" && run?.review && !onControl) { e.preventDefault(); approve(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [run, showSettings, showGlossary, showSearch, showHow, showNotes, showReset, moreFilters, inspectorOpen, nav, jobs, sel]);

  const visibleList = () => {
    let list = jobsRef.current;
    const n = navRef.current;
    if (n === "queue") list = list.filter(j => (j.status || "new") === "new" || j.status === "sent_to_me");
    else if (n === "saved") list = list.filter(j => j.status === "interested");
    if (viewRef.current === "table") list = sortJobs(list, sortRef.current);
    return list;
  };

  const setStatus = async (id: string, status: string, follow_up_on?: string | null, follow_up_note?: string | null) => {
    const out = await api("status", { job_id: id, status, follow_up_on, follow_up_note });
    if (out.learned?.learned) setFlash(`Ranking weights updated from your Interested/Skip choices (${out.learned.n_interested} interested, ${out.learned.n_skipped} skipped).`);
    await load();
    if (selRef.current?.id === id) open(id);
  };
  const startRun = async (mode: string) => {
    setBusy(mode === "live" ? "Fetching new jobs…" : "Re-scoring saved snapshots…");
    try { setRun(await api("runs", { mode })); setDec({}); await load(); }
    finally { setBusy(""); }
  };
  const approve = async () => {
    if (!run) return;
    setBusy("Recording your decisions…");
    try { await api(`runs/${run.run_id}/approve`, { decisions: Object.fromEntries(Object.entries(dec).filter(([, v]) => v)) }); setRun(null); await load(); }
    finally { setBusy(""); }
  };
  const saveSettings = async (alsoRefilter: boolean) => {
    if (!form) return;
    setBusy(alsoRefilter ? "Saving and re-filtering…" : "Saving settings…");
    try {
      if (alsoRefilter) {
        const out = await api("refilter", form);
        setSettings(out.settings); setForm(out.settings);
        const r = out.refilter;
        setFlash(`Re-filtered: ${r.before} → ${r.after} pass (${r.dropped} dropped, ${r.added} added). Statuses were not changed.`);
      } else {
        const st = await api("settings", form);
        setSettings(st); setForm(st);
        setFlash("Settings saved. They apply on the next fetch, or click Re-filter now to apply to jobs already on this list.");
      }
      await load();
    } finally { setBusy(""); }
  };
  const resetDefaults = () => setForm({ min_annual: 100000, min_hourly: 50, remote_only: true, tracks: ["A", "B"], pay_unknown: "keep", watchlist: ["Addepar", "SS&C", "BlackRock", "Advent"] });
  const writeDigest = async () => {
    setBusy("Writing digest PDF…");
    try {
      const out = await api("digest", {});
      setDigestMsg(out.path ? `Saved ${out.path}` : "Digest written locally.");
    } catch (e: any) { setDigestMsg(e?.message || "Could not write the digest."); }
    finally { setBusy(""); }
  };
  const toggleTheme = () => {
    const next = !dark;
    setDark(next);
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("jobassist.theme", next ? "dark" : "light");
  };

  const toggleSidebar = () => {
    setSidebarCollapsed(v => {
      const next = !v;
      localStorage.setItem("jobassist.sidebarCollapsed", next ? "1" : "0");
      return next;
    });
  };
  const setGap = (skill: string) => setF(prev => ({ ...prev, gap: prev.gap === skill ? "" : skill }));
  const resetWorkspace = () => {
    WS_KEYS.forEach(k => localStorage.removeItem(k));
    setShowReset(false);
    setF({ track: "", status: "", source: "", q: "", passed: "1", gap: "", employer: "" });
    setTab("overview"); setNav("feed"); setView("table"); setInspectorOpen(true); setOpenCard(null);
    tablePrefs.resetWidths(); tablePrefs.resetHidden(); tablePrefs.setSort({ key: "fit", dir: "desc" });
    setWsKey(k => k + 1);
    restoreSel.current = null;
    setSel(null);
    setAnnounce("Workspace reset. Saved selection, filters and open warnings were cleared on this device.");
  };
  const resetFilters = () => { setF({ track: "", status: "", source: "", q: "", passed: "1", gap: "", employer: "" }); setNav("feed"); };

  const exportCsv = () => {
    const cols = ["id","title","company","fit_score","pay_min","pay_max","pay_unit","pay_estimate","pay_estimate_n","pay_display","track","status","remote_scope","is_staffing","sources","posted_at","have","n_tools","gap","url","on_watchlist"];
    const esc = (v: any) => {
      if (v == null || v === "") return "";
      const s = Array.isArray(v) ? v.join("|") : String(v);
      return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const rows = visibleJobs.map(j => {
      const p = payRange(j);
      const rec: Record<string, any> = {
        ...j,
        pay_display: p.kind === "estimate" ? `${p.text} · est.` : p.text,
        is_staffing: j.is_staffing == null ? "" : j.is_staffing ? "staffing" : "direct",
      };
      return cols.map(c => esc(rec[c])).join(",");
    });
    const csv = [cols.join(","), ...rows].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    const day = new Date().toLocaleDateString("en-CA", { timeZone: "America/New_York" });
    a.href = URL.createObjectURL(blob);
    a.download = `jobs-filtered-${day}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  const fit = sel?.fit;
  const kpis = health?.kpis || {};
  const quality = health?.quality;
  const s = settings || health?.filters;
  const sources = Object.keys(health?.by_source || {});
  const comp = [
    { key: "skills", name: "Tool Match", help: FIT_HELP.skills },
    { key: "semantic", name: "Resume Similarity", help: FIT_HELP.semantic },
    { key: "title", name: "Track Relevance", help: FIT_HELP.title },
  ].map(x => ({ ...x, pct: componentPct(fit, x.key) }));
  const lastAt = formatWhen(health?.last_run?.finished_at || health?.last_run?.started_at);
  const searchHits = (showSearch ? jobs : []).filter(j => {
    const q = searchQ.trim().toLowerCase();
    if (!q) return true;
    return `${j.title} ${j.company} ${(j.skills || []).join(" ")}`.toLowerCase().includes(q);
  }).slice(0, 20);
  const bullets: string[] = (sel?.fit?.rationale?.talking_points || []).filter((x: any) => typeof x === "string");

  const goNav = (id: NavId) => {
    setNav(id);
    if (id === "gaps") setShowMatrix(true);
    if (id === "saved") setF(prev => ({ ...prev, status: "", passed: "1" }));
    if (id === "queue") setF(prev => ({ ...prev, status: "", passed: "1" }));
  };

  return (
    <div className="shell">
      <aside className={`sidebar ${sidebarCollapsed ? "collapsed" : ""}`} data-testid="sidebar">
        <div className="sidebar-brand">
          {!sidebarCollapsed && (
            <div className="brand-title-wrap">
              <div className="brand-name">Alex Rivera</div>
              <div className="brand-sub">Job Assistant · local only</div>
            </div>
          )}
          <button type="button" className="icon-btn" aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"} data-testid="sidebar-toggle" onClick={toggleSidebar}>
            {sidebarCollapsed ? <Menu size={16} /> : <PanelLeft size={16} />}
          </button>
        </div>
        <nav className="nav-list" aria-label="Workspace views">
          {([
            { id: "feed" as NavId, label: "Triage Feed", icon: <Inbox size={16} />, badge: loading ? "–" : (kpis.passing ?? health?.passed ?? "–") },
            { id: "queue" as NavId, label: "Review Queue", icon: <ListChecks size={16} />, badge: loading ? "–" : (run?.review?.shortlist?.length ?? kpis.awaiting ?? 0) },
            { id: "gaps" as NavId, label: "Skill Gap Matrix", icon: <Radar size={16} />, badge: loading ? "–" : (gaps?.gaps?.length ?? 0) },
            { id: "saved" as NavId, label: "Saved Roles", icon: <BookmarkCheck size={16} />, badge: loading ? "–" : (kpis.interested ?? 0) },
          ]).map(item => (
            <button key={item.id} type="button" className={`nav-item ${nav === item.id ? "on" : ""}`} data-testid={`nav-${item.id}`} title={item.label} onClick={() => goNav(item.id)}>
              <span className="nav-item-left">{item.icon}<span>{item.label}</span></span>
              <span className="nav-badge">{item.badge}</span>
            </button>
          ))}
          <button type="button" className="nav-item" data-testid="nav-config" title="Settings (⌘,)" onClick={() => setShowSettings(true)}>
            <span className="nav-item-left"><SettingsIcon size={16} /><span>Settings</span></span>
            <span className="kbd nav-badge">⌘,</span>
          </button>
        </nav>
        <div className="sidebar-footer">
          <button type="button" className="nav-item" title="Glossary" onClick={() => setShowGlossary(true)}><BookOpen size={16} /><span>Glossary</span></button>
          <button type="button" className="nav-item" title="How this works" data-testid="btn-how" onClick={() => setShowHow(v => !v)}><Info size={16} /><span>How this works</span></button>
          <div className="sidebar-profile" title="Alex Rivera">
            <span className="avatar-monogram">CHR</span>
            {!sidebarCollapsed && (
              <div className="sidebar-profile-meta">
                <div className="profile-name">Alex Rivera</div>
                <div className="profile-tracks">{s ? `${trackShort(s)}${s.remote_only ? " · Remote US" : ""}` : "Local only"}</div>
              </div>
            )}
          </div>
        </div>
      </aside>

      <div className="stage">
        <header className="topnav">
          <Seg
            testId="view-mode"
            value={nav === "queue" ? "queue" : "feed"}
            onChange={v => goNav(v as NavId)}
            options={[{ value: "feed", label: "Ranked Feed" }, { value: "queue", label: "Queue" }]}
          />
          <button type="button" className="btn ghost" data-testid="btn-search" onClick={() => setShowSearch(true)}>
            <Search size={14} /> Search <span className="kbd">⌘K</span>
          </button>
          {s && (
            <Tip text={filterLabel(s)}>
              <span className="filter-summary" data-testid="filter-summary" title={filterLabel(s)}>{filterChipLabel(s)}</span>
            </Tip>
          )}
          <div className="topnav-actions ml-auto flex items-center gap-2">
            <div className={`sync-chip ${health?.last_run && !health.last_run.finished ? "warn" : ""}`} data-testid="sync-status">
              <RefreshCw size={12} />
              {lastAt ? `Last run ${lastAt}` : "No runs yet"}
              <button type="button" className="btn ghost" style={{ height: 22, padding: "0 6px", fontSize: 11 }} disabled={!!busy} onClick={() => startRun("live")} title="Retry fetch">Retry</button>
            </div>
            <div className="relative">
              <button type="button" className="quality-pill" data-testid="btn-quality" onClick={() => setShowNotes(v => !v)}>
                <Zap size={12} /> {quality?.no_pay_passing ?? "–"} unlisted salary
              </button>
              {showNotes && quality && (
                <div className="notes-pop" data-testid="quality-notes" role="dialog" aria-label="Data quality notes">
                  <div className="bar-row">
                    <b className="text-sm">Data quality</b>
                    <button type="button" className="icon-btn ml-auto" aria-label="Close notes" onClick={() => setShowNotes(false)}><X size={14} /></button>
                  </div>
                  <div className="space-y-2">
                    <div>{quality.track_b_note}</div>
                    <div>{quality.pay_note}</div>
                    <div>{quality.ranking_note}</div>
                  </div>
                </div>
              )}
            </div>
            <Tip text="Switch between light and dark. Light is the default.">
              <button type="button" className="icon-btn" aria-label="Toggle theme" onClick={toggleTheme}>{dark ? <Sun size={16} /> : <Moon size={16} />}</button>
            </Tip>
            <Tip text="Change pay floor, remote preference, tracks, and the company watchlist. Shortcut ⌘,">
              <button type="button" className="btn ghost" data-testid="btn-settings" onClick={() => setShowSettings(true)}><SettingsIcon size={14} /> Settings</button>
            </Tip>
            <Tip text="Re-score jobs already saved on this box. Does not fetch the live web.">
              <button type="button" className="btn" disabled={!!busy} onClick={() => startRun("fixture")}>Re-score</button>
            </Tip>
            <Tip text="Fetch new postings from connected sources, then pause for your review. Never applies.">
              <button type="button" className="btn primary" disabled={!!busy} onClick={() => startRun("live")}>Fetch new jobs</button>
            </Tip>
          </div>
        </header>

        <div className="flex flex-1 min-h-0 flex-col overflow-hidden" data-testid="stage-scroll">
          {showHow && (
            <div className="how-pop mx-4 mt-3" data-testid="how-it-works">
              <div className="bar-row">
                <h2 className="m-0 text-sm font-medium">How this works</h2>
                <button type="button" className="icon-btn ml-auto" aria-label="Close" onClick={() => setShowHow(false)}><X size={16} /></button>
              </div>
              <div className="how-steps">
                <div className="how-step"><div className="how-ico"><CloudDownload size={18} /></div><b>1. Fetch</b><p>Pulls listings from connected sources. Read-only.</p></div>
                <div className="how-step"><div className="how-ico"><Funnel size={18} /></div><b>2. Filter</b><p>Keeps roles that match Settings: usually remote US, pay floor, and track A or B.</p></div>
                <div className="how-step"><div className="how-ico"><Gauge size={18} /></div><b>3. Score</b><p>Ranks each role 0–100 against your resume citations and tool overlap.</p></div>
                <div className="how-step"><div className="how-ico"><PauseCircle size={18} /></div><b>4. Approve</b><p>A run pauses here. You decide. Nothing is sent.</p></div>
                <div className="how-step"><div className="how-ico"><Database size={18} /></div><b>5. Tracker</b><p>Only you can mark applied, interview, or offer.</p></div>
              </div>
              <div className="small muted mt-3">j/k or ↓/↑ move · S shortlist · X skip · Space inspector · Enter approve · ⌘K search · ⌘, settings. Local only.</div>
            </div>
          )}
          {flash && <div className="banner slim mt-3" role="status">{flash}<button className="ml-auto btn ghost" onClick={() => setFlash("")}>Dismiss</button></div>}
          {loadError && <div className="banner slim mt-3" data-testid="error-state" role="alert" style={{ color: "var(--rose)" }}>{loadError}</div>}

          <div className="kpi-grid" data-testid="kpi-strip">
            <Tip text={quality?.new_today_note || "Job listings stored from connected sources. No 7-day comparison is shown because there is no prior-day history yet."} className="kpi-card-tip">
              <div className="kpi-card" data-testid="kpi-scanned">
                <div className="kpi-top"><span className="kpi-label">Scanned</span><ScanSearch size={14} /></div>
                <div className="kpi-value-row">
                  <span className="kpi-val">{loading ? "–" : (kpis.scanned ?? health?.jobs ?? "–")}</span>
                  <span className="kpi-delta">{quality?.new_today_note ? "First day of records" : ""}</span>
                </div>
              </div>
            </Tip>
            <Tip text={s ? `Roles meeting ${filterLabel(s)}. High-fit means fit ≥ ${gaps?.min_score ?? 70} (the gap-tracker set).` : "Roles meeting your remote, pay, and track rules."} className="kpi-card-tip">
              <div className="kpi-card" data-testid="kpi-passing">
                <div className="kpi-top"><span className="kpi-label">Passing filters</span><Funnel size={14} /></div>
                <div className="kpi-value-row">
                  <span className="kpi-val">{loading ? "–" : (kpis.passing ?? health?.passed ?? "–")}</span>
                  <span className="kpi-delta sky">{gaps?.jobs != null ? `${gaps.jobs} high-fit (≥${gaps.min_score ?? 70})` : ""}</span>
                </div>
              </div>
            </Tip>
            <Tip text="Roles you marked Interested — ready for your outreach, never sent for you." className="kpi-card-tip">
              <div className="kpi-card" data-testid="kpi-interested">
                <div className="kpi-top"><span className="kpi-label">Shortlisted</span><Bookmark size={14} /></div>
                <div className="kpi-value-row">
                  <span className="kpi-val">{loading ? "–" : (kpis.interested ?? 0)}</span>
                  <span className="kpi-delta">Ready for outreach</span>
                </div>
              </div>
            </Tip>
            <Tip text={run?.review ? "In the review queue of a paused run." : "New or sent to you, not yet decided."} className="kpi-card-tip">
              <div className="kpi-card" data-testid="kpi-awaiting">
                <div className="kpi-top"><span className="kpi-label">Review Queue</span><Clock size={14} /></div>
                <div className="kpi-value-row">
                  <span className="kpi-val">{loading ? "–" : (run?.review?.shortlist?.length ?? kpis.awaiting ?? 0)}</span>
                  <span className="kpi-delta warning">{run?.review ? "Paused run" : "Not yet decided"}</span>
                </div>
              </div>
            </Tip>
          </div>

          {run?.review && (
            <div className="banner slim" data-testid="review-queue">
              <PauseCircle size={15} className="shrink-0" />
              <div className="min-w-0 flex-1 truncate"><b>Run paused.</b> {(run.review.shortlist || []).length} roles need a decision. Enter approves. Nothing is sent.</div>
              <button type="button" className="btn ghost" onClick={() => setShowReview(v => !v)}>{showReview ? "Hide list" : "Show list"}</button>
              <button className="btn primary" disabled={!!busy} onClick={approve}>Approve</button>
              {showReview && (
                <div className="basis-full mt-1 space-y-1">
                  {(run.review.shortlist || []).map((j: any) => (
                    <div key={j.id} className="flex items-center gap-2 flex-wrap">
                      <span className="font-medium">{j.title}</span>
                      <span className="muted">{j.company}</span>
                      <Seg value={dec[j.id] || ""} onChange={v => setDec({ ...dec, [j.id]: v })}
                        options={[{ value: "interested", label: "Interested" }, { value: "viewed", label: "Viewed" }, { value: "skipped", label: "Skip" }]} />
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {nav !== "gaps" && <div className="filter-panel feed-toolbar" data-testid="filter-panel">
            <div className="filter-row toolbar-row" data-testid="feed-toolbar">
              <div className="view-toggle" role="group" aria-label="Feed layout" data-testid="view-layout">
                <button type="button" className={view === "table" ? "on" : ""} aria-pressed={view === "table"} data-testid="view-list" onClick={() => setView("table")}>List</button>
                <button type="button" className={view === "cards" ? "on" : ""} aria-pressed={view === "cards"} data-testid="view-cards" onClick={() => setView("cards")}>Cards</button>
              </div>
              <label className="feed-search-label">
                <Search size={14} aria-hidden />
                <input type="search" className="feed-search" data-testid="feed-search" placeholder="Search title, company, or skills"
                  value={f.q} onChange={e => setF({ ...f, q: e.target.value })} aria-label="Search jobs" />
              </label>
              <div className="feed-count-text" data-testid="showing-count" aria-live="polite">
                Showing {visibleJobs.length} of {kpis.passing ?? "–"}
              </div>
              {view === "table" && <ColumnMenu prefs={tablePrefs} />}
              <div className="more-wrap">
                <button type="button" className={`btn ghost ${moreFilters ? "on" : ""}`} data-testid="more-filters-btn"
                  aria-expanded={moreFilters} aria-haspopup="dialog"
                  onClick={() => setMoreFilters(v => !v)}>
                  More filters{(f.track || f.employer || f.status || f.gap) ? " · on" : ""}
                </button>
                {moreFilters && (
                  <div className="more-filters" role="dialog" aria-label="More filters" data-testid="more-filters">
                    <div className="filter-row">
                      {s?.remote_only && (
                        <button type="button" className="chip filter-on active" title="From Settings: Remote US only. Click to open Settings." onClick={() => setShowSettings(true)}>Remote US</button>
                      )}
                      {s && (
                        <button type="button" className="chip filter-on active" title="From Settings: pay floor. Click to open Settings." onClick={() => setShowSettings(true)}>
                          ${Math.round(s.min_annual / 1000)}k+/yr or ${s.min_hourly}/hr+
                        </button>
                      )}
                      {s?.pay_unknown === "keep" && (
                        <button type="button" className="chip filter-on active" title="From Settings: keep jobs with unlisted pay and show estimates. Click to open Settings." onClick={() => setShowSettings(true)}>Include unlisted est.</button>
                      )}
                      <label className="filter-select">
                        <span>Track</span>
                        <select data-testid="filter-track" value={f.track} onChange={e => setF({ ...f, track: e.target.value })}>
                          <option value="">All tracks</option>
                          <option value="A">Track A</option>
                          <option value="B">Track B</option>
                        </select>
                      </label>
                      <label className="filter-select">
                        <span>Employer</span>
                        <select data-testid="filter-employer" value={f.employer} onChange={e => setF({ ...f, employer: e.target.value })}>
                          <option value="">All employers</option>
                          <option value="direct">Direct employer</option>
                          <option value="staffing">Staffing agency</option>
                        </select>
                      </label>
                      <label className="filter-select">
                        <span>Status</span>
                        <select data-testid="filter-status" value={f.status} onChange={e => setF({ ...f, status: e.target.value })}>
                          <option value="">Any status</option>
                          {STATUSES.map(st => <option key={st} value={st}>{prettyStatus(st)}</option>)}
                        </select>
                      </label>
                      <button type="button" className="btn ghost" data-testid="btn-export-csv" onClick={exportCsv} title="Download the currently visible jobs as a CSV. Real fields only.">
                        <Download size={14} /> Export CSV
                      </button>
                      <button type="button" className="btn ghost" data-testid="btn-reset-filters" onClick={resetFilters} title="Clear track, employer, status, source, and gap filters. Settings (pay, remote) stay as saved.">Reset</button>
                      <button type="button" className="btn ghost" data-testid="btn-reset-workspace" onClick={() => setShowReset(true)} title="Forget the saved job, gap filter, inspector tab, open warnings, timeline filters, view, and column widths on this device.">Reset workspace</button>
                    </div>
                    <div className="filter-row gap-row" data-testid="gap-strip">
                      <span className="gap-ribbon-label shrink-0">Top gaps across {gaps?.jobs ?? "–"} high-fit roles</span>
                      {(gaps?.gaps || []).map((g: any) => (
                        <button key={g.skill} type="button" className={`gap-pill ${f.gap === g.skill ? "active" : ""}`}
                          data-testid={`gap-pill-${g.skill}`}
                          title={`${g.skill} is missing in ${g.n} of ${g.of} high-fit jobs (fit ≥ ${gaps?.min_score ?? 70}). ${g.category || ""} · ${g.action || ""}. Click to filter.`}
                          onClick={() => setGap(g.skill)}>
                          {shortSkill(g.skill)} <span className="gap-pill-count">({g.n})</span>
                        </button>
                      ))}
                      <button type="button" className="btn ghost ml-auto" onClick={() => goNav("gaps")} data-testid="matrix-toggle">View matrix</button>
                    </div>
                  </div>
                )}
              </div>
              {f.gap && (
                <span className="filter-note" data-testid="active-gap">
                  Missing: {shortSkill(f.gap)}
                  <button type="button" className="linkish" data-testid="clear-gap" onClick={() => setGap(f.gap)}>Clear</button>
                </span>
              )}
            </div>
          </div>}

          {nav === "gaps" && (
            <section className="mx-4 mb-3" data-testid="gap-matrix-view">
              <p className="feed-count-text">Counts are from jobs already in this database (high-fit, score ≥ {gaps?.min_score ?? 70}, n={gaps?.jobs ?? "–"}). Actions come from the gap tracker. This is not a generated to-do list, and nothing is sent for you.</p>
              <div className="matrix-grid" data-testid="gap-matrix">
                {(gaps?.gaps || []).map((g: any) => (
                  <div key={g.skill} className={`matrix-card ${f.gap === g.skill ? "sel" : ""}`} data-testid={`gap-row-${g.skill}`}>
                    <div className="matrix-card-head">
                      <h3>{shortSkill(g.skill)}</h3>
                      <span className="gap-count-pill">{g.n} high-fit roles</span>
                    </div>
                    {g.category && <div className="small muted">{g.category}</div>}
                    <p>{g.action || "No suggested action is stored for this skill."}</p>
                    <button type="button" className="btn ghost" onClick={() => { setF(prev => ({ ...prev, gap: g.skill })); setNav("feed"); }}>Filter {shortSkill(g.skill)} roles in feed</button>
                  </div>
                ))}
              </div>
            </section>
          )}

          {nav !== "gaps" && <div className={`layout-md ${inspectorOpen && sel ? "" : "solo"}`}>
            <section className="feed-col">
              <div className="feed-header-row">
                <div className="feed-count-text">
                  {nav === "queue" ? "Review Queue" : nav === "saved" ? "Saved Roles" : "Ranked Feed"}
                  {f.gap ? ` · Filtered by missing skill: ${shortSkill(f.gap)}` : ""}
                </div>
              </div>

              {loading && <div className="space-y-2" data-testid="skeleton">{[0,1,2].map(i => <div key={i} className="skel" style={{ height: 88 }} />)}</div>}
              {!loading && !visibleJobs.length && (
                <div className="empty-state" data-testid="empty-state">
                  <SlidersHorizontal size={28} />
                  <h3>No matching opportunities found.</h3>
                  <button type="button" className="btn primary" onClick={resetFilters}>Reset filters to default (Settings pay floor, Remote US)</button>
                </div>
              )}

              {view === "cards" && (
                <div className="space-y-2 feed-scroll" data-testid="job-feed" role="listbox" aria-label="Ranked opportunities">
                  {visibleJobs.map((j, i) => {
                    const selected = sel?.id === j.id;
                    const p = payRange(j);
                    const remote = remoteLabel(j.remote_scope);
                    const posted = postedLabel(j.posted_at);
                    const nTools = j.n_tools ?? ((j.have || 0) + (j.partial || 0) + (j.gap || 0));
                    return (
                      <button key={j.id} type="button" role="option" aria-selected={selected} tabIndex={selected || (!sel && i === 0) ? 0 : -1}
                        className={`job-card ${selected ? "sel" : ""}`} data-testid="job-card" data-job-id={j.id} onClick={() => open(j.id, true)}>
                        <FitBadge score={j.fit_score || 0} animate={selected} playKey={selected ? j.id : `static:${j.id}`} />
                        <div className="min-w-0">
                          <TitleHover title={j.title} family={j.title_family} glossary={glossary} open={openCard === `title:${j.title_family}` && selected}>
                            <div className="title">{j.title}</div>
                          </TitleHover>
                          <div className="meta">
                            {j.company}
                            {remote ? ` · ${remote}` : ""}
                            {posted ? ` · ${posted}` : ""}
                            {j.is_staffing === true ? " · Staffing Agency" : j.is_staffing === false ? " · Direct Employer" : ""}
                          </div>
                          <div className="card-quiet-meta">
                            {nTools ? `${j.have ?? 0} of ${nTools} tools` : ""}
                            {(j.gap ?? 0) > 0 ? `${nTools ? " · " : ""}${j.gap} gap${j.gap === 1 ? "" : "s"}` : ""}
                            {j.is_staffing === true ? <span data-testid="card-staffing"> · Staffing</span> : j.is_staffing === false ? " · Direct" : ""}
                            {j.on_watchlist ? " · Watchlist" : ""}
                          </div>
                        </div>
                        <div className="pay-cell">
                          <PayChip job={j} />
                          <div className="meta mt-1">{nTools ? `${j.have ?? 0} of ${nTools} tools match` : p.kind === "listed" ? "" : ""}</div>
                        </div>
                        <div className="actions">
                          <span className="chip" title="Shortlist"><span className="kbd">S</span> Shortlist</span>
                          <span className="chip" title="Skip"><span className="kbd">X</span> Pass</span>
                          <span className="chip" title="Inspector"><span className="kbd">Space</span> Inspect</span>
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}

              {view === "table" && (
                <JobTable jobs={visibleJobs} selectedId={sel?.id} onOpen={open} renderPay={j => {
                  const p = payRange(j);
                  return <span className="td-salary" title={p.kind === "estimate" ? (p.extra || p.text) : (p.full || p.text)}>{p.text}{p.kind === "estimate" ? " est." : ""}</span>;
                }} prefs={tablePrefs} />
              )}
            </section>

            {inspectorOpen && sel && (
              <aside className="inspector" data-testid="inspector">
                <div className="flex items-start gap-3 mb-3 insp-head">
                  <FitBadge score={sel.fit_score || 0} size={48} animate playKey={sel.id} testId="inspector-fit" />
                  <div className="min-w-0">
                    <TitleHover title={sel.title} family={sel.title_family} glossary={glossary}>
                      <div className="text-sm font-medium leading-5">{sel.title}</div>
                    </TitleHover>
                    <div className="text-xs insp-sub">
                      {sel.company}
                      {remoteLabel(sel.remote_scope) ? ` · ${remoteLabel(sel.remote_scope)}` : ""}
                      {sel.is_staffing === true ? " · Staffing" : sel.is_staffing === false ? " · Direct" : ""}
                      {` · ${payRange(sel).text}`}
                    </div>
                  </div>
                  <button type="button" className="icon-btn ml-auto" aria-label="Close inspector" title="Close inspector (Esc)" data-testid="btn-close-inspector" onClick={() => setInspectorOpen(false)}><X size={16} /></button>
                </div>
                <div className="insp-tabs mb-3" data-testid="inspector-tabs" role="tablist" aria-label="Inspector sections">
                  {TABS.map(t => (
                    <button key={t.id} type="button" role="tab" aria-selected={tab === t.id} className={tab === t.id ? "on" : ""} data-testid={`tab-${t.id}`} onClick={() => setTab(t.id)}>{t.label}</button>
                  ))}
                </div>
                <div className="bar-row mb-3">
                  <button className="btn primary" disabled={!!coachBusy} data-testid="btn-coach" onClick={generateCoach}>
                    {coach?.brief ? "Refresh brief" : "Prepare interview & outreach"}
                  </button>
                  <span className="small muted">{coachBusy}</span>
                  {sel.url && <a className="btn ghost" href={sel.url} target="_blank" rel="noreferrer">Open posting ↗</a>}
                </div>
                <div className="mb-3">
                  <div className="small muted mb-1">Status — only you can change this. S shortlists, X skips.</div>
                  <StatusSeg testId="status-seg" value={sel.status || "new"} onChange={v => setStatus(sel.id, v)} />
                </div>
                {(sel.status === "applied" || sel.status === "interview" || sel.status === "offer" || sel.follow_up_on) && (
                  <div className="flex gap-2 items-end mb-3 flex-wrap">
                    <label className="small font-semibold">Follow-up date
                      <input type="date" className="block rounded-md border px-2 py-1 font-normal" style={{ borderColor: "var(--line)" }}
                        value={sel.follow_up_on || ""} onChange={e => setStatus(sel.id, sel.status, e.target.value || null, sel.follow_up_note)} />
                    </label>
                  </div>
                )}

                {tab === "overview" && (
                  <div data-testid="tab-panel-overview">
                    <div className="flex justify-around gap-2 mb-3" data-testid="fit-rings">
                      {comp.map(c => (
                        <Tip key={c.key} text={c.help} show={tipCol === c.key}>
                          <div className="text-center">
                            <div className="quiet-label">{c.name}</div>
                            {c.pct == null ? <div className="small muted">No score</div> : (
                              <FitRing score={c.pct} size={68} stroke={6} showPct caption={compCaption(c.key, c.pct)} testId={`ring-${c.key}`} animate playKey={sel.id} />
                            )}
                          </div>
                        </Tip>
                      ))}
                    </div>
                    <Fold title="Company" testId="fold-company" summary={<span className="small muted">{sel.company}</span>}>
                      <CoachPanel jobId={sel.id} glossary={glossary} coach={coach} busy={coachBusy} onGenerate={generateCoach} openCard={openCard} only="company" />
                    </Fold>
                    <Fold title="The role" testId="fold-role">
                      <CoachPanel jobId={sel.id} glossary={glossary} coach={coach} busy={coachBusy} onGenerate={generateCoach} openCard={openCard} only="role" />
                    </Fold>
                    {!!(sel.recruiters || []).length && (
                      <Fold title="Matched recruiter mail" testId="fold-recruiters" badge={<span className="fold-badge">{sel.recruiters!.length}</span>}>
                        <p className="small muted">Read-only snapshot from your saved Dice emails. Nothing is sent.</p>
                        <ul className="small">{sel.recruiters!.map((r: any, i: number) => <li key={i}>{r.subject || r.from || r.snippet || JSON.stringify(r)}</li>)}</ul>
                      </Fold>
                    )}
                    {sel.description && (
                      <Fold title="Job description" testId="fold-jd">
                        <pre className="draft-body text-xs whitespace-pre-wrap">{sel.description}</pre>
                      </Fold>
                    )}
                  </div>
                )}
                {tab === "xray" && <FitXrayTab jobId={sel.id} />}
                {tab === "evidence" && <EvidenceTab fit={sel.fit} glossary={glossary} />}
                {tab === "timeline" && <TimelineTab key={`tl-${wsKey}`} jobId={sel.id} />}
                {tab === "warnings" && <WarningsTab key={`wn-${wsKey}`} jobId={sel.id} />}
                {tab === "prep" && (
                  <div data-testid="tab-panel-prep">
                    <CoachPanel jobId={sel.id} glossary={glossary} coach={coach} busy={coachBusy} onGenerate={generateCoach} openCard={openCard} only="interview" />
                    {!!(coach?.brief?.brief?.fit?.gaps || []).length && (
                      <Fold title="Bridging the gaps" testId="fold-gaps" badge={<span className="fold-badge">{coach.brief.brief.fit.gaps.length}</span>}>
                        <p className="small muted">Suggestions for tools this posting wants that are not yet on your resume. These are study notes, not applications.</p>
                        <ul className="gap-advice">
                          {coach.brief.brief.fit.gaps.map((g: any) => (
                            <li key={g.skill}><SkillChip name={g.skill} glossary={glossary} className="chip gaps" /> <span className="small">{g.how_to_address}</span></li>
                          ))}
                        </ul>
                      </Fold>
                    )}
                  </div>
                )}
                {tab === "outreach" && (
                  <div data-testid="tab-panel-outreach">
                    <OutreachStudio jobId={sel.id} company={sel.company || "job"} />
                    {!!bullets.length && (
                      <div className="draft mb-3" data-testid="cover-bullets">
                        <div className="bar-row">
                          <h3 className="m-0 text-sm font-medium">Cover-letter bullets</h3>
                          <span className="src-badge ai">From your scored talking points — edit before use</span>
                        </div>
                        <ul className="small mb-0">{bullets.map((b, i) => <li key={i}>{b}</li>)}</ul>
                      </div>
                    )}
                    <CoachPanel jobId={sel.id} glossary={glossary} coach={coach} busy={coachBusy} onGenerate={generateCoach} openCard={openCard} only="outreach" />
                  </div>
                )}
              </aside>
            )}
          </div>}
        </div>
      </div>

      <div className="sr-only" role="status" aria-live="polite" aria-atomic="true" data-testid="live-region">{announce}</div>
      {showReset && (
        <div className="ws-dialog-back" data-testid="reset-dialog-back" onClick={e => { if (e.target === e.currentTarget) setShowReset(false); }}>
          <div className="ws-dialog" role="alertdialog" aria-modal="true" aria-labelledby="ws-reset-h" aria-describedby="ws-reset-p" data-testid="reset-dialog">
            <h3 id="ws-reset-h">Reset workspace?</h3>
            <p id="ws-reset-p">This forgets the saved job selection, gap filter, inspector tab, open warning cards, timeline filters, list or cards preference, and column widths on this device. Your jobs, statuses and settings are not changed.</p>
            <div className="row">
              <button type="button" className="btn ghost" autoFocus data-testid="reset-cancel" onClick={() => setShowReset(false)}>Cancel</button>
              <button type="button" className="btn primary" data-testid="reset-confirm" onClick={resetWorkspace}>Reset workspace</button>
            </div>
          </div>
        </div>
      )}

      {showSearch && (
        <div className="modal-backdrop" data-testid="command-palette" onClick={e => { if (e.target === e.currentTarget) setShowSearch(false); }}>
          <div className="palette" role="dialog" aria-label="Search jobs">
            <input
              autoFocus
              data-testid="palette-input"
              placeholder="Search title, company, or skill"
              value={searchQ}
              onChange={e => { setSearchQ(e.target.value); setSearchIdx(0); }}
              onKeyDown={e => {
                if (e.key === "ArrowDown") { e.preventDefault(); setSearchIdx(i => Math.min(searchHits.length - 1, i + 1)); }
                if (e.key === "ArrowUp") { e.preventDefault(); setSearchIdx(i => Math.max(0, i - 1)); }
                if (e.key === "Enter" && searchHits[searchIdx]) { e.preventDefault(); open(searchHits[searchIdx].id, true); setShowSearch(false); }
              }}
            />
            <div className="palette-list">
              {searchHits.map((j, i) => (
                <button key={j.id} type="button" className={`palette-item ${i === searchIdx ? "on" : ""}`} onClick={() => { open(j.id, true); setShowSearch(false); }}>
                  <FitBadge score={j.fit_score || 0} size={24} />
                  <div className="min-w-0 text-left">
                    <div className="text-sm font-medium truncate">{j.title}</div>
                    <div className="text-xs muted">{j.company}</div>
                  </div>
                </button>
              ))}
              {!searchHits.length && <div className="small muted p-3">No jobs match that search in the current list.</div>}
            </div>
          </div>
        </div>
      )}

      {showSettings && form && (
        <div className="modal-backdrop" data-testid="settings-backdrop" onClick={e => { if (e.target === e.currentTarget) setShowSettings(false); }}>
          <div className="modal" data-testid="settings-panel" role="dialog" aria-labelledby="settings-title">
            <div className="bar-row">
              <h2 id="settings-title" className="m-0 text-base font-medium">Settings</h2>
              <button type="button" className="icon-btn ml-auto" aria-label="Close settings" onClick={() => setShowSettings(false)}><X size={16} /></button>
            </div>
            <p className="small muted">These filters apply on the next fetch. Use Re-filter now to apply them to jobs already saved, without fetching again. The assistant never applies or emails anyone. Shortcut ⌘,.</p>
            <div className="settings-grid mt-3">
              <label>Minimum salary (annual)
                <input type="text" inputMode="numeric" value={form.min_annual.toLocaleString("en-US")}
                  onChange={e => setForm({ ...form, min_annual: Number(e.target.value.replace(/,/g, "")) || 0 })} />
                <span className="muted" style={{ fontWeight: 500 }}>That’s ${Math.round(form.min_annual / 1000)}k / year.</span>
              </label>
              <label>Minimum hourly rate
                <input type="number" value={form.min_hourly} onChange={e => setForm({ ...form, min_hourly: Number(e.target.value) })} />
                <span className="muted" style={{ fontWeight: 500 }}>${form.min_hourly}/hr floor.</span>
              </label>
              <label className="check" style={{ flexDirection: "row" }}>
                <input type="checkbox" checked={form.remote_only} onChange={e => setForm({ ...form, remote_only: e.target.checked })} />
                Remote US only
              </label>
              <label className="check" style={{ flexDirection: "row" }}>
                <input type="checkbox" checked={form.pay_unknown === "keep"} onChange={e => setForm({ ...form, pay_unknown: e.target.checked ? "keep" : "drop" })} />
                Keep jobs with unlisted pay
              </label>
              <label className="check" style={{ flexDirection: "row" }}>
                <input type="checkbox" checked={form.tracks.includes("A")} onChange={e => setForm({ ...form, tracks: e.target.checked ? [...new Set([...form.tracks, "A"])] : form.tracks.filter(t => t !== "A") })} />
                Track A · AI engineering
              </label>
              <label className="check" style={{ flexDirection: "row" }}>
                <input type="checkbox" checked={form.tracks.includes("B")} onChange={e => setForm({ ...form, tracks: e.target.checked ? [...new Set([...form.tracks, "B"])] : form.tracks.filter(t => t !== "B") })} />
                Track B · Geneva / APX / Addepar
              </label>
              <label style={{ gridColumn: "1 / -1" }}>Company watchlist (comma-separated). These postings get a flag and a small score boost. “Advent” does not match AdventHealth.
                <input type="text" value={(form.watchlist || []).join(", ")}
                  onChange={e => setForm({ ...form, watchlist: e.target.value.split(",").map(x => x.trim()).filter(Boolean) })} />
              </label>
            </div>
            <div className="actions flex flex-wrap gap-2 mt-4">
              <Tip text="Store these values. They'll be used on the next fetch.">
                <button type="button" className="btn" disabled={!!busy} onClick={() => saveSettings(false)}>Save settings</button>
              </Tip>
              <Tip text="Save these values and re-check every saved job against them. Does not fetch new jobs and does not change your statuses." testId="btn-refilter">
                <button type="button" className="btn primary" disabled={!!busy} onClick={() => saveSettings(true)}>Re-filter now</button>
              </Tip>
              <button type="button" className="btn" disabled={!!busy} onClick={resetDefaults}>Reset to defaults</button>
              <Tip text="Write a local PDF of today's top 10 passing jobs. Saved on the box. Never emailed or sent to anyone.">
                <button type="button" className="btn" disabled={!!busy} onClick={writeDigest}>Write daily digest PDF</button>
              </Tip>
            </div>
            {digestMsg && <div className="small muted mt-2">{digestMsg}</div>}
            {s && <div className="small muted mt-2">Current: {filterLabel(s)}. Watchlist: {(s.watchlist || []).join(", ") || "none"}.</div>}
            <AiUsage />
          </div>
        </div>
      )}

      {showGlossary && (
        <div className="modal-backdrop" onClick={e => { if (e.target === e.currentTarget) setShowGlossary(false); }}>
          <div className="modal" style={{ width: "min(980px, 100%)" }} role="dialog" aria-label="Glossary">
            <GlossaryPanel glossary={glossary} open={true} onToggle={() => setShowGlossary(false)} query={glossQ} onQuery={setGlossQ} />
          </div>
        </div>
      )}

      <div className="hotkey-bar" data-testid="hotkey-bar" aria-label="Keyboard shortcuts">
        <span><kbd className="kbd">j</kbd> <kbd className="kbd">k</kbd> <kbd className="kbd">↓</kbd> <kbd className="kbd">↑</kbd> Navigate</span>
        <span><kbd className="kbd">S</kbd> Shortlist</span>
        <span><kbd className="kbd">X</kbd> Pass</span>
        <span><kbd className="kbd">Space</kbd> Inspect</span>
        <span><kbd className="kbd">⌘K</kbd> Search</span>
        <span><kbd className="kbd">Esc</kbd> Dismiss</span>
      </div>
    </div>
  );
}
