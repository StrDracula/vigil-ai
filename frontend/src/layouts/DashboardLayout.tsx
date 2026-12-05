import React, { useState } from "react";
import {
  Activity,
  Bell,
  Cpu,
  FileSpreadsheet,
  FlaskConical,
  LayoutDashboard,
  Menu,
  Search,
  Shield,
  ShieldCheck,
  Terminal,
  Zap,
} from "lucide-react";
import type { HealthResponse } from "../types";

export type NavPageId =
  | "overview"
  | "explorer"
  | "policies"
  | "lab"
  | "agents"
  | "reports"
  | "simulator";

interface DashboardLayoutProps {
  activePage: NavPageId;
  onNavigate: (page: NavPageId) => void;
  globalSearch: string;
  onGlobalSearchChange: (val: string) => void;
  onGlobalSearchSubmit: () => void;
  health: HealthResponse | null;
  agentCount: number;
  compliancePct: number;
  failureCount: number;
  children: React.ReactNode;
}

const NAV_SECTIONS: Array<{
  title: string;
  items: Array<{ id: NavPageId; label: string; icon: React.ComponentType<{ className?: string }>; badge?: string }>;
}> = [
  {
    title: "CORE",
    items: [
      { id: "overview", label: "Executive Overview", icon: LayoutDashboard },
      { id: "explorer", label: "Audit Explorer", icon: Terminal },
      { id: "lab", label: "Adversarial Lab", icon: FlaskConical, badge: "LAB" },
    ],
  },
  {
    title: "SAFETY & POLICY",
    items: [
      { id: "policies", label: "Policy Management", icon: Shield },
      { id: "agents", label: "Agent Performance", icon: Activity },
      { id: "reports", label: "Audit Reports", icon: FileSpreadsheet },
    ],
  },
  {
    title: "TELEMETRY & SCALE",
    items: [{ id: "simulator", label: "Workload Simulator", icon: Cpu, badge: "100K" }],
  },
];

const PAGE_TITLES: Record<NavPageId, string> = {
  overview: "Executive Overview",
  explorer: "Conversation Audit Explorer",
  policies: "Policy Management",
  lab: "Adversarial Testing Lab",
  agents: "Agent Performance Monitoring",
  reports: "Compliance Audit Reports",
  simulator: "Workload Simulator & System Health",
};

