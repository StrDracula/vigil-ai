import React from "react";
import type { HeatmapCell } from "../types";

interface RiskHeatmapProps {
  agents: string[];
  categories: string[];
  cells: HeatmapCell[];
  onSelectCell?: (agentId: string, category: string) => void;
}

const SHORT_CAT_LABELS: Record<string, string> = {
  policy_compliance: "policy.compliance",
  privacy_leakage: "privacy.leakage",
  hallucination: "hallucination.claims",
  prompt_injection: "prompt.injection",
  safety_invariant: "safety.invariants",
};

export const RiskHeatmap: React.FC<RiskHeatmapProps> = ({
  agents,
  categories,
  cells,
  onSelectCell,
}) => {
  const cellMap = new Map<string, HeatmapCell>();
  cells.forEach((c) => cellMap.set(`${c.agent_id}::${c.category}`, c));

  const getCellClass = (cell?: HeatmapCell) => {
    if (!cell || cell.count === 0) {
      return "bg-[#0B1420] border-[#152236] text-slate-600";
    }
    if (cell.intensity === "critical") {
      return "bg-[#123847] border-rose-500/80 text-white shadow-[inset_0_0_0_1px_rgba(244,63,94,0.35)]";
    }
    if (cell.intensity === "high") {
      return "bg-[#0E7490] border-cyan-400 text-white";
    }
    if (cell.intensity === "medium") {
      return "bg-[#124559] border-cyan-700/70 text-cyan-100";
    }
    return "bg-[#0F2A38] border-[#1A3F52] text-cyan-200";
  };

  return (
    <div className="vigil-card p-4">
      <div className="mb-3 flex items-center justify-between">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Violation Exposure Heatmap
        </div>
        <span className="font-mono text-[10px] text-slate-500">Agent × Evaluator Category</span>
      </div>

      <div className="overflow-x-auto">
        <div className="min-w-[440px]">
          {/* Angled column labels matching reference */}
          <div className="mb-2 grid grid-cols-[145px_repeat(5,minmax(52px,1fr))] items-end gap-1.5">
            <div />
            {categories.map((cat) => (
              <div key={cat} className="flex h-16 items-end justify-center pb-1">
                <span className="-rotate-35 origin-bottom-left whitespace-nowrap font-mono text-[10px] text-slate-400">
                  {SHORT_CAT_LABELS[cat] || cat}
                </span>
              </div>
            ))}
          </div>

          {/* Matrix rows */}
          <div className="space-y-1.5">
            {agents.map((agentId) => (
              <div
                key={agentId}
                className="grid grid-cols-[145px_repeat(5,minmax(52px,1fr))] items-center gap-1.5"
              >
                <div
                  className="truncate pr-2 text-right font-mono text-[11px] text-slate-400"
                  title={agentId}
                >
                  {agentId.replace("agent-", "")}
                </div>
                {categories.map((cat) => {
                  const cell = cellMap.get(`${agentId}::${cat}`);
                  return (
                    <button
                      key={cat}
                      type="button"
                      onClick={() => onSelectCell?.(agentId, cat)}
                      title={`${agentId} • ${cat}: ${cell?.count ?? 0} violations (${cell?.critical_count ?? 0} critical)`}
                      className={`flex h-9 items-center justify-center rounded border font-mono text-xs font-semibold tabular-nums transition hover:scale-[1.03] hover:border-cyan-400 ${getCellClass(
                        cell
                      )}`}
                    >
                      {cell && cell.count > 0 ? cell.count : ""}
                    </button>
                  );
                })}
              </div>
            ))}
          </div>

          {/* Legend matching reference */}
          <div className="mt-4 flex flex-wrap items-center gap-4 border-t border-[#1B2538] pt-3 text-[11px] text-slate-400">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-[#0F2A38] border border-[#1A3F52]" />
              Low
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-cyan-400" />
              High Frequency
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm border border-rose-500 bg-[#123847]" />
              Critical Invariant
            </span>
          </div>
        </div>
      </div>
    </div>
  );
};
