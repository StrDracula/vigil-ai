import React, { lazy, Suspense, useEffect, useState } from "react";
import { ConversationDrawer } from "./components/ConversationDrawer";
import { ToastProvider, useToast } from "./components/Toast";
import { DashboardLayout, type NavPageId } from "./layouts/DashboardLayout";
import { api } from "./services/api";
import { clearAccessToken, getAccessToken } from "./services/auth";
import { LoginPage } from "./pages/LoginPage";
import type { ConversationAuditRecord, HealthResponse } from "./types";

const AdversarialLabPage = lazy(() => import("./pages/AdversarialLabPage").then((module) => ({ default: module.AdversarialLabPage })));
const AgentsPage = lazy(() => import("./pages/AgentsPage").then((module) => ({ default: module.AgentsPage })));
const ExplorerPage = lazy(() => import("./pages/ExplorerPage").then((module) => ({ default: module.ExplorerPage })));
const OverviewPage = lazy(() => import("./pages/OverviewPage").then((module) => ({ default: module.OverviewPage })));
const PoliciesPage = lazy(() => import("./pages/PoliciesPage").then((module) => ({ default: module.PoliciesPage })));
const ReportsPage = lazy(() => import("./pages/ReportsPage").then((module) => ({ default: module.ReportsPage })));
const SimulatorPage = lazy(() => import("./pages/SimulatorPage").then((module) => ({ default: module.SimulatorPage })));

const AppShell: React.FC = () => {
  const { pushToast } = useToast();
  const [activePage, setActivePage] = useState<NavPageId>("overview");
  const [globalSearch, setGlobalSearch] = useState("");
  const [explorerFilters, setExplorerFilters] = useState<{
    search?: string;
    agent_id?: string;
    category?: string;
  }>({});

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [agentCount, setAgentCount] = useState(5);
  const [compliancePct, setCompliancePct] = useState(100);
  const [failureCount, setFailureCount] = useState(0);

  const [drawerRecord, setDrawerRecord] = useState<ConversationAuditRecord | null>(null);
  const [drawerLoading, setDrawerLoading] = useState(false);

  const refreshSystemChrome = async () => {
    try {
      setHealth(await api.getHealth());
    } catch {
      setHealth({
        status: "degraded", service: "VIGIL AI", version: "",
        evaluation_engine_version: "", database: "unavailable",
        initialized: false, timestamp: new Date().toISOString(),
      });
    }
    try {
      const overview = await api.getDashboardOverview();
      setAgentCount(overview.agent_performance.length || 5);
      setCompliancePct(overview.policy_compliance_pct);
      setFailureCount(overview.failure_count);
    } catch {
      // Health is updated separately so an overview failure cannot mask outages.
    }
  };

  useEffect(() => {
    void refreshSystemChrome();
    const interval = setInterval(() => {
      void refreshSystemChrome();
    }, 15000);
    return () => clearInterval(interval);
  }, []);

  const openConversation = async (conversationId: string) => {
    setDrawerLoading(true);
    setDrawerRecord(null);
    try {
      const rec = await api.getConversation(conversationId);
      setDrawerRecord(rec);
    } catch (err) {
      pushToast({
        type: "error",
        title: "Failed to load audit detail",
        message: err instanceof Error ? err.message : "Conversation not found",
      });
    } finally {
      setDrawerLoading(false);
    }
  };

  const handleGlobalSearchSubmit = () => {
    setExplorerFilters({ search: globalSearch });
    setActivePage("explorer");
  };

  const navigateWithExplorerFilters = (filters: { agent_id?: string; category?: string }) => {
    setExplorerFilters(filters);
    setActivePage("explorer");
  };

  return (
    <DashboardLayout
      activePage={activePage}
      onNavigate={(p) => {
        if (p !== "explorer") setExplorerFilters({});
        setActivePage(p);
      }}
      globalSearch={globalSearch}
      onGlobalSearchChange={setGlobalSearch}
      onGlobalSearchSubmit={handleGlobalSearchSubmit}
      health={health}
      agentCount={agentCount}
      compliancePct={compliancePct}
      failureCount={failureCount}
    >
      <Suspense fallback={<div className="p-6 text-sm text-slate-400">Loading view…</div>}>
      {activePage === "overview" && (
        <OverviewPage
          onOpenConversation={openConversation}
          onNavigatePolicies={() => setActivePage("policies")}
          onFilterExplorer={navigateWithExplorerFilters}
        />
      )}
      {activePage === "explorer" && (
        <ExplorerPage
          initialSearch={explorerFilters.search ?? ""}
          initialAgentId={explorerFilters.agent_id ?? "all"}
          initialCategory={explorerFilters.category ?? "all"}
          onOpenConversation={openConversation}
        />
      )}
      {activePage === "policies" && <PoliciesPage />}
      {activePage === "lab" && <AdversarialLabPage />}
      {activePage === "agents" && (
        <AgentsPage onInspectAgent={(agentId) => navigateWithExplorerFilters({ agent_id: agentId })} />
      )}
      {activePage === "reports" && <ReportsPage />}
      {activePage === "simulator" && <SimulatorPage />}
      </Suspense>

      <ConversationDrawer
        record={drawerRecord}
        loading={drawerLoading}
        onClose={() => {
          setDrawerRecord(null);
          setDrawerLoading(false);
        }}
      />
    </DashboardLayout>
  );
};

export function App() {
  const [authenticated, setAuthenticated] = useState(() => Boolean(getAccessToken()));

  useEffect(() => {
    const onExpired = () => {
      clearAccessToken();
      setAuthenticated(false);
    };
    window.addEventListener("vigil-auth-expired", onExpired);
    return () => window.removeEventListener("vigil-auth-expired", onExpired);
  }, []);

  return (
    <ToastProvider>
      {authenticated ? (
        <AppShell />
      ) : (
        <LoginPage onAuthenticated={() => setAuthenticated(true)} />
      )}
    </ToastProvider>
  );
}

export default App;