export const DashboardLayout: React.FC<DashboardLayoutProps> = ({
  activePage,
  onNavigate,
  globalSearch,
  onGlobalSearchChange,
  onGlobalSearchSubmit,
  health,
  agentCount,
  compliancePct,
  failureCount,
  children,
}) => {
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const isHealthy = health?.status === "healthy";
  const healthLabel = !health ? "Checking backend…" : isHealthy ? "System Online" : "Backend Offline";

  return (
    <div className="flex h-screen w-full overflow-hidden bg-[#070B12] text-slate-100">
      {/* Left Navigation Sidebar matching reference */}
      <aside
        className={`${
          sidebarOpen ? "w-60" : "w-0 overflow-hidden"
        } flex shrink-0 flex-col border-r border-[#172030] bg-[#0A0F18] transition-all duration-200`}
      >
        {/* Brand Header */}
        <div className="flex h-14 items-center gap-2.5 border-b border-[#172030] px-4">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-cyan-400 to-blue-600 shadow-[0_0_15px_rgba(34,211,238,0.3)]">
            <ShieldCheck className="h-4.5 w-4.5 text-[#070B12]" />
          </div>
          <div className="flex items-center gap-2">
            <span className="text-sm font-bold tracking-tight text-white">VIGIL AI</span>
            <span className="rounded bg-cyan-500/15 px-1.5 py-0.5 font-mono text-[9px] font-bold uppercase tracking-wider text-cyan-300 border border-cyan-500/30">
              V1
            </span>
          </div>
        </div>

        {/* Navigation Links */}
        <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-4">
          {NAV_SECTIONS.map((section) => (
            <div key={section.title}>
              <div className="mb-2 px-2.5 text-[10px] font-semibold uppercase tracking-widest text-slate-500">
                {section.title}
              </div>
              <div className="space-y-1">
                {section.items.map((item) => {
                  const Icon = item.icon;
                  const active = activePage === item.id;
                  return (
                    <button
                      key={item.id}
                      onClick={() => onNavigate(item.id)}
                      className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-[13px] font-medium transition ${
                        active
                          ? "bg-[#0D1F2D] text-cyan-300 border border-[#1CA3B8]/60 shadow-[inset_3px_0_0_#22D3EE]"
                          : "text-slate-400 border border-transparent hover:bg-[#111827] hover:text-slate-200"
                      }`}
                    >
                      <span className="flex items-center gap-2.5 truncate">
                        <Icon
                          className={`h-4 w-4 shrink-0 ${
                            active ? "text-cyan-400" : "text-slate-500"
                          }`}
                        />
                        <span className="truncate">{item.label}</span>
                      </span>
                      {item.badge && (
                        <span
                          className={`rounded px-1.5 py-0.5 font-mono text-[9px] font-bold ${
                            item.badge === "100K"
                              ? "bg-amber-500/20 text-amber-300"
                              : "bg-indigo-500/20 text-indigo-300"
                          }`}
                        >
                          {item.badge}
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        {/* Bottom System Online Status Widget matching reference */}
        <div className="border-t border-[#172030] p-3">
          <div className="rounded-lg border border-[#1B2538] bg-[#0D131F] p-3">
            <div className="flex items-center gap-2 text-xs font-medium text-slate-200">
              <span
                className={`h-2 w-2 rounded-full ${
                  isHealthy ? "bg-emerald-400 shadow-[0_0_8px_#10B981]" : "bg-amber-400"
                }`}
              />
              {healthLabel}
            </div>
            <div className="mt-2.5 grid grid-cols-2 gap-2 border-t border-[#172030] pt-2.5">
              <div>
                <div className="text-[10px] text-slate-500">Agents</div>
                <div className="font-mono text-xs font-semibold text-slate-200 tabular-nums">
                  {agentCount}/{Math.max(agentCount, 5)}
                </div>
              </div>
              <div>
                <div className="text-[10px] text-slate-500">Compliance</div>
                <div className="font-mono text-xs font-semibold text-emerald-400 tabular-nums">
                  {compliancePct.toFixed(1)}%
                </div>
              </div>
            </div>
          </div>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* Top Bar matching reference */}
        <header className="flex h-14 shrink-0 items-center justify-between gap-4 border-b border-[#172030] bg-[#0A0F18] px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setSidebarOpen((v) => !v)}
              className="rounded-md p-1.5 text-slate-400 hover:bg-[#131C2B] hover:text-white"
              aria-label="Toggle sidebar"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="flex items-center gap-2 text-xs">
              <span className="text-slate-500">VIGIL AI</span>
              <span className="text-slate-600">/</span>
              <span className="font-semibold text-slate-100">{PAGE_TITLES[activePage]}</span>
              <span className="hidden rounded bg-indigo-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-indigo-300 border border-indigo-500/30 sm:inline-block">
                LOCAL
              </span>
            </div>
          </div>

          {/* Search Bar */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              onGlobalSearchSubmit();
            }}
            className="hidden max-w-md flex-1 md:block"
          >
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
              <input
                type="text"
                value={globalSearch}
                onChange={(e) => onGlobalSearchChange(e.target.value)}
                placeholder="Search conversation ID, agent, or transcript..."
                className="w-full rounded-lg border border-[#1B2538] bg-[#0F1623] py-1.5 pl-9 pr-3 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-cyan-500/70"
              />
            </div>
          </form>

          {/* Right Status Badges */}
          <div className="flex items-center gap-2.5">
            <div
              className={`hidden items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium sm:inline-flex ${
                isHealthy
                  ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-400"
                  : "border-amber-500/35 bg-amber-500/10 text-amber-400"
              }`}
            >
              <Zap className="h-3 w-3" />
              {!health ? "Checking backend readiness" : isHealthy ? "All Systems Operational" : "Backend or database unavailable"}
            </div>

            <button
              onClick={() => onNavigate("simulator")}
              title="View evaluation pipeline failures & system health"
              className="relative rounded-lg border border-[#1B2538] bg-[#0F1623] p-1.5 text-slate-400 hover:text-white"
            >
              <Bell className="h-4 w-4" />
              {failureCount > 0 && (
                <span className="absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-rose-500 px-1 font-mono text-[9px] font-bold text-white">
                  {failureCount}
                </span>
              )}
            </button>

            <div className="flex h-7 w-7 items-center justify-center rounded-full border border-cyan-500/40 bg-[#0D1F2D] font-mono text-[11px] font-semibold text-cyan-300">
              SA
            </div>
          </div>
        </header>

        {/* Scrollable Content */}
        <main className="flex-1 overflow-y-auto p-4 sm:p-6">{children}</main>
      </div>
    </div>
  );
};
