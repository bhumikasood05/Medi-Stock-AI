/**
 * Pure response normalizers and state helpers for the Decision Center UI.
 */

export function normalizeRedistributionResponse(payload) {
  const items = Array.isArray(payload?.items) ? payload.items : [];
  return {
    total: typeof payload?.total === "number" ? payload.total : items.length,
    totalRecommendedUnits:
      typeof payload?.total_recommended_units === "number"
        ? payload.total_recommended_units
        : items.reduce((sum, item) => sum + (Number(item?.recommended_quantity) || 0), 0),
    items,
  };
}

export function normalizeProcurementResponse(payload) {
  const items = Array.isArray(payload?.items) ? payload.items : [];
  return {
    total: typeof payload?.total === "number" ? payload.total : items.length,
    totalRecommendedUnits:
      typeof payload?.total_recommended_units === "number"
        ? payload.total_recommended_units
        : items.reduce(
            (sum, item) => sum + (Number(item?.recommended_order_quantity) || 0),
            0
          ),
    totalEstimatedCostUsd:
      typeof payload?.total_estimated_cost_usd === "number"
        ? payload.total_estimated_cost_usd
        : items.reduce((sum, item) => sum + (Number(item?.estimated_cost_usd) || 0), 0),
    items,
  };
}

export function normalizeActionsResponse(payload) {
  const items = Array.isArray(payload?.items) ? payload.items : [];
  return {
    total: typeof payload?.total === "number" ? payload.total : items.length,
    items,
    approvedCount: items.filter((a) => a.status === "APPROVED").length,
    rejectedCount: items.filter((a) => a.status === "REJECTED").length,
  };
}

export function getSliceCountBadge(sliceState, total) {
  if (sliceState.loading) return "...";
  if (sliceState.error) return "!";
  return total;
}

export function isAbortError(err) {
  return Boolean(err && err.name === "AbortError");
}
