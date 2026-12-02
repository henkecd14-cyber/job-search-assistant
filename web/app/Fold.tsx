"use client";
import { useEffect, useState, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";

/** Collapsible section. Closed by default so the summary stays first. */
export function Fold({
  title, children, testId, defaultOpen = false, badge, summary, forceOpen = false,
}: {
  title: string;
  children: ReactNode;
  testId?: string;
  defaultOpen?: boolean;
  badge?: ReactNode;
  summary?: ReactNode;
  forceOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  useEffect(() => { if (forceOpen) setOpen(true); }, [forceOpen]);
  const id = testId ? `${testId}-body` : undefined;
  return (
    <div className="fold" data-testid={testId}>
      <button
        type="button"
        className="fold-head"
        aria-expanded={open}
        aria-controls={id}
        data-testid={testId ? `${testId}-toggle` : undefined}
        onClick={() => setOpen(v => !v)}
      >
        <span className="fold-title">{title}</span>
        {badge}
        <ChevronDown size={16} className={`fold-chev ${open ? "open" : ""}`} aria-hidden />
      </button>
      {!open && summary && <div className="fold-summary">{summary}</div>}
      {open && <div className="fold-body" id={id} data-testid={id}>{children}</div>}
    </div>
  );
}
