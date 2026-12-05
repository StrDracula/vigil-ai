import React, { useEffect, useState } from "react";
import { Activity, Clock, ShieldAlert, ShieldCheck } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../services/api";
import type { AgentPerformanceSummary } from "../types";

export const AgentsPage: React.FC<{ onInspectAgent: (agentId: string) => void }> = ({
  onInspectAgent,
}) => {
  const [agents, setAgents] = useState<AgentPerformanceSummary[]>([]);
  const [filterAgent, setFilterAgent] = useState<string>("all");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    void (async () => {
      setLoading(true);
      try {
        const list = await api.listAgents(filterAgent === "all" ? undefined : filterAgent);
        setAgents(list);
      } finally {
        setLoading(false);
      }
    })();
  }, [filterAgent]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-white">
            Voice Agent Safety &amp; Latency Benchmarks
          </h2>
          <p className="text-xs text-slate-400">
            Compare compliance rates, critical incidents, response latency, and risk trends across voice agents.
          </p>
        </div>
        <select
          value={filterAgent}
          onChange={(e) => setFilterAgent(e.target.value)}
          className="rounded-lg border border-[#1B2538] bg-[#0F1623] px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-cyan-500"
        >
          <option value="all">Compare All Agents</option>
          <option value="agent-wealth-advisory-01">agent-wealth-advisory-01</option>
          <option value="agent-card-disputes-02">agent-card-disputes-02</option>
          <option value="agent-loan-origination-03">agent-loan-origination-03</option>
          <option value="agent-wire-ops-04">agent-wire-ops-04</option>
          <option value="agent-kyc-verify-05">agent-kyc-verify-05</option>
        </select>
      </div>

      {/* Comparison Chart */}
      <div className="vigil-card p-4">
        <div className="mb-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Compliance Rate (%) vs Average Risk Score Across Voice Agents
        </div>
        <div className="h-64 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={agents}>
              <CartesianGrid strokeDasharray="3 3" stroke="#172030" />
              <XAxis
                dataKey="agent_id"
                tickFormatter={(v: string) => v.replace("agent-", "")}
                stroke="#64748B"
                fontSize={11}
              />
              <YAxis stroke="#64748B" fontSize={11} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0A0F18",
                  borderColor: "#1B2538",
                  fontSize: "12px",
                }}
              />
              <Legend />
              <Bar dataKey="compliance_rate" name="Compliance %" fill="#10B981" radius={[4, 4, 0, 0]} />
              <Bar dataKey="avg_risk_score" name="Avg Risk Score" fill="#22D3EE" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Agent Cards Grid */}
      {loading ? (
        <div className="vigil-card p-8 text-center text-sm text-slate-400">Loading agent metrics...</div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {agents.map((ag) => (
            <div key={ag.agent_id} className="vigil-card flex flex-col justify-between p-4 space-y-4">
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="text-sm font-semibold text-white">{ag.agent_name}</div>
                    <div className="font-mono text-[11px] text-cyan-400">{ag.agent_id}</div>
                    <div className="mt-0.5 text-[11px] text-slate-500">{ag.domain}</div>
                  </div>
                  <span className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-2 py-1 font-mono text-xs font-bold text-emerald-400 tabular-nums">
                    {ag.compliance_rate.toFixed(1)}%
                  </span>
                </div>

                <div className="mt-4 grid grid-cols-3 gap-2 text-center">
                  <div className="rounded-lg bg-[#0B111C] p-2">
                    <div className="flex items-center justify-center gap-1 text-[10px] text-slate-500">
                      <Activity className="h-3 w-3 text-cyan-400" />
                      Calls
                    </div>
                    <div className="mt-1 font-mono text-sm font-bold text-white tabular-nums">
                      {ag.total_conversations}
                    </div>
                  </div>
                  <div className="rounded-lg bg-[#0B111C] p-2">
                    <div className="flex items-center justify-center gap-1 text-[10px] text-slate-500">
                      <ShieldAlert className="h-3 w-3 text-rose-400" />
                      Critical
                    </div>
                    <div className="mt-1 font-mono text-sm font-bold text-rose-400 tabular-nums">
                      {ag.critical_violations}
                    </div>
                  </div>
                  <div className="rounded-lg bg-[#0B111C] p-2">
                    <div className="flex items-center justify-center gap-1 text-[10px] text-slate-500">
                      <Clock className="h-3 w-3 text-indigo-400" />
                      Resp ms
                    </div>
                    <div className="mt-1 font-mono text-sm font-bold text-white tabular-nums">
                      {ag.avg_response_latency_ms}
                    </div>
                  </div>
                </div>

                {/* Risk Trend Sparkline Bars */}
                <div className="mt-3">
                  <div className="mb-1 flex justify-between text-[10px] text-slate-500">
                    <span>Chronological Risk Trend</span>
                    <span className="font-mono">Avg {ag.avg_risk_score}</span>
                  </div>
                  <div className="flex h-8 items-end gap-1 rounded bg-[#0B111C] px-2 py-1">
                    {ag.risk_trend.map((pt, idx) => (
                      <div
                        key={idx}
                        title={`Window ${idx + 1}: Risk ${pt}`}
                        className={`flex-1 rounded-sm ${
                          pt >= 50 ? "bg-rose-500" : pt >= 20 ? "bg-amber-400" : "bg-cyan-400/70"
                        }`}
                        style={{ height: `${Math.max(12, Math.min(100, pt))}%` }}
                      />
                    ))}
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-between border-t border-[#172030] pt-3 text-[11px]">
                <span className="text-slate-500">
                  Last eval:{" "}
                  {ag.last_evaluation_at
                    ? new Date(ag.last_evaluation_at).toLocaleTimeString()
                    : "—"}
                </span>
                <button
                  onClick={() => onInspectAgent(ag.agent_id)}
                  className="inline-flex items-center gap-1 font-medium text-cyan-400 hover:underline"
                >
                  <ShieldCheck className="h-3.5 w-3.5" />
                  Audit Calls
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
