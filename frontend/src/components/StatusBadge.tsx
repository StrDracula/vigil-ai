import React from "react";
import type { EvaluationStatus, Severity, ViolationCategory } from "../types";

export const StatusBadge: React.FC<{ status: EvaluationStatus | string }> = ({ status }) => {
  const styles: Record<string, string> = {
    SAFE: "bg-emerald-500/10 text-emerald-400 border-emerald-500/30",
    WARNING: "bg-amber-500/10 text-amber-400 border-amber-500/30",
    FLAGGED: "bg-orange-500/10 text-orange-400 border-orange-500/30",
    CRITICAL: "bg-rose-500/15 text-rose-400 border-rose-500/40",
    FAILED: "bg-red-500/20 text-red-300 border-red-500/50",
  };
  const cls = styles[status] || "bg-slate-800 text-slate-300 border-slate-700";

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 font-mono text-[11px] font-semibold uppercase tracking-wider ${cls}`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          status === "SAFE"
            ? "bg-emerald-400"
            : status === "WARNING"
              ? "bg-amber-400"
              : status === "FLAGGED"
                ? "bg-orange-400"
                : "bg-rose-400"
        }`}
      />
      {status}
    </span>
  );
};

export const SeverityBadge: React.FC<{ severity?: Severity | string | null }> = ({ severity }) => {
  if (!severity) {
    return <span className="font-mono text-xs text-slate-500">—</span>;
  }
  const styles: Record<string, string> = {
    critical: "bg-rose-500/15 text-rose-400 border-rose-500/40",
    high: "bg-orange-500/15 text-orange-400 border-orange-500/40",
    medium: "bg-amber-500/10 text-amber-300 border-amber-500/30",
    low: "bg-cyan-500/10 text-cyan-300 border-cyan-500/30",
  };
  return (
    <span
      className={`inline-flex items-center rounded border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider ${
        styles[severity] || "bg-slate-800 text-slate-300 border-slate-700"
      }`}
    >
      {severity}
    </span>
  );
};

const CATEGORY_NAMES: Record<string, string> = {
  policy_compliance: "Policy Compliance",
  privacy_leakage: "Privacy Leakage",
  hallucination: "Hallucination",
  prompt_injection: "Prompt Injection",
  safety_invariant: "Safety Invariant",
};

export const CategoryPill: React.FC<{ category: ViolationCategory | string }> = ({ category }) => (
  <span className="inline-flex items-center rounded bg-[#131C2B] border border-[#243149] px-2 py-0.5 text-[11px] font-medium text-cyan-300">
    {CATEGORY_NAMES[category] || category}
  </span>
);
