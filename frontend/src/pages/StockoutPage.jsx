import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";

import {
  fetchFacilities,
  fetchFacilityRisk,
  fetchMedicines,
  fetchModelEvaluation,
  fetchStockoutPredictions,
} from "../api/client";
import {
  ActualVsPredictedChart,
  ConsumptionTrendChart,
} from "../components/charts/DemandForecastChart";
import StockoutRunwayChart from "../components/charts/StockoutRunwayChart";
import StateBanner from "../components/common/StateBanner";
import { isAbortError } from "../utils/decisionHelpers";

const RISK_BADGE_MAP = {
  Critical: "badge badge--danger",
  High: "badge badge--warning",
  Medium: "badge badge--neutral",
  Low: "badge badge--success",
};

export default function StockoutPage() {
  const [facilities, setFacilities] = useState([]);
  const [medicines, setMedicines] = useState([]);
  const [predictions, setPredictions] = useState([]);
  const [riskCounts, setRiskCounts] = useState({
    Critical: 0,
    High: 0,
    Medium: 0,
    Low: 0,
  });
  const [evaluation, setEvaluation] = useState(null);
  const [selectedRow, setSelectedRow] = useState(null);
  const [trendData, setTrendData] = useState([]);

  const [facilityFilter, setFacilityFilter] = useState("");
  const [medicineFilter, setMedicineFilter] = useState("");
  const [riskFilter, setRiskFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadTrendForSelection = useCallback(async (row, signal) => {
    if (!row) {
      setTrendData([]);
      return;
    }
    try {
      const res = await fetchFacilityRisk(row.facility_id, row.medicine_id, signal);
      if (signal?.aborted) return;
      setTrendData(res.consumption_trend || []);
    } catch (err) {
      if (isAbortError(err) || signal?.aborted) return;
      setTrendData([]);
    }
  }, []);

  const loadAll = useCallback(
    async (signal) => {
      setLoading(true);
      setError("");
      try {
        const [facRes, medRes, predRes, evalRes] = await Promise.all([
          fetchFacilities({ limit: 50, signal }),
          fetchMedicines({ limit: 50, signal }),
          fetchStockoutPredictions({
            limit: 150,
            facilityId: facilityFilter,
            medicineId: medicineFilter,
            riskLevel: riskFilter,
            signal,
          }),
          fetchModelEvaluation(signal).catch((err) => {
            if (isAbortError(err)) throw err;
            return null;
          }),
        ]);
        if (signal?.aborted) return;

        setFacilities(facRes.items || []);
        setMedicines(medRes.items || []);
        const items = predRes.items || [];
        setPredictions(items);
        setRiskCounts(
          predRes.risk_counts || { Critical: 0, High: 0, Medium: 0, Low: 0 }
        );
        setEvaluation(evalRes);

        if (items.length > 0) {
          setSelectedRow(items[0]);
          await loadTrendForSelection(items[0], signal);
        } else {
          setSelectedRow(null);
          setTrendData([]);
        }
      } catch (err) {
        if (isAbortError(err) || signal?.aborted) return;
        setError(err.message || "Failed to load stockout predictions.");
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [facilityFilter, medicineFilter, riskFilter, loadTrendForSelection]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadAll(controller.signal).catch((err) => {
      if (!isAbortError(err) && !controller.signal.aborted) {
        setError(err?.message || "Failed to load stockout predictions.");
      }
    });
    return () => controller.abort();
  }, [loadAll]);

  const handleSelectRow = (row) => {
    setSelectedRow(row);
    loadTrendForSelection(row).catch((err) => {
      if (!isAbortError(err)) {
        setError(err?.message || "Failed to load facility consumption trend.");
      }
    });
  };

  const selectedModelMetrics = evaluation?.models_compared?.find(
    (m) => m.model_name === evaluation?.selected_model
  );

  return (
    <>
      <StateBanner
        variant="warning"
        title="Simulated ML Forecasts — Not Clinically Validated"
        message="Stockout predictions and Scikit-learn evaluation metrics are computed on simulated historical consumption logs for hackathon decision support only. No inventory is modified automatically."
      />

      {error && <StateBanner variant="danger" title="API Error" message={error} />}

      <div className="card-grid">
        <div className="card">
          <div className="card-header">
            <span className="card-title">Critical Risk (0–5d)</span>
            <span className="badge badge--danger">Critical</span>
          </div>
          <div className="kpi-value">{riskCounts.Critical}</div>
          <p className="card-muted">Zero usable stock or &le; 5 days remaining.</p>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">High Risk (&gt;5–12d)</span>
            <span className="badge badge--warning">High</span>
          </div>
          <div className="kpi-value">{riskCounts.High}</div>
          <p className="card-muted">Near-term stockout pressure requiring attention.</p>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Medium / Low Risk</span>
            <span className="badge badge--success">Healthy</span>
          </div>
          <div className="kpi-value">
            {riskCounts.Medium} / {riskCounts.Low}
          </div>
          <p className="card-muted">&gt;12–25d (Medium) and &gt;25d or 0 demand (Low).</p>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Selected ML Model</span>
            <span className="badge badge--neutral">Chronological Split</span>
          </div>
          <div className="kpi-value" style={{ fontSize: "1.15rem" }}>
            {evaluation?.selected_model || "Moving Avg Fallback"}
          </div>
          <p className="card-muted">
            {selectedModelMetrics
              ? `Test MAE: ${selectedModelMetrics.test_metrics.mae} | RMSE: ${selectedModelMetrics.test_metrics.rmse} | R²: ${selectedModelMetrics.test_metrics.r2}`
              : "Run training script to generate held-out test metrics."}
          </p>
        </div>
      </div>

      <div className="card">
        <div className="card-header toolbar">
          <h2 className="card-title">Filters & Controls</h2>
          <div className="toolbar">
            <select
              className="select-input"
              value={facilityFilter}
              onChange={(e) => setFacilityFilter(e.target.value)}
              aria-label="Filter by facility"
            >
              <option value="">All Facilities</option>
              {facilities.map((fac) => (
                <option key={fac.id} value={fac.id}>
                  {fac.code} — {fac.name}
                </option>
              ))}
            </select>

            <select
              className="select-input"
              value={medicineFilter}
              onChange={(e) => setMedicineFilter(e.target.value)}
              aria-label="Filter by medicine"
            >
              <option value="">All Medicines</option>
              {medicines.map((med) => (
                <option key={med.id} value={med.id}>
                  {med.name}
                </option>
              ))}
            </select>

            <select
              className="select-input"
              value={riskFilter}
              onChange={(e) => setRiskFilter(e.target.value)}
              aria-label="Filter by risk level"
            >
              <option value="">All Risk Tiers</option>
              <option value="Critical">Critical</option>
              <option value="High">High</option>
              <option value="Medium">Medium</option>
              <option value="Low">Low</option>
            </select>

            <button
              className="btn"
              type="button"
              onClick={() => {
                loadAll().catch((err) => {
                  if (!isAbortError(err)) {
                    setError(err?.message || "Failed to refresh stockout predictions.");
                  }
                });
              }}
              disabled={loading}
            >
              <RefreshCw size={14} aria-hidden="true" />
              <span>{loading ? "Loading..." : "Refresh"}</span>
            </button>
          </div>
        </div>
      </div>

      <div className="two-col-grid">
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Shortest Stockout Runways (Days Remaining)</h2>
          </div>
          <StockoutRunwayChart predictions={predictions} />
        </div>

        <div className="card">
          <div className="card-header">
            <h2 className="card-title">
              30-Day Consumption Trend
              {selectedRow ? ` — ${selectedRow.facility_code} (${selectedRow.medicine_sku})` : ""}
            </h2>
          </div>
          <ConsumptionTrendChart
            data={trendData}
            titleLabel={selectedRow?.medicine_name}
          />
        </div>
      </div>

      {selectedRow && (
        <div className="card explanation-box">
          <div className="card-header">
            <h2 className="card-title">
              Prediction Explanation: {selectedRow.facility_name} — {selectedRow.medicine_name}
            </h2>
            <span className={RISK_BADGE_MAP[selectedRow.risk_level]}>
              {selectedRow.risk_level} Risk
            </span>
          </div>
          <p className="card-muted" style={{ color: "var(--color-text-primary)", fontWeight: 500 }}>
            {selectedRow.explanation_summary}
          </p>
          <ul className="explanation-list">
            {selectedRow.explanation_factors.map((factor, idx) => (
              <li key={idx}>{factor}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="card">
        <div className="card-header">
          <h2 className="card-title">
            Facility-Medicine Stockout Predictions ({predictions.length})
          </h2>
          <span className="card-muted">Click any row to view its consumption trend and factors</span>
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Facility</th>
                <th scope="col">Medicine</th>
                <th scope="col">Usable Stock</th>
                <th scope="col">30d Avg/day</th>
                <th scope="col">ML Pred/day</th>
                <th scope="col">7d Trend</th>
                <th scope="col">Est. Runway</th>
                <th scope="col">Est. Stockout Date</th>
                <th scope="col">Risk</th>
              </tr>
            </thead>
            <tbody>
              {predictions.length === 0 ? (
                <tr>
                  <td colSpan={9} className="card-muted">
                    {loading ? "Running predictions..." : "No predictions match current filters."}
                  </td>
                </tr>
              ) : (
                predictions.map((row) => {
                  const isSelected =
                    selectedRow?.facility_id === row.facility_id &&
                    selectedRow?.medicine_id === row.medicine_id;
                  return (
                    <tr
                      key={`${row.facility_id}-${row.medicine_id}`}
                      tabIndex={0}
                      aria-label={`Inspect prediction for ${row.facility_code} ${row.medicine_name}`}
                      className={`clickable-row ${isSelected ? "is-selected" : ""}`}
                      onClick={() => handleSelectRow(row)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          handleSelectRow(row);
                        }
                      }}
                    >
                      <td>
                        <strong>{row.facility_code}</strong>{" "}
                        <span className="card-muted">{row.facility_type}</span>
                      </td>
                      <td>{row.medicine_name}</td>
                      <td>
                        {row.available_stock} {row.medicine_unit}
                      </td>
                      <td className="mono">{row.avg_daily_consumption_30d}</td>
                      <td className="mono">{row.predicted_daily_consumption}</td>
                      <td className="mono">
                        {row.trend_pct >= 0 ? `+${row.trend_pct}%` : `${row.trend_pct}%`}
                      </td>
                      <td className="mono">
                        {row.estimated_days_remaining !== null
                          ? `${row.estimated_days_remaining}d`
                          : "N/A"}
                      </td>
                      <td className="mono">{row.estimated_stockout_date || "N/A"}</td>
                      <td>
                        <span className={RISK_BADGE_MAP[row.risk_level]}>
                          {row.risk_level}
                        </span>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {evaluation && (
        <div className="two-col-grid">
          <div className="card">
            <div className="card-header">
              <h2 className="card-title">
                Actual vs. Predicted Daily Demand (Held-Out Test Split)
              </h2>
            </div>
            <ActualVsPredictedChart data={evaluation.test_daily_actual_vs_predicted} />
          </div>

          <div className="card">
            <div className="card-header">
              <h2 className="card-title">Chronological Model Evaluation</h2>
              <span className="badge badge--warning">Simulated Data</span>
            </div>
            <p className="card-muted" style={{ marginBottom: "10px" }}>
              Train: {evaluation.split_summary?.train_rows} rows (
              {evaluation.split_summary?.train_date_range?.join(" to ")}) · Val:{" "}
              {evaluation.split_summary?.validation_rows} rows · Test:{" "}
              {evaluation.split_summary?.test_rows} rows
            </p>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">Model</th>
                    <th scope="col">Val MAE</th>
                    <th scope="col">Test MAE</th>
                    <th scope="col">Test RMSE</th>
                    <th scope="col">Test R²</th>
                  </tr>
                </thead>
                <tbody>
                  {evaluation.models_compared.map((m) => (
                    <tr
                      key={m.model_name}
                      className={
                        m.model_name === evaluation.selected_model ? "is-selected" : ""
                      }
                    >
                      <td>
                        <strong>{m.model_name}</strong>
                      </td>
                      <td className="mono">{m.validation_metrics.mae}</td>
                      <td className="mono">{m.test_metrics.mae}</td>
                      <td className="mono">{m.test_metrics.rmse}</td>
                      <td className="mono">{m.test_metrics.r2}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
