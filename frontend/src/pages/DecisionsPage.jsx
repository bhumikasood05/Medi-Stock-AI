import { useCallback, useEffect, useState } from "react";
import { Check, RefreshCw, X } from "lucide-react";

import {
  fetchDecisionActions,
  fetchFacilities,
  fetchMedicines,
  fetchProcurementRecommendations,
  fetchRedistributionRecommendations,
  submitDecisionAction,
} from "../api/client";
import StateBanner from "../components/common/StateBanner";
import {
  getSliceCountBadge,
  isAbortError,
  normalizeActionsResponse,
  normalizeProcurementResponse,
  normalizeRedistributionResponse,
} from "../utils/decisionHelpers";

const URGENCY_BADGE = {
  Critical: "badge badge--danger",
  High: "badge badge--warning",
  Medium: "badge badge--neutral",
  Low: "badge badge--success",
};

const DECISION_BADGE = {
  RECOMMENDED: "badge badge--neutral",
  APPROVED: "badge badge--success",
  REJECTED: "badge badge--danger",
};

export default function DecisionsPage({ initialTab = "redistribution" }) {
  const [activeTab, setActiveTab] = useState(initialTab);
  const [facilities, setFacilities] = useState([]);
  const [medicines, setMedicines] = useState([]);
  const [filterError, setFilterError] = useState("");

  const [redistState, setRedistState] = useState({
    data: null,
    loading: true,
    error: "",
  });
  const [procState, setProcState] = useState({
    data: null,
    loading: true,
    error: "",
  });
  const [actionsState, setActionsState] = useState({
    data: null,
    loading: true,
    error: "",
  });

  const [medicineFilter, setMedicineFilter] = useState("");
  const [facilityFilter, setFacilityFilter] = useState("");
  const [urgencyFilter, setUrgencyFilter] = useState("");
  const [selectedDetail, setSelectedDetail] = useState(null);

  const [submittingId, setSubmittingId] = useState("");
  const [actionError, setActionError] = useState("");
  const [actionNotice, setActionNotice] = useState("");

  useEffect(() => {
    setActiveTab(initialTab);
  }, [initialTab]);

  // Load reference dropdown lists independently once on mount.
  useEffect(() => {
    const controller = new AbortController();
    Promise.allSettled([
      fetchFacilities({ limit: 50, signal: controller.signal }),
      fetchMedicines({ limit: 50, signal: controller.signal }),
    ]).then(([facOutcome, medOutcome]) => {
      if (controller.signal.aborted) return;
      if (facOutcome.status === "fulfilled") {
        setFacilities(facOutcome.value.items || []);
      }
      if (medOutcome.status === "fulfilled") {
        setMedicines(medOutcome.value.items || []);
      }
      if (
        facOutcome.status === "rejected" &&
        !isAbortError(facOutcome.reason)
      ) {
        setFilterError(facOutcome.reason?.message || "Failed to load facilities.");
      } else if (
        medOutcome.status === "rejected" &&
        !isAbortError(medOutcome.reason)
      ) {
        setFilterError(medOutcome.reason?.message || "Failed to load medicines.");
      } else {
        setFilterError("");
      }
    });

    return () => controller.abort();
  }, []);

  const loadRedistribution = useCallback(
    async (signal) => {
      setRedistState((prev) => ({ ...prev, loading: true, error: "" }));
      try {
        const payload = await fetchRedistributionRecommendations({
          limit: 100,
          medicineId: medicineFilter,
          urgency: urgencyFilter,
          signal,
        });
        if (signal?.aborted) return;
        setRedistState({
          data: normalizeRedistributionResponse(payload),
          loading: false,
          error: "",
        });
      } catch (err) {
        if (isAbortError(err) || signal?.aborted) return;
        setRedistState((prev) => ({
          data: prev.data,
          loading: false,
          error: err.message || "Failed to load redistribution recommendations.",
        }));
      }
    },
    [medicineFilter, urgencyFilter]
  );

  const loadProcurement = useCallback(
    async (signal) => {
      setProcState((prev) => ({ ...prev, loading: true, error: "" }));
      try {
        const payload = await fetchProcurementRecommendations({
          limit: 100,
          facilityId: facilityFilter,
          medicineId: medicineFilter,
          urgency: urgencyFilter,
          signal,
        });
        if (signal?.aborted) return;
        setProcState({
          data: normalizeProcurementResponse(payload),
          loading: false,
          error: "",
        });
      } catch (err) {
        if (isAbortError(err) || signal?.aborted) return;
        setProcState((prev) => ({
          data: prev.data,
          loading: false,
          error: err.message || "Failed to load procurement recommendations.",
        }));
      }
    },
    [facilityFilter, medicineFilter, urgencyFilter]
  );

  const loadActions = useCallback(async (signal) => {
    setActionsState((prev) => ({ ...prev, loading: true, error: "" }));
    try {
      const payload = await fetchDecisionActions({ limit: 100, signal });
      if (signal?.aborted) return;
      setActionsState({
        data: normalizeActionsResponse(payload),
        loading: false,
        error: "",
      });
    } catch (err) {
      if (isAbortError(err) || signal?.aborted) return;
      setActionsState((prev) => ({
        data: prev.data,
        loading: false,
        error: err.message || "Failed to load logged decision audit trail.",
      }));
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadRedistribution(controller.signal);
    return () => controller.abort();
  }, [loadRedistribution]);

  useEffect(() => {
    const controller = new AbortController();
    loadProcurement(controller.signal);
    return () => controller.abort();
  }, [loadProcurement]);

  useEffect(() => {
    const controller = new AbortController();
    loadActions(controller.signal);
    return () => controller.abort();
  }, [loadActions]);

  const handleRefreshAll = () => {
    setActionError("");
    loadRedistribution();
    loadProcurement();
    loadActions();
  };

  const handleDecision = async (type, item, decision) => {
    const recId = item.recommendation_id;
    setSubmittingId(recId);
    setActionError("");
    setActionNotice("");

    const payload =
      type === "REDISTRIBUTION"
        ? {
            action_type: "REDISTRIBUTION",
            decision,
            source_facility_id: item.source_facility_id,
            target_facility_id: item.destination_facility_id,
            medicine_id: item.medicine_id,
            quantity: item.recommended_quantity,
            batch_id: item.batch_id,
            rationale: item.reason,
          }
        : {
            action_type: "PROCUREMENT",
            decision,
            target_facility_id: item.facility_id,
            medicine_id: item.medicine_id,
            quantity: item.recommended_order_quantity,
            rationale: item.reason,
          };

    try {
      const logged = await submitDecisionAction(payload);
      setActionNotice(
        `Decision #${logged.id} (${logged.action_type} — ${logged.status}) recorded in action_logs. Inventory quantities were not automatically modified.`
      );
      await Promise.allSettled([
        loadRedistribution(),
        loadProcurement(),
        loadActions(),
      ]);
    } catch (err) {
      setActionError(err.message || "Failed to record decision.");
    } finally {
      setSubmittingId("");
    }
  };

  const redistItems = redistState.data?.items || [];
  const procItems = procState.data?.items || [];
  const actionItems = actionsState.data?.items || [];

  const anyLoading =
    redistState.loading || procState.loading || actionsState.loading;

  return (
    <>
      <StateBanner
        variant="warning"
        title="Decision Support Only (Simulated Data)"
        message="Recommendations below are generated from simulated inventory and ML demand forecasts. Approving or rejecting logs your decision in action_logs for review only—it does not modify inventory or execute physical transfers/orders."
      />

      {filterError && (
        <StateBanner variant="warning" title="Filter Metadata" message={filterError} />
      )}
      {actionError && (
        <StateBanner variant="danger" title="Action Error" message={actionError} />
      )}
      {actionNotice && (
        <StateBanner variant="info" title="Decision Logged" message={actionNotice} />
      )}

      <div className="card-grid">
        <div className="card">
          <div className="card-header">
            <span className="card-title">FEFO Redistribution Plans</span>
            <span className="badge badge--neutral">Recommended</span>
          </div>
          <div className="kpi-value">
            {redistState.loading && !redistState.data
              ? "Loading..."
              : redistState.error && !redistState.data
                ? "Error"
                : redistState.data?.total ?? 0}
          </div>
          <p className="card-muted">
            {redistState.loading && !redistState.data
              ? "Computing cold-chain & FEFO transfer matches..."
              : `${redistState.data?.totalRecommendedUnits ?? 0} total units across cold-chain & shelf-life safe pairs.`}
          </p>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Procurement Priorities</span>
            <span className="badge badge--warning">Below Reorder Point</span>
          </div>
          <div className="kpi-value">
            {procState.loading && !procState.data
              ? "Loading..."
              : procState.error && !procState.data
                ? "Error"
                : procState.data?.total ?? 0}
          </div>
          <p className="card-muted">
            {procState.loading && !procState.data
              ? "Computing lead-time & safety-stock needs..."
              : `${procState.data?.totalRecommendedUnits ?? 0} units (~$${(
                  procState.data?.totalEstimatedCostUsd ?? 0
                ).toFixed(2)} simulated).`}
          </p>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Logged Human Decisions</span>
            <span className="badge badge--success">Audit Log</span>
          </div>
          <div className="kpi-value">
            {actionsState.loading && !actionsState.data
              ? "Loading..."
              : actionsState.error && !actionsState.data
                ? "Error"
                : `${actionsState.data?.approvedCount ?? 0} Approved / ${actionsState.data?.rejectedCount ?? 0} Rejected`}
          </div>
          <p className="card-muted">Persisted in PostgreSQL action_logs table.</p>
        </div>
      </div>

      <div className="card">
        <div className="card-header toolbar">
          <div className="tab-bar" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "redistribution"}
              className={`tab-btn ${activeTab === "redistribution" ? "active" : ""}`}
              onClick={() => {
                setActiveTab("redistribution");
                setSelectedDetail(null);
              }}
            >
              Redistribution (
              {getSliceCountBadge(redistState, redistState.data?.total ?? 0)})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "procurement"}
              className={`tab-btn ${activeTab === "procurement" ? "active" : ""}`}
              onClick={() => {
                setActiveTab("procurement");
                setSelectedDetail(null);
              }}
            >
              Procurement (
              {getSliceCountBadge(procState, procState.data?.total ?? 0)})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "audit"}
              className={`tab-btn ${activeTab === "audit" ? "active" : ""}`}
              onClick={() => {
                setActiveTab("audit");
                setSelectedDetail(null);
              }}
            >
              Decision Audit Log (
              {getSliceCountBadge(actionsState, actionsState.data?.total ?? 0)})
            </button>
          </div>

          <div className="toolbar">
            {activeTab === "procurement" && (
              <select
                className="select-input"
                value={facilityFilter}
                onChange={(e) => setFacilityFilter(e.target.value)}
                aria-label="Filter by facility"
              >
                <option value="">All Facilities</option>
                {facilities.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.code} — {f.name}
                  </option>
                ))}
              </select>
            )}

            {activeTab !== "audit" && (
              <>
                <select
                  className="select-input"
                  value={medicineFilter}
                  onChange={(e) => setMedicineFilter(e.target.value)}
                  aria-label="Filter by medicine"
                >
                  <option value="">All Medicines</option>
                  {medicines.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name}
                    </option>
                  ))}
                </select>

                <select
                  className="select-input"
                  value={urgencyFilter}
                  onChange={(e) => setUrgencyFilter(e.target.value)}
                  aria-label="Filter by urgency"
                >
                  <option value="">All Urgencies</option>
                  <option value="Critical">Critical</option>
                  <option value="High">High</option>
                  <option value="Medium">Medium</option>
                </select>
              </>
            )}

            <button
              className="btn"
              type="button"
              onClick={handleRefreshAll}
              disabled={anyLoading}
            >
              <RefreshCw size={14} />
              <span>{anyLoading ? "Refreshing..." : "Refresh"}</span>
            </button>
          </div>
        </div>
      </div>

      {selectedDetail && (
        <div className="card explanation-box">
          <div className="card-header">
            <h3 className="card-title">{selectedDetail.title}</h3>
            <span className={DECISION_BADGE[selectedDetail.status]}>
              {selectedDetail.status}
              {selectedDetail.actionId ? ` (#${selectedDetail.actionId})` : ""}
            </span>
          </div>
          <p
            className="card-muted"
            style={{ color: "var(--color-text-primary)", fontWeight: 500 }}
          >
            {selectedDetail.reason}
          </p>
          <ul className="explanation-list">
            {selectedDetail.breakdown.map((line, idx) => (
              <li key={idx}>{line}</li>
            ))}
          </ul>
        </div>
      )}

      {activeTab === "redistribution" && (
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">
              FEFO-Aware Redistribution Recommendations
            </h3>
            <span className="card-muted">
              Click any row to inspect calculation breakdown
            </span>
          </div>

          {redistState.error && (
            <StateBanner
              variant="danger"
              title="Redistribution Load Error"
              message={redistState.error}
            />
          )}

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Source -&gt; Destination</th>
                  <th scope="col">Medicine</th>
                  <th scope="col">FEFO Batch (Expiry)</th>
                  <th scope="col">Qty</th>
                  <th scope="col">Runway Impact</th>
                  <th scope="col">Distance / Transit</th>
                  <th scope="col">Urgency</th>
                  <th scope="col">Decision Status</th>
                  <th scope="col">Review Action</th>
                </tr>
              </thead>
              <tbody>
                {redistState.loading && redistItems.length === 0 ? (
                  <tr>
                    <td colSpan={9} className="card-muted">
                      Evaluating FEFO transfer options...
                    </td>
                  </tr>
                ) : redistState.error && redistItems.length === 0 ? (
                  <tr>
                    <td colSpan={9} className="card-muted">
                      Unable to load redistribution recommendations. Click Refresh to retry.
                    </td>
                  </tr>
                ) : redistItems.length === 0 ? (
                  <tr>
                    <td colSpan={9} className="card-muted">
                      No eligible redistribution transfers match the current filters.
                    </td>
                  </tr>
                ) : (
                  redistItems.map((item) => {
                    const selectRedist = () =>
                      setSelectedDetail({
                        id: item.recommendation_id,
                        title: `Transfer Plan: ${item.source_facility_code} → ${item.destination_facility_code} (${item.medicine_name})`,
                        reason: item.reason,
                        breakdown: item.calculation_breakdown,
                        status: item.decision_status,
                        actionId: item.logged_action_id,
                      });
                    return (
                    <tr
                      key={item.recommendation_id}
                      tabIndex={0}
                      aria-label={`Inspect transfer ${item.source_facility_code} to ${item.destination_facility_code} for ${item.medicine_name}`}
                      className={`clickable-row ${
                        selectedDetail?.id === item.recommendation_id
                          ? "is-selected"
                          : ""
                      }`}
                      onClick={selectRedist}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          selectRedist();
                        }
                      }}
                    >
                      <td>
                        <strong>{item.source_facility_code}</strong> →{" "}
                        <strong>{item.destination_facility_code}</strong>
                      </td>
                      <td>{item.medicine_name}</td>
                      <td className="mono">
                        {item.batch_number} ({item.days_until_expiry}d)
                      </td>
                      <td className="mono">
                        {item.recommended_quantity} {item.medicine_unit}
                      </td>
                      <td className="mono">
                        {item.recipient_days_remaining_before ?? 0}d →{" "}
                        {item.recipient_days_remaining_after}d
                      </td>
                      <td className="mono">
                        {item.distance_km} km ({item.estimated_transit_days}d)
                      </td>
                      <td>
                        <span className={URGENCY_BADGE[item.urgency]}>
                          {item.urgency}
                        </span>
                      </td>
                      <td>
                        <span className={DECISION_BADGE[item.decision_status]}>
                          {item.decision_status}
                          {item.logged_action_id ? ` #${item.logged_action_id}` : ""}
                        </span>
                      </td>
                      <td onClick={(e) => e.stopPropagation()}>
                        <div className="action-btn-group">
                          <button
                            type="button"
                            className="btn btn--approve"
                            disabled={
                              submittingId === item.recommendation_id ||
                              item.decision_status === "APPROVED"
                            }
                            onClick={() =>
                              handleDecision("REDISTRIBUTION", item, "APPROVED")
                            }
                          >
                            <Check size={13} />
                            <span>Approve</span>
                          </button>
                          <button
                            type="button"
                            className="btn btn--reject"
                            disabled={
                              submittingId === item.recommendation_id ||
                              item.decision_status === "REJECTED"
                            }
                            onClick={() =>
                              handleDecision("REDISTRIBUTION", item, "REJECTED")
                            }
                          >
                            <X size={13} />
                            <span>Reject</span>
                          </button>
                        </div>
                      </td>
                    </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {activeTab === "procurement" && (
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">Intelligent Procurement Priorities</h3>
            <span className="card-muted">
              Click any row to inspect safety stock &amp; order math
            </span>
          </div>

          {procState.error && (
            <StateBanner
              variant="danger"
              title="Procurement Load Error"
              message={procState.error}
            />
          )}

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Facility</th>
                  <th scope="col">Medicine</th>
                  <th scope="col">Usable / Reorder Pt</th>
                  <th scope="col">Supplier (Lead Time)</th>
                  <th scope="col">Order Qty</th>
                  <th scope="col">Est. Cost</th>
                  <th scope="col">Order By</th>
                  <th scope="col">Urgency</th>
                  <th scope="col">Status</th>
                  <th scope="col">Review Action</th>
                </tr>
              </thead>
              <tbody>
                {procState.loading && procItems.length === 0 ? (
                  <tr>
                    <td colSpan={10} className="card-muted">
                      Calculating procurement needs...
                    </td>
                  </tr>
                ) : procState.error && procItems.length === 0 ? (
                  <tr>
                    <td colSpan={10} className="card-muted">
                      Unable to load procurement recommendations. Click Refresh to retry.
                    </td>
                  </tr>
                ) : procItems.length === 0 ? (
                  <tr>
                    <td colSpan={10} className="card-muted">
                      No procurement recommendations needed for current filters.
                    </td>
                  </tr>
                ) : (
                  procItems.map((item) => {
                    const selectProc = () =>
                      setSelectedDetail({
                        id: item.recommendation_id,
                        title: `Procurement Plan: ${item.facility_code} — ${item.medicine_name}`,
                        reason: item.reason,
                        breakdown: item.calculation_breakdown,
                        status: item.decision_status,
                        actionId: item.logged_action_id,
                      });
                    return (
                    <tr
                      key={item.recommendation_id}
                      tabIndex={0}
                      aria-label={`Inspect procurement for ${item.facility_code} ${item.medicine_name}`}
                      className={`clickable-row ${
                        selectedDetail?.id === item.recommendation_id
                          ? "is-selected"
                          : ""
                      }`}
                      onClick={selectProc}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          selectProc();
                        }
                      }}
                    >
                      <td>
                        <strong>{item.facility_code}</strong>
                      </td>
                      <td>{item.medicine_name}</td>
                      <td className="mono">
                        {item.usable_stock} / {item.reorder_point_units}
                      </td>
                      <td>
                        {item.supplier_name.replace(" (Simulated)", "")} (
                        {item.lead_time_days}d)
                      </td>
                      <td className="mono">
                        <strong>
                          {item.recommended_order_quantity} {item.medicine_unit}
                        </strong>
                      </td>
                      <td className="mono">
                        ${(Number(item.estimated_cost_usd) || 0).toFixed(2)}
                      </td>
                      <td className="mono">{item.order_by_date || "N/A"}</td>
                      <td>
                        <span className={URGENCY_BADGE[item.urgency]}>
                          {item.urgency}
                        </span>
                      </td>
                      <td>
                        <span className={DECISION_BADGE[item.decision_status]}>
                          {item.decision_status}
                          {item.logged_action_id ? ` #${item.logged_action_id}` : ""}
                        </span>
                      </td>
                      <td onClick={(e) => e.stopPropagation()}>
                        <div className="action-btn-group">
                          <button
                            type="button"
                            className="btn btn--approve"
                            disabled={
                              submittingId === item.recommendation_id ||
                              item.decision_status === "APPROVED"
                            }
                            onClick={() =>
                              handleDecision("PROCUREMENT", item, "APPROVED")
                            }
                          >
                            <Check size={13} />
                            <span>Approve</span>
                          </button>
                          <button
                            type="button"
                            className="btn btn--reject"
                            disabled={
                              submittingId === item.recommendation_id ||
                              item.decision_status === "REJECTED"
                            }
                            onClick={() =>
                              handleDecision("PROCUREMENT", item, "REJECTED")
                            }
                          >
                            <X size={13} />
                            <span>Reject</span>
                          </button>
                        </div>
                      </td>
                    </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {activeTab === "audit" && (
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">
              Logged Decisions Audit Trail (action_logs)
            </h3>
            <span className="badge badge--warning">
              Simulated — No Stock Auto-Modified
            </span>
          </div>

          {actionsState.error && (
            <StateBanner
              variant="danger"
              title="Audit Log Load Error"
              message={actionsState.error}
            />
          )}

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">ID</th>
                  <th scope="col">Type</th>
                  <th scope="col">Source -&gt; Target</th>
                  <th scope="col">Medicine</th>
                  <th scope="col">Quantity</th>
                  <th scope="col">Status</th>
                  <th scope="col">Rationale</th>
                </tr>
              </thead>
              <tbody>
                {actionsState.loading && actionItems.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="card-muted">
                      Loading logged decisions...
                    </td>
                  </tr>
                ) : actionsState.error && actionItems.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="card-muted">
                      Unable to load decision audit log. Click Refresh to retry.
                    </td>
                  </tr>
                ) : actionItems.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="card-muted">
                      No decisions logged yet. Approve or reject a recommendation to record an audit entry.
                    </td>
                  </tr>
                ) : (
                  actionItems.map((act) => (
                    <tr key={act.id}>
                      <td className="mono">#{act.id}</td>
                      <td className="mono">{act.action_type}</td>
                      <td>
                        {act.source_facility_code
                          ? `${act.source_facility_code} → ${act.target_facility_code}`
                          : act.target_facility_code}
                      </td>
                      <td>{act.medicine_name}</td>
                      <td className="mono">
                        {act.quantity} {act.medicine_unit}
                      </td>
                      <td>
                        <span className={DECISION_BADGE[act.status]}>
                          {act.status}
                        </span>
                      </td>
                      <td style={{ whiteSpace: "normal", minWidth: "260px" }}>
                        {act.rationale}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}
