import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

export function ConsumptionTrendChart({ data, titleLabel }) {
  if (!data || data.length === 0) {
    return (
      <p className="card-muted">
        No historical consumption logs available for {titleLabel || "this selection"}.
      </p>
    );
  }

  return (
    <div
      className="chart-box"
      role="img"
      aria-label={`Line chart showing 30-day daily consumption and 7-day rolling average for ${titleLabel || "selected medicine"}`}
    >
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 20, left: 4, bottom: 8 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#d9e2ec" />
          <XAxis dataKey="date" tick={{ fontSize: 11 }} minTickGap={18} />
          <YAxis tick={{ fontSize: 12 }} />
          <Tooltip />
          <Legend />
          <Line
            type="monotone"
            dataKey="quantity_consumed"
            name="Daily Consumption"
            stroke="#486581"
            strokeWidth={1.8}
            dot={false}
          />
          <Line
            type="monotone"
            dataKey="rolling_7d_avg"
            name="7-Day Rolling Avg"
            stroke="#0b6e8c"
            strokeWidth={2.5}
            dot={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export function ActualVsPredictedChart({ data }) {
  if (!data || data.length === 0) {
    return (
      <p className="card-muted">
        Model evaluation test-set comparison is not available yet.
      </p>
    );
  }

  return (
    <div
      className="chart-box"
      role="img"
      aria-label="Line chart comparing actual vs ML predicted daily demand on the held-out test split"
    >
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 20, left: 4, bottom: 8 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#d9e2ec" />
          <XAxis dataKey="date" tick={{ fontSize: 11 }} />
          <YAxis tick={{ fontSize: 12 }} />
          <Tooltip />
          <Legend />
          <Line
            type="monotone"
            dataKey="actual_consumption"
            name="Actual (Test Set)"
            stroke="#102a43"
            strokeWidth={2.4}
          />
          <Line
            type="monotone"
            dataKey="predicted_consumption"
            name="ML Predicted (Test Set)"
            stroke="#0b6e8c"
            strokeDasharray="5 4"
            strokeWidth={2.4}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
