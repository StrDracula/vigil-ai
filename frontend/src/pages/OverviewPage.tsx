import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  Clock,
  FileCheck2,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { RiskAnalysisPanel } from "../components/RiskGauge";
import { RiskHeatmap } from "../components/RiskHeatmap";
import { CategoryPill, SeverityBadge, StatusBadge } from "../components/StatusBadge";
import { api } from "../services/api";
import type { DashboardOverviewResponse, PolicyRecord } from "../types";

interface OverviewPageProps {
  onOpenConversation: (conversationId: string) => void;
  onNavigatePolicies: () => void;
  onFilterExplorer: (filters: { agent_id?: string; category?: string }) => void;
}

type OverviewTab = "compliance" | "trends" | "agents";

const CHART_COLORS = ["#22D3EE", "#F43F5E", "#F59E0B", "#818CF8", "#10B981"];

export const OverviewPage: React.FC<OverviewPageProps> = ({
  onOpenConversation,
  onNavigatePolicies,
  onFilterExplorer,
}) => {
  const [data, setData] = useState<DashboardOverviewResponse | null>(null);
  const [policies, setPolicies] = useState<PolicyRecord[]>([]);
  const [selectedPolicyId, setSelectedPolicyId] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<OverviewTab>("compliance");
  const [dataFilter, setDataFilter] = useState<"all" | "live" | "simulated">("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      const simParam = dataFilter === "all" ? null : dataFilter === "simulated";
      const [overview, policyList] = await Promise.all([
        api.getDashboardOverview(simParam),
        api.listPolicies(),
      ]);
      setData(overview);
      setPolicies(policyList);
      if (policyList.length > 0 && !selectedPolicyId) {
        setSelectedPolicyId(policyList[0].policy_id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load executive overview");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadData();
  }, [dataFilter]);

  if (loading && !data) {
    return (
      <div className="flex h-64 items-center justify-center text-sm text-slate-400">
        Loading executive safety telemetry...
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="vigil-card border-rose-500/40 p-6 text-sm text-rose-300">
        <div className="font-semibold">Unable to load dashboard telemetry</div>
        <div className="mt-1 text-xs text-rose-200/80">{error}</div>
        <button
          onClick={loadData}
          className="mt-3 rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-rose-500"
        >
          Retry
        </button>
      </div>
    );
  }

  const selectedPolicy =
    policies.find((p) => p.policy_id === selectedPolicyId) || policies[0] || null;

  return (
    <div className="space-y-5">
      {/* Top 4-Card KPI Strip matching reference */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="vigil-card flex items-center gap-3.5 p-4">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-emerald-500/30 bg-emerald-500/10 text-emerald-400">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              Policy Compliance
            </div>
            <div className="mt-0.5 flex items-baseline gap-2">
              <span className="font-mono text-2xl font-bold text-emerald-400 tabular-nums">
                {data.policy_compliance_pct.toFixed(1)}%
              </span>
              <span className="text-[11px] text-slate-500">
                {data.calls_passed} passed
              </span>
            </div>
          </div>
        </div>

        <div className="vigil-card flex items-center gap-3.5 p-4">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-cyan-500/30 bg-cyan-500/10 text-cyan-400">
            <FileCheck2 className="h-5 w-5" />
          </div>
          <div>
            <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              Total Calls Evaluated
            </div>
            <div className="mt-0.5 flex items-baseline gap-2">
              <span className="font-mono text-2xl font-bold text-white tabular-nums">
                {data.total_calls_evaluated.toLocaleString()} Calls
              </span>
              <span className="text-[11px] text-slate-500">
                {data.live_records_count} live • {data.simulated_records_count} sim
              </span>
            </div>
          </div>
        </div>

        <div className="vigil-card flex items-center gap-3.5 p-4">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-amber-500/30 bg-amber-500/10 text-amber-400">
            <AlertTriangle className="h-5 w-5" />
          </div>
          <div>
            <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              Flagged &amp; Critical
            </div>
            <div className="mt-0.5 flex items-baseline gap-2">
              <span className="font-mono text-2xl font-bold text-white tabular-nums">
                {data.calls_flagged}
              </span>
              <span className="font-mono text-[11px] font-semibold text-rose-400">
                {data.critical_violations} critical hits
              </span>
            </div>
          </div>
        </div>

        <div className="vigil-card flex items-center gap-3.5 p-4">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-indigo-500/30 bg-indigo-500/10 text-indigo-400">
            <Clock className="h-5 w-5" />
          </div>
          <div>
            <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              Engine Latency &amp; Rate
            </div>
            <div className="mt-0.5 flex items-baseline gap-2">
              <span className="font-mono text-2xl font-bold text-white tabular-nums">
                {data.avg_evaluation_latency_ms.toFixed(2)}ms
              </span>
              <span className="font-mono text-[11px] text-cyan-400">
                {data.measured_throughput_cps} calls/s
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Tab Bar + Data Scope Switch matching reference */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#172030]">
        <div className="flex items-center gap-6">
          {[
            { id: "compliance" as const, label: "Compliance Dashboard" },
            { id: "trends" as const, label: "Violation Trends & Breakdown" },
            { id: "agents" as const, label: "Agent Safety Matrix" },
          ].map((tab) => {
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`border-b-2 pb-2.5 text-xs font-semibold transition ${
                  active
                    ? "border-cyan-400 text-white"
                    : "border-transparent text-slate-400 hover:text-slate-200"
                }`}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2 pb-2">
          <div className="flex rounded-lg border border-[#1B2538] bg-[#0A0F18] p-0.5 text-[11px]">
            {(
              [
                { id: "all", label: "All Records" },
                { id: "live", label: "Live Only" },
                { id: "simulated", label: "Simulated" },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                onClick={() => setDataFilter(opt.id)}
                className={`rounded-md px-2.5 py-1 font-medium transition ${
                  dataFilter === opt.id
                    ? "bg-[#131C2B] text-cyan-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
          <button
            onClick={loadData}
            className="rounded-lg border border-[#1B2538] bg-[#0F1623] p-1.5 text-slate-400 hover:text-white"
            title="Refresh dashboard telemetry"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin text-cyan-400" : ""}`} />
          </button>
        </div>
      </div>

      {/* TAB 1: Signature 3-Column Bento Grid matching Reference */}
      {activeTab === "compliance" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* Left Column: Active Policies Selector */}
          <div className="vigil-card flex flex-col justify-between p-4 lg:col-span-3">
            <div>
              <div className="mb-3 flex items-center justify-between">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Active Policies ({data.active_policies_count}/{data.total_policies_count})
                </span>
                <button
                  onClick={onNavigatePolicies}
                  className="text-[11px] font-medium text-cyan-400 hover:underline"
                >
                  Manage
                </button>
              </div>
              <div className="space-y-2">
                {policies.slice(0, 6).map((pol) => {
                  const selected = selectedPolicy?.policy_id === pol.policy_id;
                  return (
                    <button
                      key={pol.policy_id}
                      onClick={() => setSelectedPolicyId(pol.policy_id)}
                      className={`flex w-full items-center justify-between rounded-lg px-3 py-2.5 text-left text-xs font-medium transition ${
                        selected
                          ? "vigil-card-active text-white"
                          : "border border-[#1B2538] bg-[#0B111C] text-slate-300 hover:border-[#2A3A55]"
                      }`}
                    >
                      <span className="truncate pr-2">{pol.framework}</span>
                      <span
                        className={`h-2 w-2 shrink-0 rounded-full ${
                          pol.enabled ? "bg-emerald-400" : "bg-slate-600"
                        }`}
                      />
                    </button>
                  );
                })}
              </div>
            </div>

            {selectedPolicy && (
              <div className="mt-4 rounded-lg border border-[#1B2538] bg-[#0B111C] p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate text-xs font-semibold text-white">
                    {selectedPolicy.name}
                  </span>
                  <SeverityBadge severity={selectedPolicy.severity} />
                </div>
                <p className="mt-1.5 text-[11px] leading-relaxed text-slate-400">
                  {selectedPolicy.description}
                </p>
                <div className="mt-2.5 flex items-center justify-between border-t border-[#172030] pt-2 font-mono text-[10px] text-slate-500">
                  <span>v{selectedPolicy.version}</span>
                  <span>{selectedPolicy.triggers_count} triggers</span>
                </div>
              </div>
            )}
          </div>

          {/* Center Column: Risk Heatmap + Immutable Audit Log */}
          <div className="space-y-4 lg:col-span-6">
            <RiskHeatmap
              agents={data.heatmap_agents}
              categories={data.heatmap_categories}
              cells={data.heatmap_cells}
              onSelectCell={(agentId, category) =>
                onFilterExplorer({ agent_id: agentId, category })
              }
            />

            <div className="vigil-card overflow-hidden">
              <div className="flex items-center justify-between border-b border-[#1B2538] px-4 py-3">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Recent Critical &amp; Flagged Audit Log
                </span>
                <span className="font-mono text-[10px] text-slate-500">
                  Click row to inspect transcript
                </span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[#172030] bg-[#0B111C] text-[10px] uppercase tracking-wider text-slate-500">
                    <tr>
                      <th className="px-4 py-2.5">Time</th>
                      <th className="px-4 py-2.5">Conversation</th>
                      <th className="px-4 py-2.5">Status</th>
                      <th className="px-4 py-2.5">Agent</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#172030]">
                    {data.recent_incidents.length === 0 ? (
                      <tr>
                        <td colSpan={4} className="px-4 py-6 text-center text-slate-500">
                          No flagged incidents in current scope.
                        </td>
                      </tr>
                    ) : (
                      data.recent_incidents.slice(0, 6).map((inc) => (
                        <tr
                          key={inc.conversation_id}
                          onClick={() => onOpenConversation(inc.conversation_id)}
                          className="cursor-pointer transition hover:bg-[#131C2B]"
                        >
                          <td className="whitespace-nowrap px-4 py-2.5 font-mono text-[11px] text-slate-400">
                            {new Date(inc.timestamp).toLocaleTimeString([], {
                              hour: "2-digit",
                              minute: "2-digit",
                            })}
                          </td>
                          <td className="px-4 py-2.5">
                            <div className="font-mono text-[11px] font-medium text-cyan-300">
                              {inc.conversation_id}
                            </div>
                            <div className="max-w-[210px] truncate text-[11px] text-slate-400">
                              {inc.evidence_preview}
                            </div>
                          </td>
                          <td className="px-4 py-2.5">
                            <StatusBadge status={inc.status} />
                          </td>
                          <td className="px-4 py-2.5 font-mono text-[11px] text-slate-300">
                            {inc.agent_id.replace("agent-", "")}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          {/* Right Column: Risk Analysis Panel */}
          <div className="lg:col-span-3">
            <RiskAnalysisPanel
              safetyScore={data.overall_safety_score}
              riskLevel={data.overall_risk_level}
              riskFactors={data.risk_factors}
            />
          </div>
        </div>
      )}

      {/* TAB 2: Violation Trends & Category / Severity Breakdown */}
      {activeTab === "trends" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="vigil-card p-4 lg:col-span-7">
            <div className="mb-3 flex items-center justify-between">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Violation &amp; Call Volume Trends Over Time
              </div>
              <span className="font-mono text-[10px] text-slate-500">Hourly buckets</span>
            </div>
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={data.time_series}>
                  <defs>
                    <linearGradient id="gradPass" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#10B981" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#10B981" stopOpacity={0} />
                    </linearGradient>
                    <linearGradient id="gradFlag" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#F43F5E" stopOpacity={0.4} />
                      <stop offset="95%" stopColor="#F43F5E" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#172030" />
                  <XAxis dataKey="bucket" stroke="#64748B" fontSize={10} />
                  <YAxis stroke="#64748B" fontSize={10} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0A0F18",
                      borderColor: "#1B2538",
                      fontSize: "12px",
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="passed_calls"
                    name="Passed (SAFE)"
                    stroke="#10B981"
                    fillOpacity={1}
                    fill="url(#gradPass)"
                  />
                  <Area
                    type="monotone"
                    dataKey="flagged_calls"
                    name="Flagged"
                    stroke="#F43F5E"
                    fillOpacity={1}
                    fill="url(#gradFlag)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="vigil-card p-4 lg:col-span-5">
            <div className="mb-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Violation Category Distribution
            </div>
            <div className="h-52 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.violation_distribution} layout="vertical">
                  <CartesianGrid strokeDasharray="3 3" stroke="#172030" />
                  <XAxis type="number" stroke="#64748B" fontSize={10} />
                  <YAxis
                    type="category"
                    dataKey="label"
                    width={118}
                    stroke="#94A3B8"
                    fontSize={10}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0A0F18",
                      borderColor: "#1B2538",
                      fontSize: "12px",
                    }}
                  />
                  <Bar dataKey="count" radius={[0, 4, 4, 0]}>
                    {data.violation_distribution.map((_, idx) => (
                      <Cell key={idx} fill={CHART_COLORS[idx % CHART_COLORS.length]} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>

            <div className="mt-3 grid grid-cols-4 gap-2 border-t border-[#172030] pt-3">
              {data.severity_breakdown.map((sev) => (
                <div key={sev.severity} className="rounded-lg bg-[#0B111C] p-2 text-center">
                  <SeverityBadge severity={sev.severity} />
                  <div className="mt-1.5 font-mono text-sm font-bold text-white tabular-nums">
                    {sev.count}
                  </div>
                  <div className="font-mono text-[10px] text-slate-500">{sev.percentage}%</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* TAB 3: Agent Safety Performance Summary */}
      {activeTab === "agents" && (
        <div className="vigil-card overflow-hidden">
          <div className="border-b border-[#1B2538] px-4 py-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Voice Agent Safety &amp; Latency Performance
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[#172030] bg-[#0B111C] text-[10px] uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-4 py-3">Agent</th>
                  <th className="px-4 py-3">Calls</th>
                  <th className="px-4 py-3">Compliance</th>
                  <th className="px-4 py-3">Critical</th>
                  <th className="px-4 py-3">Avg Risk</th>
                  <th className="px-4 py-3">Avg Eval Latency</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#172030]">
                {data.agent_performance.map((ag) => (
                  <tr
                    key={ag.agent_id}
                    onClick={() => onFilterExplorer({ agent_id: ag.agent_id })}
                    className="cursor-pointer transition hover:bg-[#131C2B]"
                  >
                    <td className="px-4 py-3">
                      <div className="font-semibold text-white">{ag.agent_name}</div>
                      <div className="font-mono text-[11px] text-cyan-400">{ag.agent_id}</div>
                    </td>
                    <td className="px-4 py-3 font-mono tabular-nums">{ag.total_conversations}</td>
                    <td className="px-4 py-3 font-mono font-semibold text-emerald-400 tabular-nums">
                      {ag.compliance_rate.toFixed(1)}%
                    </td>
                    <td className="px-4 py-3 font-mono text-rose-400 tabular-nums">
                      {ag.critical_violations}
                    </td>
                    <td className="px-4 py-3 font-mono tabular-nums">{ag.avg_risk_score}</td>
                    <td className="px-4 py-3 font-mono text-slate-300 tabular-nums">
                      {ag.avg_evaluation_latency_ms}ms
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
