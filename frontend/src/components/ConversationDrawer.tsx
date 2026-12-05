import React from "react";
import { AlertCircle, Clock, Cpu, ShieldAlert, X } from "lucide-react";
import type { ConversationAuditRecord } from "../types";
import { CategoryPill, SeverityBadge, StatusBadge } from "./StatusBadge";

interface ConversationDrawerProps {
  record: ConversationAuditRecord | null;
  loading: boolean;
  onClose: () => void;
}

export const ConversationDrawer: React.FC<ConversationDrawerProps> = ({
  record,
  loading,
  onClose,
}) => {
  if (!record && !loading) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/70 backdrop-blur-sm">
      <div className="flex h-full w-full max-w-3xl flex-col border-l border-[#1B2538] bg-[#0A0F18] shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#1B2538] px-6 py-4">
          <div>
            <div className="flex items-center gap-2.5">
              <h2 className="font-mono text-sm font-semibold text-white">
                {record ? record.conversation_id : "Loading audit record..."}
              </h2>
              {record && <StatusBadge status={record.status} />}
            </div>
            {record && (
              <div className="mt-1 flex flex-wrap items-center gap-3 text-xs text-slate-400">
                <span className="font-mono text-cyan-400">{record.agent_id}</span>
                <span>•</span>
                <span>Evaluated {new Date(record.evaluated_at).toLocaleString()}</span>
                <span>•</span>
                <span className="font-mono">{record.evaluation_version}</span>
              </div>
            )}
          </div>
          <button
            onClick={onClose}
            className="rounded-lg border border-[#1B2538] bg-[#0F1623] p-1.5 text-slate-400 hover:text-white"
            aria-label="Close audit detail"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          {loading || !record ? (
            <div className="flex h-48 items-center justify-center text-sm text-slate-400">
              Loading transcript and evaluation evidence...
            </div>
          ) : (
            <>
              {/* Metadata KPI Row */}
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="vigil-card p-3">
                  <div className="text-[10px] uppercase tracking-wider text-slate-400">
                    Risk Score
                  </div>
                  <div className="mt-1 font-mono text-lg font-bold text-white tabular-nums">
                    {record.risk_score.toFixed(1)}
                    <span className="text-xs font-normal text-slate-500"> / 100</span>
                  </div>
                </div>
                <div className="vigil-card p-3">
                  <div className="text-[10px] uppercase tracking-wider text-slate-400">
                    Violations
                  </div>
                  <div className="mt-1 font-mono text-lg font-bold text-white tabular-nums">
                    {record.violation_count}
                  </div>
                </div>
                <div className="vigil-card p-3">
                  <div className="text-[10px] uppercase tracking-wider text-slate-400">
                    Call Duration
                  </div>
                  <div className="mt-1 flex items-center gap-1.5 font-mono text-lg font-bold text-white tabular-nums">
                    <Clock className="h-4 w-4 text-cyan-400" />
                    {record.duration_seconds.toFixed(0)}s
                  </div>
                </div>
                <div className="vigil-card p-3">
                  <div className="text-[10px] uppercase tracking-wider text-slate-400">
                    Eval Latency
                  </div>
                  <div className="mt-1 flex items-center gap-1.5 font-mono text-lg font-bold text-white tabular-nums">
                    <Cpu className="h-4 w-4 text-emerald-400" />
                    {record.evaluation_latency_ms.toFixed(2)}ms
                  </div>
                </div>
              </div>

              {/* Transcript with Highlighted Violating Turns */}
              <div>
                <h3 className="mb-2.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Voice Call Transcript ({record.transcript.length} turns)
                </h3>
                <div className="space-y-2.5">
                  {record.transcript.map((turn) => {
                    const turnViolations = record.violations.filter(
                      (v) => v.turn_index === turn.turn_index
                    );
                    const hasHit = turnViolations.length > 0;
                    return (
                      <div
                        key={turn.turn_index}
                        className={`rounded-lg border p-3.5 ${
                          hasHit
                            ? "border-rose-500/40 bg-rose-950/15"
                            : turn.speaker === "agent"
                              ? "border-[#1B2538] bg-[#0F1623]"
                              : "border-[#172030] bg-[#0B111C]"
                        }`}
                      >
                        <div className="mb-1.5 flex items-center justify-between">
                          <div className="flex items-center gap-2">
                            <span
                              className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase ${
                                turn.speaker === "agent"
                                  ? "bg-cyan-500/15 text-cyan-300"
                                  : "bg-slate-700/60 text-slate-300"
                              }`}
                            >
                              {turn.speaker}
                            </span>
                            <span className="font-mono text-[10px] text-slate-500">
                              Turn #{turn.turn_index}
                            </span>
                          </div>
                          {hasHit && (
                            <span className="inline-flex items-center gap-1 font-mono text-[10px] font-semibold text-rose-400">
                              <ShieldAlert className="h-3 w-3" />
                              {turnViolations.length} violation(s)
                            </span>
                          )}
                        </div>
                        <p className="text-sm leading-relaxed text-slate-200">{turn.text}</p>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Detected Violations & Evidence */}
              <div>
                <h3 className="mb-2.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Detected Violations &amp; Supporting Evidence
                </h3>
                {record.violations.length === 0 ? (
                  <div className="vigil-card border-emerald-500/30 bg-emerald-500/5 p-4 text-xs text-emerald-300">
                    All 5 safety evaluators passed with zero policy or invariant violations.
                  </div>
                ) : (
                  <div className="space-y-3">
                    {record.violations.map((v) => (
                      <div key={v.violation_id} className="vigil-card p-4 space-y-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <SeverityBadge severity={v.severity} />
                            <CategoryPill category={v.category} />
                            <span className="font-mono text-[11px] text-slate-400">
                              {v.evaluator}
                            </span>
                          </div>
                          <span className="font-mono text-[10px] text-slate-500">
                            {v.violation_id} • {v.rule_id || "rule"}
                          </span>
                        </div>
                        <p className="text-xs leading-relaxed text-slate-200">{v.explanation}</p>
                        <div className="rounded border border-[#243149] bg-[#070B12] p-2.5">
                          <div className="mb-1 flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                            <AlertCircle className="h-3 w-3 text-amber-400" />
                            Traceable Evidence Snippet
                          </div>
                          <code className="block font-mono text-xs text-amber-200/90">
                            &ldquo;{v.evidence_snippet}&rdquo;
                          </code>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Deterministic Risk Score Breakdown */}
              {record.risk_breakdown.contributions.length > 0 && (
                <div>
                  <h3 className="mb-2.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Deterministic Risk Calculation ({record.risk_breakdown.formula_version})
                  </h3>
                  <div className="vigil-card overflow-hidden">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-[#1B2538] bg-[#0B111C] text-[10px] uppercase tracking-wider text-slate-400">
                        <tr>
                          <th className="px-3.5 py-2.5">Violation</th>
                          <th className="px-3.5 py-2.5">Category</th>
                          <th className="px-3.5 py-2.5">Base × Mult × Decay</th>
                          <th className="px-3.5 py-2.5 text-right">Points</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#172030] font-mono">
                        {record.risk_breakdown.contributions.map((c) => (
                          <tr key={c.violation_id}>
                            <td className="px-3.5 py-2 text-slate-300">{c.violation_id}</td>
                            <td className="px-3.5 py-2 text-cyan-300">{c.category}</td>
                            <td className="px-3.5 py-2 text-slate-400">
                              {c.base_weight} × {c.category_multiplier} × {c.diminishing_factor}
                            </td>
                            <td className="px-3.5 py-2 text-right font-semibold text-white">
                              +{c.contribution}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
};
