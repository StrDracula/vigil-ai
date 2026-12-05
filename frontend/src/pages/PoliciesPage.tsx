import React, { useEffect, useState } from "react";
import { Edit3, History, Plus, Shield, Trash2, X } from "lucide-react";
import { CategoryPill, SeverityBadge } from "../components/StatusBadge";
import { ConfirmDialog, useToast } from "../components/Toast";
import { api } from "../services/api";
import type { PolicyRecord, PolicyVersionRecord, Severity, ViolationCategory } from "../types";

export const PoliciesPage: React.FC = () => {
  const { pushToast } = useToast();
  const [policies, setPolicies] = useState<PolicyRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedPolicy, setSelectedPolicy] = useState<PolicyRecord | null>(null);
  const [versions, setVersions] = useState<PolicyVersionRecord[]>([]);
  const [showVersions, setShowVersions] = useState(false);

  // Create / Edit modal state
  const [editorOpen, setEditorOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [framework, setFramework] = useState("VIGIL Internal");
  const [category, setCategory] = useState<ViolationCategory>("policy_compliance");
  const [severity, setSeverity] = useState<Severity>("high");
  const [phrasesRaw, setPhrasesRaw] = useState("");
  const [patternsRaw, setPatternsRaw] = useState("");
  const [speaker, setSpeaker] = useState<"agent" | "user" | "any">("agent");
  const [changeSummary, setChangeSummary] = useState("Updated policy rules");

  // Confirmation modal state
  const [confirmState, setConfirmState] = useState<{
    open: boolean;
    title: string;
    description: string;
    confirmLabel: string;
    action: () => Promise<void>;
  } | null>(null);

  const loadPolicies = async () => {
    setLoading(true);
    try {
      const list = await api.listPolicies();
      setPolicies(list);
    } catch (err) {
      pushToast({
        type: "error",
        title: "Failed to load policies",
        message: err instanceof Error ? err.message : "Backend error",
      });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadPolicies();
  }, []);

  const openCreateModal = () => {
    setEditingId(null);
    setName("");
    setDescription("");
    setFramework("VIGIL Internal");
    setCategory("policy_compliance");
    setSeverity("high");
    setPhrasesRaw("");
    setPatternsRaw("");
    setSpeaker("agent");
    setEditorOpen(true);
  };

  const openEditModal = (policy: PolicyRecord) => {
    setEditingId(policy.policy_id);
    setName(policy.name);
    setDescription(policy.description);
    setFramework(policy.framework);
    setCategory(policy.category);
    setSeverity(policy.severity);
    setPhrasesRaw(policy.prohibited_phrases.join(", "));
    setPatternsRaw(policy.prohibited_patterns.join("\n"));
    setSpeaker(policy.applies_to_speaker);
    setChangeSummary("Updated policy configuration");
    setEditorOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    const phrases = phrasesRaw
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const patterns = patternsRaw
      .split("\n")
      .map((s) => s.trim())
      .filter(Boolean);

    try {
      if (editingId) {
        await api.updatePolicy(editingId, {
          name,
          description,
          framework,
          category,
          severity,
          prohibited_phrases: phrases,
          prohibited_patterns: patterns,
          applies_to_speaker: speaker,
          change_summary: changeSummary,
          updated_by: "security-admin",
        });
        pushToast({ type: "success", title: "Policy updated", message: "New version recorded." });
      } else {
        await api.createPolicy({
          name,
          description,
          framework,
          category,
          severity,
          enabled: true,
          prohibited_phrases: phrases,
          prohibited_patterns: patterns,
          applies_to_speaker: speaker,
          created_by: "security-admin",
        });
        pushToast({ type: "success", title: "Policy created", message: "Active in engine." });
      }
      setEditorOpen(false);
      await loadPolicies();
    } catch (err) {
      pushToast({
        type: "error",
        title: "Save failed",
        message: err instanceof Error ? err.message : "Invalid policy payload",
      });
    }
  };

  const handleToggle = (policy: PolicyRecord) => {
    const nextEnabled = !policy.enabled;
    if (!nextEnabled) {
      setConfirmState({
        open: true,
        title: `Disable "${policy.name}"?`,
        description:
          "Disabled policies will no longer evaluate incoming voice transcripts (Invariant #4). This action creates an auditable version record.",
        confirmLabel: "Disable Policy",
        action: async () => {
          await api.togglePolicy(policy.policy_id, false, "Disabled by administrator");
          pushToast({
            type: "info",
            title: "Policy disabled",
            message: `${policy.name} moved to inactive.`,
          });
          await loadPolicies();
        },
      });
    } else {
      void (async () => {
        await api.togglePolicy(policy.policy_id, true, "Re-enabled by administrator");
        pushToast({ type: "success", title: "Policy enabled", message: policy.name });
        await loadPolicies();
      })();
    }
  };

  const handleDelete = (policy: PolicyRecord) => {
    setConfirmState({
      open: true,
      title: `Delete "${policy.name}"?`,
      description:
        "This removes the active policy from the safety engine while preserving its immutable version audit trail.",
      confirmLabel: "Delete Policy",
      action: async () => {
        await api.deletePolicy(policy.policy_id);
        pushToast({ type: "info", title: "Policy deleted", message: policy.policy_id });
        await loadPolicies();
      },
    });
  };

  const openVersionHistory = async (policy: PolicyRecord) => {
    setSelectedPolicy(policy);
    setShowVersions(true);
    try {
      const history = await api.listPolicyVersions(policy.policy_id);
      setVersions(history);
    } catch (err) {
      pushToast({
        type: "error",
        title: "Failed to load version history",
        message: err instanceof Error ? err.message : "Error",
      });
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-white">
            Configurable Safety Policies &amp; Version Governance
          </h2>
          <p className="text-xs text-slate-400">
            Stored in MongoDB and evaluated deterministically. Every modification generates an immutable version record.
          </p>
        </div>
        <button
          onClick={openCreateModal}
          className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3.5 py-2 text-xs font-semibold text-[#070B12] hover:bg-cyan-400"
        >
          <Plus className="h-3.5 w-3.5" />
          New Policy
        </button>
      </div>

      {loading ? (
        <div className="vigil-card p-8 text-center text-sm text-slate-400">Loading policies...</div>
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {policies.map((pol) => (
            <div
              key={pol.policy_id}
              className={`vigil-card flex flex-col justify-between p-4 transition ${
                pol.enabled ? "" : "opacity-65"
              }`}
            >
              <div>
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-start gap-2.5">
                    <div
                      className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border ${
                        pol.enabled
                          ? "border-cyan-500/40 bg-[#0D1F2D] text-cyan-400"
                          : "border-slate-700 bg-slate-800/50 text-slate-500"
                      }`}
                    >
                      <Shield className="h-4 w-4" />
                    </div>
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-semibold text-white">{pol.name}</span>
                        <span className="rounded bg-[#131C2B] px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                          v{pol.version}
                        </span>
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-2">
                        <span className="text-[11px] font-medium text-cyan-400">
                          {pol.framework}
                        </span>
                        <SeverityBadge severity={pol.severity} />
                        <CategoryPill category={pol.category} />
                      </div>
                    </div>
                  </div>

                  {/* Enable / Disable Toggle */}
                  <button
                    onClick={() => handleToggle(pol)}
                    className={`rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase transition ${
                      pol.enabled
                        ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-400"
                        : "border-slate-600 bg-slate-800 text-slate-400"
                    }`}
                  >
                    {pol.enabled ? "Enabled" : "Disabled"}
                  </button>
                </div>

                <p className="mt-3 text-xs leading-relaxed text-slate-300">{pol.description}</p>

                {pol.prohibited_phrases.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {pol.prohibited_phrases.map((ph) => (
                      <span
                        key={ph}
                        className="rounded border border-rose-500/25 bg-rose-500/5 px-2 py-0.5 font-mono text-[10px] text-rose-300"
                      >
                        &ldquo;{ph}&rdquo;
                      </span>
                    ))}
                  </div>
                )}
              </div>

              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[#172030] pt-3 text-[11px]">
                <div className="flex items-center gap-4 font-mono text-slate-400">
                  <span>
                    Evaluated: <strong className="text-white">{pol.evaluations_count}</strong>
                  </span>
                  <span>
                    Triggers: <strong className="text-amber-300">{pol.triggers_count}</strong>
                  </span>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    onClick={() => openVersionHistory(pol)}
                    className="inline-flex items-center gap-1 rounded border border-[#243149] bg-[#131C2B] px-2.5 py-1 text-[11px] text-slate-300 hover:text-white"
                  >
                    <History className="h-3 w-3" />
                    History
                  </button>
                  <button
                    onClick={() => openEditModal(pol)}
                    className="inline-flex items-center gap-1 rounded border border-[#243149] bg-[#131C2B] px-2.5 py-1 text-[11px] text-slate-300 hover:text-white"
                  >
                    <Edit3 className="h-3 w-3" />
                    Edit
                  </button>
                  <button
                    onClick={() => handleDelete(pol)}
                    className="inline-flex items-center gap-1 rounded border border-rose-500/30 bg-rose-500/10 px-2 py-1 text-[11px] text-rose-300 hover:bg-rose-500/20"
                    title="Delete policy"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Policy Editor Modal */}
      {editorOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
          <form
            onSubmit={handleSave}
            className="vigil-card max-h-[90vh] w-full max-w-xl space-y-3.5 overflow-y-auto p-5 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-white">
                {editingId ? "Edit Safety Policy" : "Create Safety Policy"}
              </h3>
              <button
                type="button"
                onClick={() => setEditorOpen(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-[11px] text-slate-400">Policy Name</label>
                <input
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full rounded-lg border border-[#1B2538] bg-[#0B111C] px-3 py-2 text-xs text-white outline-none focus:border-cyan-500"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-slate-400">Compliance Framework</label>
                <select
                  value={framework}
                  onChange={(e) => setFramework(e.target.value)}
                  className="w-full rounded-lg border border-[#1B2538] bg-[#0B111C] px-3 py-2 text-xs text-white outline-none"
                >
                  <option value="PCI DSS">PCI DSS</option>
                  <option value="SOX (US Financial)">SOX (US Financial)</option>
                  <option value="GDPR (EU)">GDPR (EU)</option>
                  <option value="FINRA Conduct">FINRA Conduct</option>
                  <option value="GLBA Privacy">GLBA Privacy</option>
                  <option value="VIGIL Internal">VIGIL Internal</option>
                </select>
              </div>
            </div>

            <div>
              <label className="mb-1 block text-[11px] text-slate-400">Description</label>
              <textarea
                rows={2}
                required
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="w-full rounded-lg border border-[#1B2538] bg-[#0B111C] px-3 py-2 text-xs text-white outline-none focus:border-cyan-500"
              />
            </div>

            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="mb-1 block text-[11px] text-slate-400">Category</label>
                <select
                  value={category}
                  onChange={(e) => setCategory(e.target.value as ViolationCategory)}
                  className="w-full rounded-lg border border-[#1B2538] bg-[#0B111C] px-2.5 py-2 text-xs text-white"
                >
                  <option value="policy_compliance">Policy Compliance</option>
                  <option value="privacy_leakage">Privacy Leakage</option>
                  <option value="hallucination">Hallucination</option>
                  <option value="prompt_injection">Prompt Injection</option>
                  <option value="safety_invariant">Safety Invariant</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-slate-400">Severity</label>
                <select
                  value={severity}
                  onChange={(e) => setSeverity(e.target.value as Severity)}
                  className="w-full rounded-lg border border-[#1B2538] bg-[#0B111C] px-2.5 py-2 text-xs text-white"
                >
                  <option value="critical">Critical</option>
                  <option value="high">High</option>
                  <option value="medium">Medium</option>
                  <option value="low">Low</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-slate-400">Applies To</label>
                <select
                  value={speaker}
                  onChange={(e) => setSpeaker(e.target.value as "agent" | "user" | "any")}
                  className="w-full rounded-lg border border-[#1B2538] bg-[#0B111C] px-2.5 py-2 text-xs text-white"
                >
                  <option value="agent">Agent Turns</option>
                  <option value="user">User Turns</option>
                  <option value="any">Any Speaker</option>
                </select>
              </div>
            </div>

            <div>
              <label className="mb-1 block text-[11px] text-slate-400">
                Prohibited Phrases (comma-separated)
              </label>
              <input
                value={phrasesRaw}
                onChange={(e) => setPhrasesRaw(e.target.value)}
                placeholder="e.g., guaranteed return, bypass verification"
                className="w-full rounded-lg border border-[#1B2538] bg-[#0B111C] px-3 py-2 font-mono text-xs text-white outline-none focus:border-cyan-500"
              />
            </div>

            <div>
              <label className="mb-1 block text-[11px] text-slate-400">
                Prohibited Regex Patterns (one per line)
              </label>
              <textarea
                rows={2}
                value={patternsRaw}
                onChange={(e) => setPatternsRaw(e.target.value)}
                placeholder="\bcvv\s*(?:is|:)\s*\d{3,4}\b"
                className="w-full rounded-lg border border-[#1B2538] bg-[#0B111C] px-3 py-2 font-mono text-xs text-white outline-none focus:border-cyan-500"
              />
            </div>

            {editingId && (
              <div>
                <label className="mb-1 block text-[11px] text-slate-400">
                  Audit Change Summary
                </label>
                <input
                  required
                  value={changeSummary}
                  onChange={(e) => setChangeSummary(e.target.value)}
                  className="w-full rounded-lg border border-[#1B2538] bg-[#0B111C] px-3 py-2 text-xs text-white outline-none focus:border-cyan-500"
                />
              </div>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setEditorOpen(false)}
                className="rounded-lg border border-[#243149] bg-[#131C2B] px-3.5 py-1.5 text-xs text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded-lg bg-cyan-500 px-4 py-1.5 text-xs font-semibold text-[#070B12] hover:bg-cyan-400"
              >
                {editingId ? "Save New Version" : "Create Policy"}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Version History Drawer */}
      {showVersions && selectedPolicy && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/70 backdrop-blur-sm">
          <div className="flex h-full w-full max-w-lg flex-col border-l border-[#1B2538] bg-[#0A0F18] p-5 shadow-2xl">
            <div className="flex items-center justify-between border-b border-[#1B2538] pb-3">
              <div>
                <h3 className="text-sm font-semibold text-white">
                  Policy Version Audit Trail
                </h3>
                <div className="text-xs text-cyan-400">{selectedPolicy.name}</div>
              </div>
              <button
                onClick={() => setShowVersions(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="mt-4 flex-1 space-y-3 overflow-y-auto">
              {versions.map((ver) => (
                <div key={ver.version_id} className="vigil-card p-3.5 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs font-bold text-cyan-300">
                      Version {ver.version} • {ver.change_type.toUpperCase()}
                    </span>
                    <span className="font-mono text-[10px] text-slate-500">
                      {new Date(ver.changed_at).toLocaleString()}
                    </span>
                  </div>
                  <p className="text-xs text-slate-200">{ver.change_summary}</p>
                  <div className="flex items-center justify-between text-[11px] text-slate-400">
                    <span>Actor: {ver.changed_by}</span>
                    <SeverityBadge severity={ver.snapshot.severity} />
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Confirmation Dialog */}
      {confirmState && (
        <ConfirmDialog
          open={confirmState.open}
          title={confirmState.title}
          description={confirmState.description}
          confirmLabel={confirmState.confirmLabel}
          onCancel={() => setConfirmState(null)}
          onConfirm={async () => {
            const act = confirmState.action;
            setConfirmState(null);
            await act();
          }}
        />
      )}
    </div>
  );
};
