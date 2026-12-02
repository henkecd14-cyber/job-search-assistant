"use client";

import { useEffect, useId, useRef, useState } from "react";

const DURATION_MS = 800;

/** Gradient stops for the progress stroke. Green means fit ≥ 70 — there is no blue tier. */
export function tierStops(score: number): [string, string, string] {
  if (score >= 70) return ["#34D399", "#10B981", "#059669"]; // green → emerald
  if (score >= 50) return ["#FCD34D", "#F59E0B", "#D97706"]; // amber
  return ["#F87171", "#EF4444", "#B91C1C"]; // red
}

export function fitColor(score: number) {
  if (score >= 70) return "var(--fit-hi)";
  if (score >= 50) return "var(--fit-lo)";
  return "var(--rose)";
}

export function fitLabel(score: number) {
  return score >= 70 ? "High fit" : "";
}

function fmtScore(n: number, showPct: boolean) {
  const s = (Math.round(n * 10) / 10).toFixed(1);
  return showPct ? `${Math.round(n)}%` : s;
}

function useReducedMotion() {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    setReduced(mq.matches);
    const on = () => setReduced(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return reduced;
}

/** Animate from the currently displayed value to `target` over 800ms. Never restarts at 0. No loop. */
function useCountTo(target: number, animate: boolean) {
  const reduced = useReducedMotion();
  const end = Math.max(0, Math.min(100, Number.isFinite(target) ? target : 0));
  const current = useRef<number | null>(null);
  const [value, setValue] = useState(end);
  const raf = useRef(0);

  useEffect(() => {
    const next = Math.max(0, Math.min(100, Number.isFinite(target) ? target : 0));
    if (raf.current) cancelAnimationFrame(raf.current);
    const from = current.current;
    if (!animate || reduced || from == null || Math.abs(from - next) < 0.05) {
      current.current = next;
      setValue(next);
      return;
    }
    const start = from;
    const t0 = performance.now();
    const ease = (t: number) => 1 - (1 - t) ** 3;
    const tick = (now: number) => {
      const p = Math.min(1, (now - t0) / DURATION_MS);
      const v = start + (next - start) * ease(p);
      current.current = v;
      setValue(v);
      if (p < 1) raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
    return () => { if (raf.current) cancelAnimationFrame(raf.current); };
  }, [target, animate, reduced]);

  return value;
}

export function FitBadge({
  score, size = 48, testId, animate = false, playKey, showTier,
}: {
  score: number; size?: number; testId?: string; animate?: boolean; playKey?: string | number; showTier?: boolean;
}) {
  return (
    <FitRing
      score={score}
      size={size}
      stroke={size <= 28 ? 3 : 5}
      animate={animate}
      playKey={playKey}
      showTier={showTier ?? size > 28}
      testId={testId}
    />
  );
}

export function FitRing({
  score, size = 72, stroke = 7, label, showPct = false, caption, testId,
  animate = false, showTier = false,
}: {
  score: number; size?: number; stroke?: number; label?: string; showPct?: boolean; caption?: string; testId?: string;
  animate?: boolean; playKey?: string | number; showTier?: boolean;
}) {
  const uid = useId().replace(/:/g, "");
  const gid = `fit-grad-${uid}`;
  const fid = `fit-glow-${uid}`;
  const shown = useCountTo(score, animate);
  const r = (size - stroke) / 2 - 1;
  const circ = 2 * Math.PI * r;
  const mid = size / 2;
  const pct = Math.max(0, Math.min(100, shown));
  const num = fmtScore(pct, showPct);
  const tier = showTier && score >= 70 ? "High fit" : "";
  const compact = size <= 28;
  const numSize = showPct ? size * 0.22 : compact ? size * 0.32 : tier ? size * 0.26 : size * 0.28;
  const textY = tier && !compact ? mid - size * 0.06 : mid;
  const [c1, c2, c3] = tierStops(score);

  return (
    <div
      className={`fit-ring ${compact ? "compact" : ""}`}
      data-testid={testId}
      data-score={fmtScore(score, false)}
      data-animated={animate ? "1" : "0"}
    >
      <svg
        width={size}
        height={size}
        viewBox={`0 0 ${size} ${size}`}
        aria-label={tier ? `Fit ${fmtScore(score, false)}, ${tier}` : `Fit ${fmtScore(score, false)}`}
      >
        <defs>
          <linearGradient id={gid} x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor={c1} />
            <stop offset="55%" stopColor={c2} />
            <stop offset="100%" stopColor={c3} />
          </linearGradient>
          {/* Static glow — applied once, never animated or pulsed */}
          <filter id={fid} x="-40%" y="-40%" width="180%" height="180%">
            <feGaussianBlur stdDeviation={Math.max(1.2, stroke * 0.35)} result="blur" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>
        <circle className="fit-ring-track" cx={mid} cy={mid} r={r} fill="none" strokeWidth={stroke} />
        <circle
          className="fit-ring-progress"
          cx={mid} cy={mid} r={r} fill="none"
          stroke={`url(#${gid})`}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={circ}
          strokeDashoffset={circ * (1 - pct / 100)}
          transform={`rotate(-90 ${mid} ${mid})`}
          filter={`url(#${fid})`}
        />
        <text
          className="fit-ring-num"
          x="50%" y={textY} dominantBaseline="central" textAnchor="middle"
          fontSize={numSize} fontWeight={700}
          fontFamily="var(--font-mono), 'JetBrains Mono', monospace"
        >{num}</text>
        {tier && !compact && (
          <text
            className="fit-ring-tier"
            x="50%" y={mid + size * 0.22} dominantBaseline="central" textAnchor="middle"
            fontSize={Math.max(7, size * 0.145)} fontWeight={700}
            fontFamily="var(--font-sans), Inter, sans-serif"
          >{tier}</text>
        )}
      </svg>
      {label && <div className="ring-label">{label}</div>}
      {caption && <div className="ring-label">{caption}</div>}
    </div>
  );
}
