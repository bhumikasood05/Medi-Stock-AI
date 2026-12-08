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

const RISK_COLOR = {
  Critical: "#b91c1c",
  High: "#d97706",
  Medium: "#0b6e8c",
  Low: "#16794f",
};

export default function StockoutRunwayChart({ predictions }) {
  const chartData = (predictions || [])
    .filter((item) => item.estimated_days_remaining !== null)
    .slice(0, 10)
    .map((item) => ({
      label: `${item.facility_code} · ${item.medicine_sku.replace("MED-", "")}`,
      days: item.estimated_days_remaining,
      risk: item.risk_level,
      medicine: item.medicine_name,
    }));

  if (chartData.length === 0) {
    return (
      <p className="card-muted">
        No finite stockout runway data available for the current filters.
      </p>
    );
  }

  return (
    <div
      className="chart-box"
      role="img"
      aria-label="Horizontal bar chart showing shortest estimated stockout runway in days for top facility-medicine pairs"
    >
      <ResponsiveContainer width="100%" height="100%">
        <BarChart
          data={chartData}
          layout="vertical"
          margin={{ top: 8, right: 20, left: 20, bottom: 8 }}
        >
          <CartesianGrid strokeDasharray="3 3" stroke="#d9e2ec" />
          <XAxis type="number" unit="d" tick={{ fontSize: 12 }} />
          <YAxis
            type="category"
            dataKey="label"
            width={130}
            tick={{ fontSize: 11 }}
          />
          <Tooltip
            formatter={(value) => [`${value} days`, "Est. Stock Runway"]}
          />
          <Bar dataKey="days" radius={[0, 4, 4, 0]}>
            {chartData.map((entry, idx) => (
              <Cell
                key={idx}
                fill={RISK_COLOR[entry.risk] || "#0b6e8c"}
              />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
