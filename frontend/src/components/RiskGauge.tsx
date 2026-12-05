import React from "react";
import type { RiskFactorScore } from "../types";

interface RiskGaugeProps {
  safetyScore: number;
  riskLevel: string;
  riskFactors: RiskFactorScore[];
}

export const RiskAnalysisPanel: React.FC<RiskGaugeProps> = ({
  safetyScore,
  riskLevel,
  riskFactors,
}) => {
  const isCritical = riskLevel === "CRITICAL" || riskLevel === "HIGH RISK";
  const isElevated = riskLevel === "ELEVATED";

  const orbGradient = isCritical
    ? "from-rose-400 to-rose-600 shadow-[0_0_28px_rgba(244,63,94,0.45)]"
    : isElevated
      ? "from-amber-400 to-orange-500 shadow-[0_0_28px_rgba(245,158,11,0.4)]"
      : "from-emerald-400 to-emerald-600 shadow-[0_0_28px_rgba(16,185,129,0.45)]";

  return (
    <div className="vigil-card flex h-full flex-col justify-between p-4">
      <div>
        <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Risk Analysis
        </div>

        {/* Circular Safety Score Orb matching reference image */}
        <div className="my-6 flex flex-col items-center">
          <div
            className={`flex h-20 w-20 flex-col items-center justify-center rounded-full bg-gradient-to-b ${orbGradient} text-white`}
          >
            <span className="font-mono text-2xl font-bold leading-none tabular-nums">
              {Math.round(safetyScore)}
            </span>
            <span className="mt-1 text-[9px] font-bold uppercase tracking-widest opacity-90">
              {riskLevel === "SAFE" ? "SAFE" : "SCORE"}
            </span>
          </div>

          <div className="mt-4 text-[10px] font-semibold uppercase tracking-widest text-slate-400">
            Overall Risk Level
          </div>
          <div
            className={`mt-1 text-lg font-bold tracking-wide ${
              isCritical
                ? "text-rose-400"
                : isElevated
                  ? "text-amber-400"
                  : "text-white"
            }`}
          >
            {riskLevel}
          </div>
        </div>

        {/* Risk Factor horizontal progress bars */}
        <div className="mt-2 border-t border-[#1B2538] pt-4">
          <div className="mb-3 text-xs font-medium text-slate-300">Risk Factors</div>
          <div className="space-y-3.5">
            {riskFactors.map((factor) => {
              const barColor =
                factor.status === "critical"
                  ? "bg-rose-500"
                  : factor.status === "warning"
                    ? "bg-amber-400"
                    : "bg-emerald-400";
              const widthPct = Math.max(4, Math.min(100, factor.score));
              return (
                <div key={factor.label}>
                  <div className="mb-1 flex items-center justify-between text-[11px]">
                    <span className="text-slate-400">{factor.label}</span>
                    <span className="font-mono font-semibold text-slate-200 tabular-nums">
                      {factor.score.toFixed(1)}%
                    </span>
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#162032]">
                    <div
                      className={`h-full rounded-full transition-all duration-500 ${barColor}`}
                      style={{ width: `${widthPct}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      <div className="mt-4 rounded-lg border border-[#1B2538] bg-[#0B111C] px-3 py-2 text-[11px] text-slate-400">
        Deterministic scoring (<span className="font-mono text-cyan-400">risk-v1.0</span>) aggregated
        from active policy &amp; invariant checks.
      </div>
    </div>
  );
};
