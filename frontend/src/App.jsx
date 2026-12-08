import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { ArrowRight, RefreshCw } from "lucide-react";
import { BrowserRouter, Link, Route, Routes } from "react-router-dom";

import {
  fetchCopilotStatus,
  fetchExpirySummary,
  fetchFacilities,
  fetchHealth,
  fetchMedicines,
  fetchProcurementRecommendations,
  fetchRedistributionRecommendations,
  fetchStockoutPredictions,
  fetchSystemMetadata,
} from "./api/client";
import StateBanner from "./components/common/StateBanner";
import Sidebar from "./components/layout/Sidebar";
import TopBar from "./components/layout/TopBar";
import {
  isAbortError,
  normalizeProcurementResponse,
  normalizeRedistributionResponse,
} from "./utils/decisionHelpers";

const CopilotPage = lazy(() => import("./pages/CopilotPage"));
const DecisionsPage = lazy(() => import("./pages/DecisionsPage"));
const ExpiryPage = lazy(() => import("./pages/ExpiryPage"));
const InventoryPage = lazy(() => import("./pages/InventoryPage"));
const StockoutPage = lazy(() => import("./pages/StockoutPage"));

const DB_BADGE_MAP = {
  connected: { label: "Connected", className: "badge badge--success" },
  not_configured: { label: "Not Configured", className: "badge badge--warning" },
  unavailable: { label: "Unavailable", className: "badge badge--danger" },
};

const RISK_BADGE_MAP = {
  Critical: "badge badge--danger",
  High: "badge badge--warning",
  Medium: "badge badge--neutral",
  Low: "badge badge--success",
};

const MODULE_LINKS = [
  {
    key: "predictive_stockout_ml",
    title: "Stockout ML & Demand Forecast",
    to: "/stockout",
    cta: "Open Stockout ML",
    summary: "Next-day demand prediction, runway days, and risk classification.",
  },
  {
    key: "expiry_intelligence",
    title: "Deterministic FEFO Expiry Risk",
    to: "/expiry",
    cta: "Open Expiry Risk",
    summary: "Batch-level expiry windows, projected wastage, and value at risk.",
  },
  {
    key: "smart_redistribution",
    title: "Smart FEFO Redistribution",
    to: "/redistribution",
    cta: "Open Transfers",
    summary: "Cold-chain and safety-stock-compliant donor-to-deficit transfers.",
  },
  {
    key: "intelligent_procurement",
    title: "Intelligent Procurement",
    to: "/procurement",
    cta: "Open Procurement",
    summary: "Lead-time-aware order sizing after deducting approved pipeline stock.",
  },
  {
    key: "ai_decision_intelligence",
    title: "Grounded AI Decision Copilot",
    to: "/decision-ai",
    cta: "Open AI Copilot",
    summary: "Evidence-backed explanations with strict numeric grounding checks.",
  },
  {
    key: "simulated_data_and_inventory",
    title: "Simulated Inventory Explorer",
    to: "/inventory",
    cta: "Open Simulated Data",
    summary: "Inspect facilities, medicines, suppliers, and FEFO inventory batches.",
  },
];

