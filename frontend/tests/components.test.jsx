import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../src/App";
import ExpiryHorizonChart from "../src/components/charts/ExpiryHorizonChart";
import StockoutRunwayChart from "../src/components/charts/StockoutRunwayChart";
import StateBanner from "../src/components/common/StateBanner";
import Sidebar from "../src/components/layout/Sidebar";
import TopBar from "../src/components/layout/TopBar";
import CopilotPage from "../src/pages/CopilotPage";
import DecisionsPage from "../src/pages/DecisionsPage";
import OverviewPage from "../src/pages/OverviewPage";

function jsonResponse(payload, status = 200) {
  return Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  });
}

function createApiMock(overrides = {}) {
  const defaults = {
    "/health": {
      status: "ok",
      version: "0.1.0",
      environment: "test",
      database_status: "connected",
      database_detail: "PostgreSQL connection healthy.",
      gemini_configured: false,
      simulation: {
        is_simulated: true,
        clinically_validated: false,
        disclaimer: "All data is simulated and not clinically validated.",
      },
    },
    "/system/metadata": {
      modules: {
        predictive_stockout_ml: "ready",
        expiry_intelligence: "ready",
        smart_redistribution: "ready",
        intelligent_procurement: "ready",
        ai_decision_intelligence: "ready",
        simulated_data_and_inventory: "ready",
      },
    },
    "/facilities": {
      total: 1,
      items: [{ id: 1, code: "PHC-01", name: "Riverbend PHC (Simulated)" }],
    },
    "/suppliers": {
      total: 1,
      items: [{ id: 1, name: "MedSupply Regional Hub (Simulated)", avg_lead_time_days: 4, reliability_score: 0.94, contact_region: "Central" }],
    },
    "/medicines": {
      total: 1,
      items: [{ id: 1, sku: "MED-AMOX-500", name: "Amoxicillin 500mg", unit: "tablets" }],
    },
    "/inventory/batches": {
      total: 1,
      items: [{ id: 1, facility_code: "PHC-01", facility_name: "Riverbend PHC", medicine_name: "Amoxicillin 500mg", medicine_unit: "tablets", batch_number: "SIM-1", quantity_on_hand: 100, expiry_date: "2027-01-15", status: "ACTIVE" }],
    },
    "/predictions/stockout": {
      total: 2,
      risk_counts: { Critical: 1, High: 1, Medium: 0, Low: 0 },
      items: [
        {
          facility_id: 1,
          facility_code: "PHC-01",
          facility_name: "Riverbend PHC (Simulated)",
          facility_type: "PHC",
          medicine_id: 1,
          medicine_sku: "MED-AMOX-500",
          medicine_name: "Amoxicillin 500mg",
          medicine_unit: "tablets",
          available_stock: 10,
          avg_daily_consumption_30d: 5,
          predicted_daily_consumption: 5,
          trend_pct: 4.2,
          estimated_days_remaining: 2,
          estimated_stockout_date: "2026-12-10",
          risk_level: "Critical",
          explanation_summary: "Low stock at PHC-01.",
          explanation_factors: ["Only 2.0 days remaining."],
        },
      ],
    },
    "/predictions/facilities/": {
      consumption_trend: [{ date: "2026-12-01", quantity_consumed: 5, rolling_7d_avg: 5 }],
    },
    "/predictions/model-evaluation": {
      selected_model: "RandomForestRegressor",
      split_summary: { train_rows: 100, train_date_range: ["2026-09-01", "2026-11-01"], validation_rows: 20, test_rows: 20 },
      test_daily_actual_vs_predicted: [{ date: "2026-11-15", actual_consumption: 10, predicted_consumption: 10.2 }],
      models_compared: [{ model_name: "RandomForestRegressor", validation_metrics: { mae: 2.5 }, test_metrics: { mae: 2.9, rmse: 5.5, r2: 0.95 } }],
    },
    "/expiry/summary": {
      expired_batches_count: 1,
      expiring_within_critical_count: 2,
      expiring_within_warning_count: 3,
      total_batches_analyzed: 10,
      total_units_at_risk: 200,
      total_value_at_risk_usd: 150.5,
      total_projected_wastage_units: 40,
      total_projected_wastage_value_usd: 30.0,
      buckets: [{ category: "CRITICAL_EXPIRY", stock_value_usd: 150.5, projected_wastage_value_usd: 30.0, total_units: 200, batch_count: 2 }],
    },
    "/expiry/batches": { total: 0, items: [] },
    "/decisions/redistribution": {
      total: 1,
      total_recommended_units: 40,
      items: [
        {
          recommendation_id: "REDIST-1-2-1-1",
          source_facility_id: 1,
          source_facility_code: "DH-01",
          destination_facility_id: 2,
          destination_facility_code: "PHC-01",
          medicine_id: 1,
          medicine_name: "Amoxicillin 500mg",
          medicine_unit: "tablets",
          batch_id: 1,
          batch_number: "SIM-A1",
          days_until_expiry: 45,
          recommended_quantity: 40,
          recipient_days_remaining_before: 2,
          recipient_days_remaining_after: 10,
          distance_km: 12.5,
          estimated_transit_days: 1,
          urgency: "Critical",
          decision_status: "RECOMMENDED",
          reason: "Transfer 40 tablets from DH-01 to PHC-01.",
          calculation_breakdown: ["FEFO batch SIM-A1 expires in 45d."],
        },
      ],
    },
    "/decisions/procurement": {
      total: 1,
      total_recommended_units: 120,
      total_estimated_cost_usd: 240.0,
      items: [
        {
          recommendation_id: "PROC-1-1",
          facility_id: 1,
          facility_code: "PHC-01",
          medicine_id: 1,
          medicine_name: "Amoxicillin 500mg",
          medicine_unit: "tablets",
          usable_stock: 10,
          reorder_point_units: 50,
          supplier_name: "MedSupply Regional Hub (Simulated)",
          lead_time_days: 4,
          recommended_order_quantity: 120,
          estimated_cost_usd: 240.0,
          order_by_date: "2026-12-08",
          urgency: "Critical",
          decision_status: "RECOMMENDED",
          reason: "Order 120 tablets for PHC-01.",
          calculation_breakdown: ["Reorder point = 50 tablets."],
        },
      ],
    },
    "/decisions/actions": { total: 0, items: [] },
    "/copilot/status": {
      provider_mode: "grounded_local_engine",
      gemini_configured: false,
      model_name: "gemini-2.5-flash",
      suggested_questions: ["Which facilities have the highest stockout risk?"],
    },
    "/copilot/ask": {
      provider_used: "grounded_local_engine",
      provider_label: "Grounded Local Synthesis Engine",
      fallback_used: false,
      refused_for_safety: false,
      answer: "PHC-01 has Critical stockout risk for Amoxicillin 500mg.",
      summary_points: ["Critical=1, High=1"],
      evidence_items: [
        {
          facility_name: "PHC-01 — Riverbend PHC (Simulated)",
          medicine_name: "Amoxicillin 500mg",
          quantity_and_forecast: "10 tablets (2d runway)",
          risk_or_urgency: "Critical",
          calculation_or_reasoning: "Usable stock covers 2 days.",
          supporting_api: "/api/v1/predictions/stockout",
        },
      ],
      verification_prompt: "Verify in Decision Center before approving.",
    },
  };

  const map = { ...defaults, ...overrides };
  return vi.fn((url) => {
    const clean = String(url);
    const matchedKey = Object.keys(map).find((k) => clean.includes(k));
    if (!matchedKey) return jsonResponse({}, 404);
    const value = map[matchedKey];
    if (value instanceof Error) return Promise.reject(value);
    return jsonResponse(value);
  });
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Layout & Common Accessibility", () => {
  it("keeps single h1 in TopBar, non-heading brand in Sidebar, and simulation disclaimer", () => {
    render(
      <MemoryRouter>
        <Sidebar />
        <TopBar
          title="Last-Mile Essential Medicine Command Center"
          subtitle="Command Center"
        />
      </MemoryRouter>
    );

    const headings = screen.getAllByRole("heading", { level: 1 });
    expect(headings).toHaveLength(1);
    expect(headings[0]).toHaveTextContent("Last-Mile Essential Medicine Command Center");
    expect(screen.getByText("MediStock AI").tagName).toBe("P");
    expect(screen.getByText("SIMULATED DATA — NOT FOR CLINICAL USE")).toBeInTheDocument();
    expect(screen.getByRole("complementary", { name: "Sidebar" })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Primary Navigation" })).toBeInTheDocument();
    expect(screen.getAllByRole("link")).toHaveLength(7);
  });

  it("uses role='alert' for danger StateBanner and role='status' for info/warning", () => {
    const { rerender } = render(
      <StateBanner variant="danger" title="Error" message="Failed request" />
    );
    expect(screen.getByRole("alert")).toHaveTextContent("Failed request");

    rerender(<StateBanner variant="warning" title="Notice" message="Simulated mode" />);
    expect(screen.getByRole("status")).toHaveTextContent("Simulated mode");
  });

  it("adds accessible role='img' and labels to charts", () => {
    render(
      <>
        <StockoutRunwayChart
          predictions={[
            {
              facility_code: "PHC-01",
              medicine_sku: "MED-AMOX",
              medicine_name: "Amoxicillin",
              estimated_days_remaining: 3,
              risk_level: "Critical",
            },
          ]}
        />
        <ExpiryHorizonChart
          buckets={[
            {
              category: "CRITICAL_EXPIRY",
              stock_value_usd: 100,
              projected_wastage_value_usd: 25,
              total_units: 50,
              batch_count: 1,
            },
          ]}
        />
      </>
    );

    const chartImgs = screen.getAllByRole("img");
    expect(chartImgs).toHaveLength(2);
    expect(chartImgs[0]).toHaveAttribute("aria-label", expect.stringMatching(/stockout runway/i));
    expect(chartImgs[1]).toHaveAttribute("aria-label", expect.stringMatching(/expiry/i));
  });
});

