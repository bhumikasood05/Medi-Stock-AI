import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { BrowserRouter, Route, Routes } from "react-router-dom";

import { fetchHealth, fetchSystemMetadata } from "./api/client";
import StateBanner from "./components/common/StateBanner";
import Sidebar from "./components/layout/Sidebar";
import TopBar from "./components/layout/TopBar";
import { isAbortError } from "./utils/decisionHelpers";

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

function StageOneOverview() {
  const [health, setHealth] = useState(null);
  const [metadata, setMetadata] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadStatus = useCallback(async (signal) => {
    setLoading(true);
    setError("");
    try {
      const [healthRes, metadataRes] = await Promise.all([
        fetchHealth({ signal }),
        fetchSystemMetadata({ signal }),
      ]);
      if (signal?.aborted) return;
      setHealth(healthRes);
      setMetadata(metadataRes);
    } catch (err) {
      if (isAbortError(err) || signal?.aborted) return;
      setError(err.message || "Unable to reach backend API.");
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadStatus(controller.signal);
    return () => controller.abort();
  }, [loadStatus]);

  const dbBadge =
    DB_BADGE_MAP[health?.database_status] || {
      label: loading ? "Checking..." : "Unknown",
      className: "badge badge--neutral",
    };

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
          message={`${error} Make sure the FastAPI server is running on port 8000.`}
        />
      )}

      <div className="card">
        <div className="card-header">
          <h3 className="card-title">Stage 1 System Health & Environment</h3>
          <button className="btn" type="button" onClick={() => loadStatus()} disabled={loading}>
            <RefreshCw size={14} />
            <span>{loading ? "Refreshing..." : "Refresh Status"}</span>
          </button>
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
              <span className="card-title">PostgreSQL Database</span>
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
                {health?.gemini_configured ? "Key Configured" : "Deferred (Stage 5+)"}
              </span>
            </div>
            <p className="card-muted">
              Optional Gemini API integration will plug into the Decision Intelligence
              service in Stage 5 via <span className="mono">GEMINI_API_KEY</span>.
            </p>
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <h3 className="card-title">Module Implementation Roadmap</h3>
        </div>
        <div className="card-grid">
          {metadata?.modules &&
            Object.entries(metadata.modules).map(([moduleKey, stageStatus]) => (
              <div className="card" key={moduleKey}>
                <div className="card-header">
                  <span className="card-title" style={{ textTransform: "capitalize" }}>
                    {moduleKey.replaceAll("_", " ")}
                  </span>
                  <span
                    className={
                      stageStatus === "ready"
                        ? "badge badge--success"
                        : "badge badge--neutral"
                    }
                  >
                    {stageStatus.replaceAll("_", " ")}
                  </span>
                </div>
                <p className="card-muted">
                  Endpoint namespace ready under <span className="mono">/api/v1</span>.
                </p>
              </div>
            ))}
        </div>
      </div>
    </>
  );
}

function PlannedStagePage({ title, stage, description }) {
  return (
    <div className="card">
      <div className="card-header">
        <h3 className="card-title">{title}</h3>
        <span className="badge badge--neutral">{stage}</span>
      </div>
      <p className="card-muted">{description}</p>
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
            subtitle="Stage 5 Phase 1 Active — Grounded AI Decision Copilot"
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
                <Route path="/" element={<StageOneOverview />} />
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
              </Routes>
            </Suspense>
          </main>
        </div>
      </div>
    </BrowserRouter>
  );
}