function formatUsd(value) {
  return Number(value || 0).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function ExecutiveOverview() {
  const [health, setHealth] = useState(null);
  const [metadata, setMetadata] = useState(null);
  const [stockout, setStockout] = useState(null);
  const [expiry, setExpiry] = useState(null);
  const [redistribution, setRedistribution] = useState(null);
  const [procurement, setProcurement] = useState(null);
  const [copilotStatus, setCopilotStatus] = useState(null);
  const [counts, setCounts] = useState({ facilities: null, medicines: null });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [dataWarning, setDataWarning] = useState("");

  const loadDashboard = useCallback(async (signal) => {
    setLoading(true);
    setError("");
    setDataWarning("");

    const results = await Promise.allSettled([
      fetchHealth({ signal }),
      fetchSystemMetadata({ signal }),
      fetchStockoutPredictions({ limit: 150, signal }),
      fetchExpirySummary({ signal }),
      fetchRedistributionRecommendations({ limit: 100, signal }),
      fetchProcurementRecommendations({ limit: 100, signal }),
      fetchFacilities({ limit: 50, signal }),
      fetchMedicines({ limit: 50, signal }),
      fetchCopilotStatus({ signal }),
    ]);

    if (signal?.aborted) return;

    const [
      healthOutcome,
      metadataOutcome,
      stockoutOutcome,
      expiryOutcome,
      redistOutcome,
      procOutcome,
      facOutcome,
      medOutcome,
      copilotOutcome,
    ] = results;

    if (healthOutcome.status === "fulfilled") {
      setHealth(healthOutcome.value);
    } else if (!isAbortError(healthOutcome.reason)) {
      setError(healthOutcome.reason?.message || "Unable to reach backend API.");
    }

    if (metadataOutcome.status === "fulfilled") {
      setMetadata(metadataOutcome.value);
    }

    if (stockoutOutcome.status === "fulfilled") {
      setStockout(stockoutOutcome.value);
    }
    if (expiryOutcome.status === "fulfilled") {
      setExpiry(expiryOutcome.value);
    }
    if (redistOutcome.status === "fulfilled") {
      setRedistribution(normalizeRedistributionResponse(redistOutcome.value));
    }
    if (procOutcome.status === "fulfilled") {
      setProcurement(normalizeProcurementResponse(procOutcome.value));
    }

    setCounts({
      facilities:
        facOutcome.status === "fulfilled" ? facOutcome.value.total ?? facOutcome.value.items?.length ?? 0 : null,
      medicines:
        medOutcome.status === "fulfilled" ? medOutcome.value.total ?? medOutcome.value.items?.length ?? 0 : null,
    });

    if (copilotOutcome.status === "fulfilled") {
      setCopilotStatus(copilotOutcome.value);
    }

    const failedAnalytics = [
      stockoutOutcome,
      expiryOutcome,
      redistOutcome,
      procOutcome,
      facOutcome,
    ].filter((r) => r.status === "rejected" && !isAbortError(r.reason));

    if (failedAnalytics.length > 0 && healthOutcome.status === "fulfilled") {
      setDataWarning(
        failedAnalytics[0].reason?.message ||
          "Some supply-chain analytics could not be loaded yet."
      );
    }

    if (!signal?.aborted) setLoading(false);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadDashboard(controller.signal);
    return () => controller.abort();
  }, [loadDashboard]);

  const dbBadge =
    DB_BADGE_MAP[health?.database_status] || {
      label: loading ? "Checking..." : "Unknown",
      className: "badge badge--neutral",
    };

  const criticalCount = stockout?.risk_counts?.Critical ?? 0;
  const highCount = stockout?.risk_counts?.High ?? 0;
  const urgentRiskTotal = stockout ? criticalCount + highCount : null;
  const topAlerts = (stockout?.items || []).slice(0, 5);

  const urgentExpiryBatches = expiry
    ? (expiry.expired_batches_count ?? 0) + (expiry.expiring_within_critical_count ?? 0)
    : null;

  const isEmptyDataset =
    counts.facilities === 0 && counts.medicines === 0 && !loading;

  return (
    <>
      <StateBanner
        variant="warning"
        title="Simulated Demonstration Mode"
        message={
          health?.simulation?.disclaimer ||
          "All healthcare inventory records and forecasts in MediStock AI are simulated and not clinically validated."
        }
      />

      {error && (
        <StateBanner
          variant="danger"
          title="Backend Connection Error"
          message={`${error} Verify the FastAPI backend is reachable at /api/v1.`}
        />
      )}

      {dataWarning && !error && (
        <StateBanner
          variant="danger"
          title="Analytics Data Unavailable"
          message={dataWarning}
        />
      )}

      {isEmptyDataset && (
        <StateBanner
          variant="info"
          title="No Simulated Inventory Loaded Yet"
          message="Open the Simulated Data page to initialize and load the demonstration facilities, medicines, batches, and 90-day consumption logs."
        />
      )}

      <div className="toolbar">
        <div>
          <h3 className="card-title">Supply Chain Command Center</h3>
          <p className="card-muted">
            Live predictive stockout alerts, FEFO expiry intelligence, redistribution, and procurement across simulated last-mile facilities.
          </p>
        </div>
        <button
          className="btn"
          type="button"
          onClick={() => loadDashboard()}
          disabled={loading}
        >
          <RefreshCw size={14} />
          <span>{loading ? "Refreshing..." : "Refresh Dashboard"}</span>
        </button>
      </div>

      <div className="card-grid">
        <div className="card">
          <div className="card-header">
            <span className="card-title">Critical &amp; High Stockout Risk</span>
            <span className="badge badge--danger">{criticalCount} Critical</span>
          </div>
          <div className="kpi-value">
            {urgentRiskTotal !== null ? urgentRiskTotal : "—"}
          </div>
          <p className="card-muted" style={{ marginBottom: 12 }}>
            {highCount} High risk across {stockout?.total ?? 0} tracked facility-medicine pairs.
          </p>
          <Link className="btn" to="/stockout">
            <span>View Stockout ML</span>
            <ArrowRight size={14} />
          </Link>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Urgent Expiry Batches</span>
            <span className="badge badge--warning">FEFO Rules</span>
          </div>
          <div className="kpi-value">
            {urgentExpiryBatches !== null ? urgentExpiryBatches : "—"}
          </div>
          <p className="card-muted" style={{ marginBottom: 12 }}>
            ${formatUsd(expiry?.total_value_at_risk_usd)} total value at risk across{" "}
            {expiry?.total_batches_analyzed ?? 0} batches.
          </p>
          <Link className="btn" to="/expiry">
            <span>Inspect Expiry Risk</span>
            <ArrowRight size={14} />
          </Link>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Redistribution Transfers</span>
            <span className="badge badge--success">FEFO + Cold Chain</span>
          </div>
          <div className="kpi-value">
            {redistribution ? redistribution.total : "—"}
          </div>
          <p className="card-muted" style={{ marginBottom: 12 }}>
            {Number(redistribution?.totalRecommendedUnits || 0).toLocaleString()} units eligible for safe transfer.
          </p>
          <Link className="btn" to="/redistribution">
            <span>Review Transfers</span>
            <ArrowRight size={14} />
          </Link>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Procurement Orders</span>
            <span className="badge badge--neutral">Lead-Time Sized</span>
          </div>
          <div className="kpi-value">
            {procurement ? procurement.total : "—"}
          </div>
          <p className="card-muted" style={{ marginBottom: 12 }}>
            Est. ${formatUsd(procurement?.totalEstimatedCostUsd)} across{" "}
            {Number(procurement?.totalRecommendedUnits || 0).toLocaleString()} units.
          </p>
          <Link className="btn" to="/procurement">
            <span>Review Procurement</span>
            <ArrowRight size={14} />
          </Link>
        </div>
      </div>

      <div className="two-col-grid">
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">Top Priority Stockout Alerts</h3>
            <Link className="btn" to="/stockout">
              <span>All Predictions</span>
              <ArrowRight size={14} />
            </Link>
          </div>
          {loading ? (
            <p className="card-muted">Loading stockout predictions...</p>
          ) : topAlerts.length === 0 ? (
            <p className="card-muted">
              No stockout predictions available yet. Ensure simulated inventory is seeded.
            </p>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Facility</th>
                    <th>Medicine</th>
                    <th>Stock</th>
                    <th>Runway</th>
                    <th>Risk</th>
                  </tr>
                </thead>
                <tbody>
                  {topAlerts.map((item) => (
                    <tr key={`${item.facility_id}-${item.medicine_id}`}>
                      <td>{item.facility_code}</td>
                      <td>{item.medicine_name}</td>
                      <td>
                        {item.available_stock} {item.medicine_unit}
                      </td>
                      <td>
                        {item.estimated_days_remaining !== null &&
                        item.estimated_days_remaining !== undefined
                          ? `${item.estimated_days_remaining}d`
                          : "—"}
                      </td>
                      <td>
                        <span
                          className={
                            RISK_BADGE_MAP[item.risk_level] || "badge badge--neutral"
                          }
                        >
                          {item.risk_level}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-header">
            <h3 className="card-title">AI Decision Copilot &amp; Network Summary</h3>
            <span
              className={
                copilotStatus?.gemini_configured
                  ? "badge badge--success"
                  : "badge badge--neutral"
              }
            >
              {copilotStatus?.gemini_configured
                ? "Gemini Active"
                : "Grounded Local Engine"}
            </span>
          </div>
          <p className="card-muted" style={{ marginBottom: 14 }}>
            Ask grounded natural-language questions about stockout risks, near-expiry batches, FEFO transfers, and urgent procurement across{" "}
            <strong>{counts.facilities ?? "—"}</strong> simulated facilities and{" "}
            <strong>{counts.medicines ?? "—"}</strong> essential medicines.
          </p>
          <div className="toolbar" style={{ justifyContent: "flex-start" }}>
            <Link className="btn btn--primary" to="/decision-ai">
              <span>Ask AI Decision Copilot</span>
              <ArrowRight size={14} />
            </Link>
            <Link className="btn" to="/inventory">
              <span>Explore Simulated Data</span>
            </Link>
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <h3 className="card-title">System Health &amp; Deployment Runtime</h3>
        </div>
        <div className="card-grid">
          <div className="card">
            <div className="card-header">
              <span className="card-title">FastAPI Backend</span>
              <span className={health ? "badge badge--success" : "badge badge--neutral"}>
                {health ? "Online" : loading ? "Checking" : "Offline"}
              </span>
            </div>
            <p className="card-muted">
              Version: <span className="mono">{health?.version || "—"}</span>
              <br />
              Environment: <span className="mono">{health?.environment || "—"}</span>
            </p>
          </div>

          <div className="card">
            <div className="card-header">
              <span className="card-title">Neon PostgreSQL Database</span>
              <span className={dbBadge.className}>{dbBadge.label}</span>
            </div>
            <p className="card-muted">
              {health?.database_detail || "Checking database connectivity..."}
            </p>
          </div>

          <div className="card">
            <div className="card-header">
              <span className="card-title">Gemini AI Adapter</span>
              <span
                className={
                  health?.gemini_configured
                    ? "badge badge--success"
                    : "badge badge--neutral"
                }
              >
                {health?.gemini_configured ? "Key Configured" : "Local Fallback Active"}
              </span>
            </div>
            <p className="card-muted">
              Optional Gemini synthesis activates when <span className="mono">GEMINI_API_KEY</span> is set; deterministic grounded answers are currently active.
            </p>
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <h3 className="card-title">MediStock AI Modules</h3>
        </div>
        <div className="card-grid">
          {MODULE_LINKS.map((mod) => {
            const moduleStatus = metadata?.modules?.[mod.key] || "ready";
            return (
              <div className="card" key={mod.key}>
                <div className="card-header">
                  <span className="card-title">{mod.title}</span>
                  <span className="badge badge--success">
                    {moduleStatus.replaceAll("_", " ")}
                  </span>
                </div>
                <p className="card-muted" style={{ marginBottom: 12 }}>
                  {mod.summary}
                </p>
                <Link className="btn" to={mod.to}>
                  <span>{mod.cta}</span>
                  <ArrowRight size={14} />
                </Link>
              </div>
            );
          })}
        </div>
      </div>
    </>
  );
}

function NotFoundView() {
  return (
    <div className="card">
      <div className="card-header">
        <h3 className="card-title">Page Not Found</h3>
        <span className="badge badge--warning">404</span>
      </div>
      <p className="card-muted" style={{ marginBottom: 14 }}>
        The requested MediStock AI route does not exist. Return to the main command center overview.
      </p>
      <Link className="btn btn--primary" to="/">
        <span>Back to Overview</span>
        <ArrowRight size={14} />
      </Link>
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <a className="skip-link" href="#main-content">
        Skip to main content
      </a>
      <div className="app-shell">
        <Sidebar />
        <div className="main-area">
          <TopBar
            title="Last-Mile Essential Medicine Command Center"
            subtitle="Predictive Stockout ML, FEFO Expiry Intelligence & Grounded AI Copilot"
          />
          <main id="main-content" className="page-content">
            <Suspense
              fallback={
                <div className="card" role="status">
                  <p className="card-muted">Loading module...</p>
                </div>
              }
            >
              <Routes>
                <Route path="/" element={<ExecutiveOverview />} />
                <Route path="/stockout" element={<StockoutPage />} />
                <Route path="/expiry" element={<ExpiryPage />} />
                <Route
                  path="/redistribution"
                  element={<DecisionsPage initialTab="redistribution" />}
                />
                <Route
                  path="/procurement"
                  element={<DecisionsPage initialTab="procurement" />}
                />
                <Route
                  path="/decisions"
                  element={<DecisionsPage initialTab="redistribution" />}
                />
                <Route path="/decision-ai" element={<CopilotPage />} />
                <Route path="/copilot" element={<CopilotPage />} />
                <Route path="/inventory" element={<InventoryPage />} />
                <Route path="*" element={<NotFoundView />} />
              </Routes>
            </Suspense>
          </main>
        </div>
      </div>
    </BrowserRouter>
  );
}
