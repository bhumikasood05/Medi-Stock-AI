import { lazy, Suspense } from "react";
import { ArrowRight } from "lucide-react";
import { BrowserRouter, Link, Route, Routes } from "react-router-dom";

import Sidebar from "./components/layout/Sidebar";
import TopBar from "./components/layout/TopBar";

import OverviewPage from "./pages/OverviewPage";

const CopilotPage = lazy(() => import("./pages/CopilotPage"));
const DecisionsPage = lazy(() => import("./pages/DecisionsPage"));
const ExpiryPage = lazy(() => import("./pages/ExpiryPage"));
const InventoryPage = lazy(() => import("./pages/InventoryPage"));
const StockoutPage = lazy(() => import("./pages/StockoutPage"));

function NotFoundView() {
  return (
    <div className="card">
      <div className="card-header">
        <h2 className="card-title">Page Not Found</h2>
        <span className="badge badge--warning">404</span>
      </div>
      <p className="card-muted" style={{ marginBottom: 14 }}>
        The requested MediStock AI route does not exist. Return to the main command center overview.
      </p>
      <Link className="btn btn--primary" to="/">
        <span>Back to Overview</span>
        <ArrowRight size={14} aria-hidden="true" />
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
                <Route path="/" element={<OverviewPage />} />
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
