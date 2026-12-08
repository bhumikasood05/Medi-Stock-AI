import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

const CATEGORY_COLORS = {
  EXPIRED: "#b91c1c",
  CRITICAL_EXPIRY: "#d97706",
  NEAR_EXPIRY: "#0b6e8c",
  SAFE: "#16794f",
};

const CATEGORY_LABELS = {
  EXPIRED: "Expired",
  CRITICAL_EXPIRY: "Critical Window",
  NEAR_EXPIRY: "Near Expiry",
  SAFE: "Safe",
};

export default function ExpiryHorizonChart({ buckets }) {
  const data = (buckets || []).map((bucket) => ({
    name: CATEGORY_LABELS[bucket.category] || bucket.category,
    category: bucket.category,
    stockValueUsd: bucket.stock_value_usd,
    wastageValueUsd: bucket.projected_wastage_value_usd,
    units: bucket.total_units,
    batches: bucket.batch_count,
  }));

  if (data.length === 0) {
    return <p className="card-muted">No batch expiry summary available.</p>;
  }

  return (
    <div
      className="chart-box"
      role="img"
      aria-label="Bar chart comparing stock value at risk and projected expiry wastage across expiry horizon windows"
    >
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 20, left: 4, bottom: 8 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#d9e2ec" />
          <XAxis dataKey="name" tick={{ fontSize: 12 }} />
          <YAxis tick={{ fontSize: 12 }} unit="$" />
          <Tooltip
            formatter={(val, name) => [
              `$${Number(val).toFixed(2)}`,
              name === "stockValueUsd" ? "Batch Value" : "Projected Wastage Value",
            ]}
          />
          <Bar dataKey="stockValueUsd" name="Batch Value" radius={[4, 4, 0, 0]}>
            {data.map((entry, idx) => (
              <Cell
                key={idx}
                fill={CATEGORY_COLORS[entry.category] || "#0b6e8c"}
              />
            ))}
          </Bar>
          <Bar
            dataKey="wastageValueUsd"
            name="Projected Wastage Value"
            fill="#9fb3c8"
            radius={[4, 4, 0, 0]}
          />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
