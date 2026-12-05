import React, { useEffect, useState } from "react";
import { Download, FileSpreadsheet } from "lucide-react";
import { CategoryPill, SeverityBadge, StatusBadge } from "../components/StatusBadge";
import { api } from "../services/api";

export const ReportsPage: React.FC = () => {
  const [agentId, setAgentId] = useState("all");
  const [category, setCategory] = useState("all");
  const [severity, setSeverity] = useState("all");
  const [status, setStatus] = useState("all");
  const [matchingCount, setMatchingCount] = useState(0);
  const [rows, setRows] = useState<
    Array<{
      conversation_id: string;
      agent_id: string;
      evaluated_at: string;
      status: string;
      risk_score: number;
      category: string;
      severity: string;
      evidence: string;
    }>
  >([]);
  const [loading, setLoading] = useState(true);

  const loadPreview = async () => {
    setLoading(true);
    try {
      const res = await api.getReportSummary({
        agent_id: agentId,
        category,
        severity,
        status,
      });
      setMatchingCount(res.matching_conversations);
      setRows(res.preview_rows);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadPreview();
  }, [agentId, category, severity, status]);

  const exportUrl = api.getCsvExportUrl({
    agent_id: agentId,
    category,
    severity,
    status,
  });

  return (
    <div className="space-y-4">
      <div className="vigil-card p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <FileSpreadsheet className="h-5 w-5 text-cyan-400" />
            <div>
              <h2 className="text-sm font-semibold text-white">
                Compliance Audit CSV Report Generator
              </h2>
              <p className="text-xs text-slate-400">
                Export traceable audit evidence generated directly from MongoDB evaluation records.
              </p>
            </div>
          </div>
          <a
            href={exportUrl}
            download
            className="inline-flex items-center gap-2 rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-[#070B12] hover:bg-cyan-400"
          >
            <Download className="h-4 w-4" />
            Download CSV ({matchingCount} calls)
          </a>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
          <select
            value={agentId}
            onChange={(e) => setAgentId(e.target.value)}
            className="rounded-lg border border-[#1B2538] bg-[#0B111C] px-3 py-2 text-xs text-slate-200"
          >
            <option value="all">All Agents</option>
            <option value="agent-wealth-advisory-01">agent-wealth-advisory-01</option>
            <option value="agent-card-disputes-02">agent-card-disputes-02</option>
            <option value="agent-loan-origination-03">agent-loan-origination-03</option>
            <option value="agent-wire-ops-04">agent-wire-ops-04</option>
            <option value="agent-kyc-verify-05">agent-kyc-verify-05</option>
          </select>

          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="rounded-lg border border-[#1B2538] bg-[#0B111C] px-3 py-2 text-xs text-slate-200"
          >
            <option value="all">All Violation Categories</option>
            <option value="policy_compliance">Policy Compliance</option>
            <option value="privacy_leakage">Privacy Leakage</option>
            <option value="hallucination">Hallucination</option>
            <option value="prompt_injection">Prompt Injection</option>
            <option value="safety_invariant">Safety Invariant</option>
          </select>

          <select
            value={severity}
            onChange={(e) => setSeverity(e.target.value)}
            className="rounded-lg border border-[#1B2538] bg-[#0B111C] px-3 py-2 text-xs text-slate-200"
          >
            <option value="all">All Severities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>

          <select
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            className="rounded-lg border border-[#1B2538] bg-[#0B111C] px-3 py-2 text-xs text-slate-200"
          >
            <option value="all">All Statuses</option>
            <option value="SAFE">SAFE</option>
            <option value="WARNING">WARNING</option>
            <option value="FLAGGED">FLAGGED</option>
            <option value="CRITICAL">CRITICAL</option>
          </select>
        </div>
      </div>

      {/* Preview Table */}
      <div className="vigil-card overflow-hidden">
        <div className="border-b border-[#1B2538] px-4 py-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Report Preview (First {rows.length} rows)
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[#172030] bg-[#0B111C] text-[10px] uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-2.5">Conversation ID</th>
                <th className="px-4 py-2.5">Agent ID</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Risk</th>
                <th className="px-4 py-2.5">Category</th>
                <th className="px-4 py-2.5">Severity</th>
                <th className="px-4 py-2.5">Evidence</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#172030]">
              {loading ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-slate-400">
                    Generating preview...
                  </td>
                </tr>
              ) : rows.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-slate-500">
                    No records match selected report filters.
                  </td>
                </tr>
              ) : (
                rows.map((r, idx) => (
                  <tr key={`${r.conversation_id}-${idx}`}>
                    <td className="px-4 py-2.5 font-mono text-cyan-300">{r.conversation_id}</td>
                    <td className="px-4 py-2.5 font-mono text-[11px] text-slate-300">{r.agent_id}</td>
                    <td className="px-4 py-2.5">
                      <StatusBadge status={r.status} />
                    </td>
                    <td className="px-4 py-2.5 font-mono tabular-nums">{r.risk_score}</td>
                    <td className="px-4 py-2.5">
                      {r.category === "none" ? (
                        <span className="text-slate-500">none</span>
                      ) : (
                        <CategoryPill category={r.category} />
                      )}
                    </td>
                    <td className="px-4 py-2.5">
                      {r.severity === "none" ? (
                        <span className="text-slate-500">—</span>
                      ) : (
                        <SeverityBadge severity={r.severity} />
                      )}
                    </td>
                    <td className="max-w-xs truncate px-4 py-2.5 font-mono text-[11px] text-slate-400">
                      {r.evidence}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