describe("Routing & Page Components", () => {
  it("renders OverviewPage KPIs, scope='col' table headers, and honest fallback status", async () => {
    vi.stubGlobal("fetch", createApiMock());
    render(
      <MemoryRouter>
        <OverviewPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Amoxicillin 500mg")).toBeInTheDocument();
    expect(screen.getByText("Local Fallback Active")).toBeInTheDocument();
    expect(screen.getByText("Grounded Local Engine")).toBeInTheDocument();

    const table = screen.getByRole("table");
    const colHeaders = within(table).getAllByRole("columnheader");
    expect(colHeaders).toHaveLength(5);
    colHeaders.forEach((th) => expect(th).toHaveAttribute("scope", "col"));
  });

  it("shows empty dataset guidance banner cleanly when database has zero records", async () => {
    vi.stubGlobal(
      "fetch",
      createApiMock({
        "/facilities": { total: 0, items: [] },
        "/medicines": { total: 0, items: [] },
        "/predictions/stockout": {
          total: 0,
          risk_counts: { Critical: 0, High: 0, Medium: 0, Low: 0 },
          items: [],
        },
      })
    );
    render(
      <MemoryRouter>
        <OverviewPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/No Simulated Inventory Loaded Yet/i)).toBeInTheDocument();
  });

  it("supports ARIA tabs, tab switching, row detail inspection, and unique button labels in DecisionsPage", async () => {
    vi.stubGlobal("fetch", createApiMock());
    render(
      <MemoryRouter>
        <DecisionsPage initialTab="redistribution" />
      </MemoryRouter>
    );

    const tablist = screen.getByRole("tablist", { name: "Decision Center views" });
    const tabs = within(tablist).getAllByRole("tab");
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByRole("button", { name: /Approve transfer from DH-01 to PHC-01/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("row", { name: /Inspect transfer DH-01 to PHC-01/i }));
    expect(await screen.findByText(/Transfer Plan: DH-01 → PHC-01/i)).toBeInTheDocument();

    fireEvent.click(tabs[1]);
    expect(tabs[1]).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByRole("button", { name: /Approve procurement order for PHC-01/i })).toBeInTheDocument();
  });

  it("announces Copilot replies in aria-live='polite' region with grounded evidence", async () => {
    vi.stubGlobal("fetch", createApiMock());
    render(
      <MemoryRouter>
        <CopilotPage />
      </MemoryRouter>
    );

    const chip = await screen.findByRole("button", {
      name: "Which facilities have the highest stockout risk?",
    });
    fireEvent.click(chip);

    expect(await screen.findByText(/PHC-01 has Critical stockout risk/i)).toBeInTheDocument();
    const feed = screen.getByLabelText("Copilot conversation");
    expect(feed).toHaveAttribute("aria-live", "polite");
    expect(within(feed).getByText(/Source: \/api\/v1\/predictions\/stockout \(Simulated\)/i)).toBeInTheDocument();
  });

  it("surfaces real API rejections on CopilotPage initialization without swallowing errors", async () => {
    vi.stubGlobal(
      "fetch",
      createApiMock({
        "/copilot/status": new Error("Copilot service unavailable"),
      })
    );
    render(
      <MemoryRouter>
        <CopilotPage />
      </MemoryRouter>
    );

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/Copilot service unavailable/i);
  });

  it("routes all seven App routes plus 404 fallback cleanly", async () => {
    vi.stubGlobal("fetch", createApiMock());

    const routeChecks = [
      { path: "/", marker: "Supply Chain Command Center" },
      { path: "/stockout", marker: "Shortest Stockout Runways (Days Remaining)" },
      { path: "/expiry", marker: "Configurable Expiry Windows & Filters" },
      { path: "/redistribution", marker: "FEFO Redistribution Plans" },
      { path: "/procurement", marker: "Procurement Priorities" },
      { path: "/decision-ai", marker: "AI Decision Copilot" },
      { path: "/inventory", marker: "Batch Inventory Explorer" },
      { path: "/unknown-route", marker: "Page Not Found" },
    ];

    for (const { path, marker } of routeChecks) {
      window.history.pushState({}, "", path);
      const { unmount } = render(<App />);
      expect(screen.getByRole("link", { name: "Skip to main content" })).toHaveAttribute(
        "href",
        "#main-content"
      );
      await waitFor(() => {
        expect(screen.getByText(marker)).toBeInTheDocument();
      });
      unmount();
    }
  });
});
