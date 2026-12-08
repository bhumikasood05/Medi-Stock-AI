import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";

import {
  fetchExpiryBatches,
  fetchExpirySummary,
  fetchFacilities,
  fetchMedicines,
} from "../api/client";
import ExpiryHorizonChart from "../components/charts/ExpiryHorizonChart";
import StateBanner from "../components/common/StateBanner";
import { isAbortError } from "../utils/decisionHelpers";

const EXPIRY_BADGE_MAP = {
  EXPIRED: "badge badge--danger",
  CRITICAL_EXPIRY: "badge badge--warning",
  NEAR_EXPIRY: "badge badge--neutral",
  SAFE: "badge badge--success",
};

export default function ExpiryPage() {
  const [facilities, setFacilities] = useState([]);
  const [medicines, setMedicines] = useState([]);
  const [summary, setSummary] = useState(null);
  const [batches, setBatches] = useState([]);

  const [criticalDays, setCriticalDays] = useState(30);
  const [warningDays, setWarningDays] = useState(90);
  const [facilityFilter, setFacilityFilter] = useState("");
  const [medicineFilter, setMedicineFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadExpiryData = useCallback(
    async (signal) => {
      if (warningDays < criticalDays) {
        setError("Warning window days must be greater than or equal to critical window days.");
        return;
      }
      setLoading(true);
      setError("");
      try {
        const [facRes, medRes, sumRes, batchRes] = await Promise.all([
          fetchFacilities({ limit: 50, signal }),
          fetchMedicines({ limit: 50, signal }),
          fetchExpirySummary({
            criticalDays,
            warningDays,
            facilityId: facilityFilter,
            medicineId: medicineFilter,
            signal,
          }),
          fetchExpiryBatches({
            limit: 150,
            criticalDays,
            warningDays,
            facilityId: facilityFilter,
            medicineId: medicineFilter,
            expiryCategory: categoryFilter,
            signal,
          }),
        ]);
        if (signal?.aborted) return;
        setFacilities(facRes.items || []);
        setMedicines(medRes.items || []);
        setSummary(sumRes);
        setBatches(batchRes.items || []);
      } catch (err) {
        if (isAbortError(err) || signal?.aborted) return;
        setError(err.message || "Failed to load expiry intelligence.");
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [criticalDays, warningDays, facilityFilter, medicineFilter, categoryFilter]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadExpiryData(controller.signal);
    return () => controller.abort();
  }, [loadExpiryData]);

  return (
    <>
      <StateBanner
        variant="info"
        title="Deterministic FEFO Expiry Rules (Distinct from ML Stockout Predictions)"
        message={
          summary?.methodology_note ||
          "Expiry intelligence uses deterministic batch expiry dates, unit cost, and trailing 30-day consumption rules to prioritize First-Expired, First-Out (FEFO) handling on simulated inventory."
        }
      />

      {error && <StateBanner variant="danger" title="Error" message={error} />}

      <div className="card-grid">
        <div className="card">
          <div className="card-header">
            <span className="card-title">Expired Batches</span>
            <span className="badge badge--danger">Quarantine</span>
          </div>
          <div className="kpi-value">{summary?.expired_batches_count ?? "—"}</div>
          <p className="card-muted">Excluded from usable stock calculations.</p>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Critical Window (&le;{criticalDays}d)</span>
            <span className="badge badge--warning">Urgent FEFO</span>
          </div>
          <div className="kpi-value">
            {summary?.expiring_within_critical_count ?? "—"}
          </div>
          <p className="card-muted">
            Plus {summary?.expiring_within_warning_count ?? 0} batch(es) in {criticalDays + 1}–{warningDays}d window.
          </p>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Stock Value at Risk</span>
            <span className="badge badge--warning">Simulated USD</span>
          </div>
          <div className="kpi-value">
            ${summary ? summary.total_value_at_risk_usd.toFixed(2) : "—"}
          </div>
          <p className="card-muted">
            Across {summary?.total_units_at_risk ?? 0} units in expired/warning windows.
          </p>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Projected Expiry Wastage</span>
            <span className="badge badge--danger">Unused Risk</span>
          </div>
          <div className="kpi-value">
            {summary?.total_projected_wastage_units ?? "—"} units
          </div>
          <p className="card-muted">
            Est. ${summary ? summary.total_projected_wastage_value_usd.toFixed(2) : "0.00"} unconsumed before expiry.
          </p>
        </div>
      </div>

      <div className="card">
        <div className="card-header toolbar">
          <h2 className="card-title">Configurable Expiry Windows & Filters</h2>
          <div className="toolbar">
            <label className="filter-label">
              Critical (days):
              <input
                className="number-input"
                type="number"
                min={1}
                max={365}
                value={criticalDays}
                onChange={(e) => setCriticalDays(Math.max(1, Number(e.target.value) || 1))}
              />
            </label>

            <label className="filter-label">
              Warning (days):
              <input
                className="number-input"
                type="number"
                min={1}
                max={730}
                value={warningDays}
                onChange={(e) => setWarningDays(Math.max(1, Number(e.target.value) || 1))}
              />
            </label>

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
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              aria-label="Filter by expiry category"
            >
              <option value="">All Categories</option>
              <option value="EXPIRED">Expired</option>
              <option value="CRITICAL_EXPIRY">Critical Expiry</option>
              <option value="NEAR_EXPIRY">Near Expiry</option>
              <option value="SAFE">Safe</option>
            </select>

            <button className="btn" type="button" onClick={() => loadExpiryData()} disabled={loading}>
              <RefreshCw size={14} aria-hidden="true" />
              <span>{loading ? "Loading..." : "Refresh"}</span>
            </button>
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <h2 className="card-title">Stock Value vs. Projected Wastage by Expiry Window</h2>
        </div>
        <ExpiryHorizonChart buckets={summary?.buckets} />
      </div>

      <div className="card">
        <div className="card-header">
          <h2 className="card-title">FEFO-Prioritized Batch Risk Queue ({batches.length})</h2>
          <span className="badge badge--warning">Simulated Data</span>
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">FEFO Rank</th>
                <th scope="col">Facility</th>
                <th scope="col">Medicine</th>
                <th scope="col">Batch #</th>
                <th scope="col">Expiry Date</th>
                <th scope="col">Days Left</th>
                <th scope="col">On Hand</th>
                <th scope="col">Value at Risk</th>
                <th scope="col">Proj. Wastage</th>
                <th scope="col">Category</th>
                <th scope="col">Recommended Action</th>
              </tr>
            </thead>
            <tbody>
              {batches.length === 0 ? (
                <tr>
                  <td colSpan={11} className="card-muted">
                    {loading ? "Analyzing batches..." : "No batches match the selected filters."}
                  </td>
                </tr>
              ) : (
                batches.map((b) => (
                  <tr key={b.batch_id} title={b.rule_explanation}>
                    <td className="mono">
                      {b.fefo_priority_rank === 0 ? "QUARANTINE" : `#${b.fefo_priority_rank}`}
                    </td>
                    <td>
                      <strong>{b.facility_code}</strong>
                    </td>
                    <td>{b.medicine_name}</td>
                    <td className="mono">{b.batch_number}</td>
                    <td className="mono">{b.expiry_date}</td>
                    <td className="mono">{b.days_until_expiry}d</td>
                    <td>
                      {b.quantity_on_hand} {b.medicine_unit}
                    </td>
                    <td className="mono">${b.stock_value_at_risk_usd.toFixed(2)}</td>
                    <td className="mono">
                      {b.projected_wastage_units} (${b.projected_wastage_value_usd.toFixed(2)})
                    </td>
                    <td>
                      <span className={EXPIRY_BADGE_MAP[b.expiry_category]}>
                        {b.expiry_category}
                      </span>
                    </td>
                    <td className="mono">{b.recommended_action}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
