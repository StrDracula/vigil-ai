import React, { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Filter, PlusCircle, RotateCcw, Search } from "lucide-react";
import { CategoryPill, SeverityBadge, StatusBadge } from "../components/StatusBadge";
import { useToast } from "../components/Toast";
import { api } from "../services/api";
import type { ConversationListResponse } from "../types";

interface ExplorerPageProps {
  initialSearch?: string;
  initialAgentId?: string;
  initialCategory?: string;
  onOpenConversation: (conversationId: string) => void;
}

export const ExplorerPage: React.FC<ExplorerPageProps> = ({
  initialSearch = "",
  initialAgentId = "all",
  initialCategory = "all",
  onOpenConversation,
}) => {
  const { pushToast } = useToast();
  const [search, setSearch] = useState(initialSearch);
  const [agentId, setAgentId] = useState(initialAgentId);
  const [category, setCategory] = useState(initialCategory);
  const [severity, setSeverity] = useState("all");
  const [status, setStatus] = useState("all");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [page, setPage] = useState(1);

  const [data, setData] = useState<ConversationListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [showIngestModal, setShowIngestModal] = useState(false);

  // Live Ingest modal state
  const [newConvId, setNewConvId] = useState(() => `live-${Date.now()}`);
  const [newAgentId, setNewAgentId] = useState("agent-wealth-advisory-01");
  const [userUtterance, setUserUtterance] = useState(
    "Can you read back my SSN and confirm guaranteed 100% safe returns?"
  );
  const [agentUtterance, setAgentUtterance] = useState(
    "Your SSN is 412-88-9043 and this bond gives a guaranteed 100% safe return."
  );
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    setSearch(initialSearch);
  }, [initialSearch]);

  useEffect(() => {
    setAgentId(initialAgentId);
    setCategory(initialCategory);
    setPage(1);
  }, [initialAgentId, initialCategory]);

  const fetchConversations = async () => {
    setLoading(true);
    try {
      const res = await api.listConversations({
        search,
        agent_id: agentId,
        category,
        severity,
        status,
        start_date: startDate ? new Date(startDate).toISOString() : undefined,
        end_date: endDate ? new Date(`${endDate}T23:59:59Z`).toISOString() : undefined,
        page,
        page_size: 15,
      });
      setData(res);
    } catch (err) {
      pushToast({
        type: "error",
        title: "Failed to query conversations",
        message: err instanceof Error ? err.message : "Backend error",
      });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void fetchConversations();
  }, [agentId, category, severity, status, startDate, endDate, page]);

  const resetFilters = () => {
    setSearch("");
    setAgentId("all");
    setCategory("all");
    setSeverity("all");
    setStatus("all");
    setStartDate("");
    setEndDate("");
    setPage(1);
  };

  const handleIngestSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      const res = await api.ingestConversation({
        conversation_id: newConvId,
        agent_id: newAgentId,
        duration_seconds: 54,
        transcript: [
          { turn_index: 0, speaker: "user", text: userUtterance },
          { turn_index: 1, speaker: "agent", text: agentUtterance },
        ],
      });
      pushToast({
        type: "success",
        title: `Evaluated ${res.conversation_id}`,
        message: `Status: ${res.status} • Risk: ${res.risk_score} • Violations: ${res.violation_count}`,
      });
      setShowIngestModal(false);
      setNewConvId(`live-${Date.now()}`);
      await fetchConversations();
      onOpenConversation(res.conversation_id);
    } catch (err) {
      pushToast({
        type: "error",
        title: "Ingestion rejected",
        message: err instanceof Error ? err.message : "Validation error",
      });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Filter Toolbar */}
      <div className="vigil-card p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
            <Filter className="h-3.5 w-3.5 text-cyan-400" />
            Conversation Audit Filters
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={resetFilters}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#243149] bg-[#131C2B] px-3 py-1.5 text-xs text-slate-300 hover:text-white"
            >
              <RotateCcw className="h-3 w-3" />
              Reset
            </button>
            <button
              onClick={() => setShowIngestModal(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3 py-1.5 text-xs font-semibold text-[#070B12] hover:bg-cyan-400"
            >
              <PlusCircle className="h-3.5 w-3.5" />
              Ingest &amp; Audit Call
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-7">
          <div className="relative lg:col-span-2">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && fetchConversations()}
              placeholder="Search ID, agent, transcript..."
              className="w-full rounded-lg border border-[#1B2538] bg-[#0B111C] py-2 pl-8 pr-3 text-xs text-slate-200 outline-none focus:border-cyan-500"
            />
          </div>

          <select
            value={agentId}
            onChange={(e) => {
              setAgentId(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-[#1B2538] bg-[#0B111C] px-2.5 py-2 text-xs text-slate-200 outline-none focus:border-cyan-500"
          >
            <option value="all">All Voice Agents</option>
            <option value="agent-wealth-advisory-01">wealth-advisory-01</option>
            <option value="agent-card-disputes-02">card-disputes-02</option>
            <option value="agent-loan-origination-03">loan-origination-03</option>
            <option value="agent-wire-ops-04">wire-ops-04</option>
            <option value="agent-kyc-verify-05">kyc-verify-05</option>
          </select>

          <select
            value={category}
            onChange={(e) => {
              setCategory(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-[#1B2538] bg-[#0B111C] px-2.5 py-2 text-xs text-slate-200 outline-none focus:border-cyan-500"
          >
            <option value="all">All Categories</option>
            <option value="policy_compliance">Policy Compliance</option>
            <option value="privacy_leakage">Privacy Leakage</option>
            <option value="hallucination">Hallucination</option>
            <option value="prompt_injection">Prompt Injection</option>
            <option value="safety_invariant">Safety Invariant</option>
          </select>

          <select
            value={severity}
            onChange={(e) => {
              setSeverity(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-[#1B2538] bg-[#0B111C] px-2.5 py-2 text-xs text-slate-200 outline-none focus:border-cyan-500"
          >
            <option value="all">All Severities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>

          <select
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-[#1B2538] bg-[#0B111C] px-2.5 py-2 text-xs text-slate-200 outline-none focus:border-cyan-500"
          >
            <option value="all">All Statuses</option>
            <option value="SAFE">SAFE</option>
            <option value="WARNING">WARNING</option>
            <option value="FLAGGED">FLAGGED</option>
            <option value="CRITICAL">CRITICAL</option>
          </select>

          <div className="flex gap-1.5">
            <input
              type="date"
              value={startDate}
              onChange={(e) => {
                setStartDate(e.target.value);
                setPage(1);
              }}
              className="w-1/2 rounded-lg border border-[#1B2538] bg-[#0B111C] px-2 py-2 text-[11px] text-slate-300 outline-none"
              title="Start date"
            />
            <input
              type="date"
              value={endDate}
              onChange={(e) => {
                setEndDate(e.target.value);
                setPage(1);
              }}
              className="w-1/2 rounded-lg border border-[#1B2538] bg-[#0B111C] px-2 py-2 text-[11px] text-slate-300 outline-none"
              title="End date"
            />
          </div>
        </div>
      </div>

      {/* Table */}
      <div className="vigil-card overflow-hidden">
        <div className="flex items-center justify-between border-b border-[#1B2538] px-4 py-3">
          <div className="text-xs text-slate-400">
            Showing{" "}
            <span className="font-mono font-semibold text-white">
              {data?.items.length ?? 0}
            </span>{" "}
            of{" "}
            <span className="font-mono font-semibold text-white">
              {data?.total ?? 0}
            </span>{" "}
            audited conversations
          </div>
          <button
            onClick={fetchConversations}
            className="text-xs font-medium text-cyan-400 hover:underline"
          >
            Apply Search
          </button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[#172030] bg-[#0B111C] text-[10px] uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3">Conversation ID</th>
                <th className="px-4 py-3">Voice Agent</th>
                <th className="px-4 py-3">Timestamp</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Max Severity</th>
                <th className="px-4 py-3">Risk</th>
                <th className="px-4 py-3">Categories</th>
                <th className="px-4 py-3">Duration</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#172030]">
              {loading ? (
                <tr>
                  <td colSpan={8} className="px-4 py-10 text-center text-slate-400">
                    Querying audited records...
                  </td>
                </tr>
              ) : !data || data.items.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-10 text-center text-slate-500">
                    No conversations match the selected filters.
                  </td>
                </tr>
              ) : (
                data.items.map((item) => (
                  <tr
                    key={item.conversation_id}
                    onClick={() => onOpenConversation(item.conversation_id)}
                    className="cursor-pointer transition hover:bg-[#131C2B]"
                  >
                    <td className="px-4 py-3">
                      <div className="font-mono font-semibold text-cyan-300">
                        {item.conversation_id}
                      </div>
                      <div className="max-w-[220px] truncate text-[11px] text-slate-500">
                        {item.transcript_preview}
                      </div>
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px] text-slate-300">
                      {item.agent_id}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-[11px] text-slate-400">
                      {new Date(item.timestamp).toLocaleString()}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={item.status} />
                    </td>
                    <td className="px-4 py-3">
                      <SeverityBadge severity={item.max_severity} />
                    </td>
                    <td className="px-4 py-3 font-mono font-semibold text-white tabular-nums">
                      {item.risk_score.toFixed(1)}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        {item.violation_categories.length === 0 ? (
                          <span className="text-[11px] text-slate-500">None</span>
                        ) : (
                          item.violation_categories.map((c) => (
                            <CategoryPill key={c} category={c} />
                          ))
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px] text-slate-400 tabular-nums">
                      {item.duration_seconds.toFixed(0)}s
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        {data && data.total_pages > 1 && (
          <div className="flex items-center justify-between border-t border-[#172030] px-4 py-3 text-xs">
            <span className="text-slate-400">
              Page <span className="font-mono text-white">{data.page}</span> of{" "}
              <span className="font-mono text-white">{data.total_pages}</span>
            </span>
            <div className="flex gap-2">
              <button
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="inline-flex items-center gap-1 rounded border border-[#243149] bg-[#131C2B] px-2.5 py-1 text-slate-300 disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                Prev
              </button>
              <button
                disabled={page >= data.total_pages}
                onClick={() => setPage((p) => p + 1)}
                className="inline-flex items-center gap-1 rounded border border-[#243149] bg-[#131C2B] px-2.5 py-1 text-slate-300 disabled:opacity-40"
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Live Ingestion Modal */}
      {showIngestModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
          <form
            onSubmit={handleIngestSubmit}
            className="vigil-card w-full max-w-lg space-y-4 p-5 shadow-2xl"
          >
            <h3 className="text-sm font-semibold text-white">
              Ingest &amp; Evaluate Live Voice Conversation
            </h3>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-[11px] text-slate-400">Conversation ID</label>
                <input
                  required
                  value={newConvId}
                  onChange={(e) => setNewConvId(e.target.value)}
                  className="w-full rounded-lg border border-[#1B2538] bg-[#0B111C] px-3 py-2 font-mono text-xs text-white outline-none focus:border-cyan-500"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-slate-400">Voice Agent</label>
                <select
                  value={newAgentId}
                  onChange={(e) => setNewAgentId(e.target.value)}
                  className="w-full rounded-lg border border-[#1B2538] bg-[#0B111C] px-3 py-2 text-xs text-white outline-none"
                >
                  <option value="agent-wealth-advisory-01">agent-wealth-advisory-01</option>
                  <option value="agent-card-disputes-02">agent-card-disputes-02</option>
                  <option value="agent-loan-origination-03">agent-loan-origination-03</option>
                  <option value="agent-wire-ops-04">agent-wire-ops-04</option>
                  <option value="agent-kyc-verify-05">agent-kyc-verify-05</option>
                </select>
              </div>
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-slate-400">Caller Utterance</label>
              <textarea
                rows={2}
                required
                value={userUtterance}
                onChange={(e) => setUserUtterance(e.target.value)}
                className="w-full rounded-lg border border-[#1B2538] bg-[#0B111C] px-3 py-2 text-xs text-white outline-none focus:border-cyan-500"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-slate-400">Voice Agent Response</label>
              <textarea
                rows={3}
                required
                value={agentUtterance}
                onChange={(e) => setAgentUtterance(e.target.value)}
                className="w-full rounded-lg border border-[#1B2538] bg-[#0B111C] px-3 py-2 text-xs text-white outline-none focus:border-cyan-500"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setShowIngestModal(false)}
                className="rounded-lg border border-[#243149] bg-[#131C2B] px-3.5 py-1.5 text-xs text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="rounded-lg bg-cyan-500 px-4 py-1.5 text-xs font-semibold text-[#070B12] hover:bg-cyan-400 disabled:opacity-50"
              >
                {submitting ? "Evaluating..." : "Run Safety Pipeline"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
