import React, { useEffect, useState } from "react";
import { AlertOctagon, Cpu, Gauge, Play, ShieldCheck } from "lucide-react";
import { useToast } from "../components/Toast";
import { api } from "../services/api";
import type { EvaluationFailureRecord, SimulationJobRecord } from "../types";

const INVARIANTS = [
  "1. Conversation is never marked SAFE when a critical violation is detected.",
  "2. Every detected violation includes non-empty traceable evidence & explanation.",
  "3. Duplicate conversation_id ingestion is idempotent with zero duplicate records.",
  "4. Disabled policies are strictly excluded and never trigger violations.",
  "5. Pipeline/validation failures are tracked separately and never marked SAFE.",
  "6. Every completed evaluation records UTC evaluated_at and evaluation_version.",
  "7. Risk aggregation is deterministic for identical inputs and policy versions.",
  "8. Every policy creation, update, or toggle creates an immutable version record.",
];

export const SimulatorPage: React.FC = () => {
  const { pushToast } = useToast();
  const [jobs, setJobs] = useState<SimulationJobRecord[]>([]);
  const [failures, setFailures] = useState<EvaluationFailureRecord[]>([]);
  const [totalCalls, setTotalCalls] = useState(1000);
  const [violationRate, setViolationRate] = useState(0.2);
  const [persistRecords, setPersistRecords] = useState(false);
  const [label, setLabel] = useState("100k Daily Workload Benchmark");
  const [launching, setLaunching] = useState(false);

  const loadData = async () => {
    try {
      const [jobList, failureList] = await Promise.all([
        api.listSimulationJobs(),
        api.listFailures(),
      ]);
      setJobs(jobList);
      setFailures(failureList);
    } catch {
      // ignore transient poll error
    }
  };

  useEffect(() => {
    void loadData();
    const timer = setInterval(() => {
      void loadData();
    }, 2500);
    return () => clearInterval(timer);
  }, []);

  const handleLaunch = async (presetCount?: number, presetPersist?: boolean, presetLabel?: string) => {
    setLaunching(true);
    try {
      const count = presetCount ?? totalCalls;
      const persist = presetPersist ?? persistRecords;
      const job = await api.startSimulation({
        total_conversations: count,
        violation_rate: violationRate,
        critical_ratio: 0.25,
        persist_records: persist,
        concurrency: 24,
        label: presetLabel ?? label,
      });
      setJobs((prev) => [job, ...prev]);
      pushToast({
        type: "info",
        title: "Workload simulation started",
        message: `${count.toLocaleString()} conversations queued (${persist ? "persisting" : "benchmark mode"}).`,
      });
    } catch (err) {
      pushToast({
        type: "error",
        title: "Failed to launch simulation",
        message: err instanceof Error ? err.message : "Error",
      });
    } finally {
      setLaunching(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Workload Simulator Card */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="vigil-card p-4 lg:col-span-5 space-y-4">
          <div className="flex items-center gap-2">
            <Cpu className="h-4 w-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-white">
              Synthetic Workload &amp; 100K/Day Simulator
            </h2>
          </div>
          <p className="text-xs leading-relaxed text-slate-400">
            Generate synthetic financial voice-agent conversations through the live Safety Evaluation Pipeline.{" "}
            <strong className="text-amber-300">Simulated metrics</strong> are tagged separately from live API telemetry.
          </p>

          <div className="space-y-3">
            <div>
              <label className="mb-1 block text-[11px] text-slate-400">Simulation Label</label>
              <input
                value={label}
                onChange={(e) => setLabel(e.target.value)}
                className="w-full rounded-lg border border-[#1B2538] bg-[#0B111C] px-3 py-2 text-xs text-white outline-none focus:border-cyan-500"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-[11px] text-slate-400">
                  Batch Size (1 – 100,000)
                </label>
                <input
                  type="number"
                  min={1}
                  max={100000}
                  value={totalCalls}
                  onChange={(e) => setTotalCalls(Number(e.target.value))}
                  className="w-full rounded-lg border border-[#1B2538] bg-[#0B111C] px-3 py-2 font-mono text-xs text-white outline-none focus:border-cyan-500"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-slate-400">
                  Target Violation Rate
                </label>
                <input
                  type="number"
                  step={0.05}
                  min={0}
                  max={1}
                  value={violationRate}
                  onChange={(e) => setViolationRate(Number(e.target.value))}
                  className="w-full rounded-lg border border-[#1B2538] bg-[#0B111C] px-3 py-2 font-mono text-xs text-white outline-none focus:border-cyan-500"
                />
              </div>
            </div>

            <label className="flex items-center gap-2 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={persistRecords}
                onChange={(e) => setPersistRecords(e.target.checked)}
                className="accent-cyan-400"
              />
              Persist generated audit records to MongoDB (disable for fast 100K throughput stress runs)
            </label>

            <div className="flex flex-wrap gap-2 pt-1">
              <button
                onClick={() => handleLaunch()}
                disabled={launching}
                className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3.5 py-2 text-xs font-semibold text-[#070B12] hover:bg-cyan-400 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                Run Custom Batch
              </button>
              <button
                onClick={() => handleLaunch(100000, false, "100K Daily Capacity Stress Run")}
                disabled={launching}
                className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3.5 py-2 text-xs font-semibold text-amber-300 hover:bg-amber-500/20"
              >
                <Gauge className="h-3.5 w-3.5" />
                Run 100K Benchmark
              </button>
            </div>
          </div>
        </div>

        {/* Simulation Jobs Table */}
        <div className="vigil-card overflow-hidden lg:col-span-7">
          <div className="border-b border-[#1B2538] px-4 py-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Simulation Job Telemetry (Measured Engine Throughput vs Projected Daily Capacity)
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[#172030] bg-[#0B111C] text-[10px] uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-4 py-2.5">Job</th>
                  <th className="px-4 py-2.5">Progress</th>
                  <th className="px-4 py-2.5">Measured Rate</th>
                  <th className="px-4 py-2.5">24h Capacity</th>
                  <th className="px-4 py-2.5">Flagged</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#172030]">
                {jobs.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="px-4 py-8 text-center text-slate-500">
                      No workload simulation jobs executed yet.
                    </td>
                  </tr>
                ) : (
                  jobs.map((job) => (
                    <tr key={job.job_id}>
                      <td className="px-4 py-2.5">
                        <div className="font-medium text-white">{job.label}</div>
                        <div className="font-mono text-[10px] text-cyan-400">
                          {job.job_id} • {job.status.toUpperCase()}
                        </div>
                      </td>
                      <td className="px-4 py-2.5 font-mono tabular-nums">
                        {job.processed_count.toLocaleString()} /{" "}
                        {job.total_requested.toLocaleString()}
                      </td>
                      <td className="px-4 py-2.5 font-mono text-emerald-400 tabular-nums">
                        {job.measured_throughput_cps} calls/s
                      </td>
                      <td className="px-4 py-2.5 font-mono text-white tabular-nums">
                        {job.projected_daily_capacity.toLocaleString()}/day
                      </td>
                      <td className="px-4 py-2.5 font-mono text-amber-300 tabular-nums">
                        {job.flagged_count.toLocaleString()} ({job.critical_count} crit)
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Bottom: Engineering Invariants & Failure Audit Log */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="vigil-card p-4">
          <div className="mb-3 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            <ShieldCheck className="h-4 w-4 text-emerald-400" />
            Non-Negotiable Engineering Invariants Enforced
          </div>
          <ul className="space-y-2 text-xs text-slate-300">
            {INVARIANTS.map((inv) => (
              <li
                key={inv}
                className="flex items-start gap-2 rounded-lg border border-[#172030] bg-[#0B111C] px-3 py-2"
              >
                <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400" />
                <span>{inv}</span>
              </li>
            ))}
          </ul>
        </div>

        <div className="vigil-card overflow-hidden">
          <div className="flex items-center justify-between border-b border-[#1B2538] px-4 py-3">
            <span className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              <AlertOctagon className="h-4 w-4 text-rose-400" />
              Tracked Pipeline &amp; Validation Failures ({failures.length})
            </span>
          </div>
          <div className="max-h-80 overflow-y-auto">
            {failures.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-500">
                Zero pipeline failures recorded. Rejected payloads and evaluator errors appear here.
              </div>
            ) : (
              <div className="divide-y divide-[#172030]">
                {failures.map((f) => (
                  <div key={f.failure_id} className="p-3.5 text-xs">
                    <div className="flex items-center justify-between font-mono">
                      <span className="text-rose-400">{f.stage} • {f.error_type}</span>
                      <span className="text-[10px] text-slate-500">
                        {new Date(f.failed_at).toLocaleString()}
                      </span>
                    </div>
                    <p className="mt-1 text-slate-300">{f.error_message}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
