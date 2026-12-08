const API_BASE_URL =
  import.meta.env?.VITE_API_BASE_URL ||
  (import.meta.env?.PROD ? "/api/v1" : "http://localhost:8000/api/v1");

const DEFAULT_TIMEOUT_MS = 20000;

/**
 * Centralized API request wrapper with timeout, cancellation, and error parsing.
 */
export async function apiRequest(path, options = {}) {
  const {
    timeoutMs = DEFAULT_TIMEOUT_MS,
    signal: externalSignal,
    headers: customHeaders,
    ...restOptions
  } = options;

  const url = `${API_BASE_URL}${path}`;
  const controller = new AbortController();
  let timedOut = false;

  const onExternalAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) {
      controller.abort();
    } else {
      externalSignal.addEventListener("abort", onExternalAbort, { once: true });
    }
  }

  const timerId = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  let response;
  try {
    response = await fetch(url, {
      headers: {
        "Content-Type": "application/json",
        ...(customHeaders || {}),
      },
      signal: controller.signal,
      ...restOptions,
    });
  } catch (err) {
    if (timedOut) {
      throw new Error(
        `Request timed out after ${Math.round(timeoutMs / 1000)}s (${path}).`
      );
    }
    throw err;
  } finally {
    clearTimeout(timerId);
    if (externalSignal) {
      externalSignal.removeEventListener("abort", onExternalAbort);
    }
  }

  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`;
    try {
      const errorBody = await response.json();
      detail = errorBody.detail || errorBody.error || detail;
    } catch {
      // Ignore non-JSON error payloads and fall back to status text.
    }
    throw new Error(detail);
  }

  return response.json();
}

export function fetchHealth(options = {}) {
  return apiRequest("/health", options);
}

export function fetchSystemMetadata(options = {}) {
  return apiRequest("/system/metadata", options);
}

export function fetchFacilities({ skip = 0, limit = 50, signal } = {}) {
  return apiRequest(`/facilities?skip=${skip}&limit=${limit}`, { signal });
}

export function fetchSuppliers({ skip = 0, limit = 50, signal } = {}) {
  return apiRequest(`/suppliers?skip=${skip}&limit=${limit}`, { signal });
}

export function fetchMedicines({ skip = 0, limit = 50, signal } = {}) {
  return apiRequest(`/medicines?skip=${skip}&limit=${limit}`, { signal });
}

export function fetchBatches({ skip = 0, limit = 50, facilityId = "", signal } = {}) {
  const params = new URLSearchParams({
    skip: String(skip),
    limit: String(limit),
  });
  if (facilityId) {
    params.set("facility_id", String(facilityId));
  }
  return apiRequest(`/inventory/batches?${params.toString()}`, { signal });
}

export function seedSimulatedDataset() {
  return apiRequest("/inventory/seed", { method: "POST" });
}

export function fetchStockoutPredictions({
  skip = 0,
  limit = 100,
  facilityId = "",
  medicineId = "",
  riskLevel = "",
  signal,
} = {}) {
  const params = new URLSearchParams({
    skip: String(skip),
    limit: String(limit),
  });
  if (facilityId) params.set("facility_id", String(facilityId));
  if (medicineId) params.set("medicine_id", String(medicineId));
  if (riskLevel) params.set("risk_level", String(riskLevel));
  return apiRequest(`/predictions/stockout?${params.toString()}`, { signal });
}

export function fetchFacilityRisk(facilityId, medicineId = "", signal) {
  const params = new URLSearchParams();
  if (medicineId) params.set("medicine_id", String(medicineId));
  const query = params.toString();
  return apiRequest(
    `/predictions/facilities/${facilityId}${query ? `?${query}` : ""}`,
    { signal }
  );
}

export function fetchMedicineRisk(medicineId, signal) {
  return apiRequest(`/predictions/medicines/${medicineId}`, { signal });
}

export function fetchModelEvaluation(signal) {
  return apiRequest("/predictions/model-evaluation", { signal });
}

export function fetchExpirySummary({
  criticalDays = 30,
  warningDays = 90,
  facilityId = "",
  medicineId = "",
  signal,
} = {}) {
  const params = new URLSearchParams({
    critical_days: String(criticalDays),
    warning_days: String(warningDays),
  });
  if (facilityId) params.set("facility_id", String(facilityId));
  if (medicineId) params.set("medicine_id", String(medicineId));
  return apiRequest(`/expiry/summary?${params.toString()}`, { signal });
}

export function fetchExpiryBatches({
  skip = 0,
  limit = 100,
  criticalDays = 30,
  warningDays = 90,
  facilityId = "",
  medicineId = "",
  expiryCategory = "",
  signal,
} = {}) {
  const params = new URLSearchParams({
    skip: String(skip),
    limit: String(limit),
    critical_days: String(criticalDays),
    warning_days: String(warningDays),
  });
  if (facilityId) params.set("facility_id", String(facilityId));
  if (medicineId) params.set("medicine_id", String(medicineId));
  if (expiryCategory) params.set("expiry_category", String(expiryCategory));
  return apiRequest(`/expiry/batches?${params.toString()}`, { signal });
}

export function fetchRedistributionRecommendations({
  skip = 0,
  limit = 100,
  medicineId = "",
  urgency = "",
  safetyStockDays = 14,
  signal,
} = {}) {
  const params = new URLSearchParams({
    skip: String(skip),
    limit: String(limit),
    safety_stock_days: String(safetyStockDays),
  });
  if (medicineId) params.set("medicine_id", String(medicineId));
  if (urgency) params.set("urgency", String(urgency));
  return apiRequest(`/decisions/redistribution?${params.toString()}`, { signal });
}

export function fetchProcurementRecommendations({
  skip = 0,
  limit = 100,
  facilityId = "",
  medicineId = "",
  urgency = "",
  targetCoverageDays = 30,
  signal,
} = {}) {
  const params = new URLSearchParams({
    skip: String(skip),
    limit: String(limit),
    target_coverage_days: String(targetCoverageDays),
  });
  if (facilityId) params.set("facility_id", String(facilityId));
  if (medicineId) params.set("medicine_id", String(medicineId));
  if (urgency) params.set("urgency", String(urgency));
  return apiRequest(`/decisions/procurement?${params.toString()}`, { signal });
}

export function fetchDecisionActions({ skip = 0, limit = 100, signal } = {}) {
  return apiRequest(`/decisions/actions?skip=${skip}&limit=${limit}`, { signal });
}

export function submitDecisionAction(payload) {
  return apiRequest("/decisions/actions", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchCopilotStatus({ signal } = {}) {
  return apiRequest("/copilot/status", { signal });
}

export function askCopilot({
  question,
  history = [],
  facilityId = "",
  medicineId = "",
  signal,
} = {}) {
  const body = {
    question,
    history,
  };
  if (facilityId) body.facility_id = Number(facilityId);
  if (medicineId) body.medicine_id = Number(medicineId);

  return apiRequest("/copilot/ask", {
    method: "POST",
    body: JSON.stringify(body),
    signal,
    timeoutMs: 25000,
  });
}
