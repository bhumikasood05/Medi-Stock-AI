"""Leak-free chronological feature engineering for medicine demand forecasting."""

from typing import List

import numpy as np
import pandas as pd

FACILITY_TIER_MAP = {
    "RURAL_CLINIC": 0,
    "PHC": 1,
    "DISTRICT_HOSPITAL": 2,
}

FEATURE_COLUMNS: List[str] = [
    "lag_1",
    "lag_7",
    "rolling_mean_7",
    "rolling_mean_14",
    "rolling_mean_30",
    "rolling_std_7",
    "trend_ratio",
    "day_of_week",
    "is_weekend",
    "facility_tier_code",
    "patient_visits_lag_1",
]


def build_supervised_features(logs_df: pd.DataFrame) -> pd.DataFrame:
    """Create causal time-series features per (facility_id, medicine_id) pair.

    Every rolling statistic and lag uses `.shift(1)` so only observations strictly
    prior to `log_date` are ever used to predict `quantity_consumed` on `log_date`.
    """
    if logs_df.empty:
        return pd.DataFrame(columns=[*FEATURE_COLUMNS, "facility_id", "medicine_id", "log_date", "target"])

    df = logs_df.copy()
    df["log_date"] = pd.to_datetime(df["log_date"])
    df = df.sort_values(["facility_id", "medicine_id", "log_date"]).reset_index(drop=True)

    grouped = df.groupby(["facility_id", "medicine_id"], sort=False)

    shifted_qty = grouped["quantity_consumed"].shift(1)
    shifted_visits = grouped["patient_visits"].shift(1)

    df["lag_1"] = shifted_qty
    df["lag_7"] = grouped["quantity_consumed"].shift(7)
    df["rolling_mean_7"] = (
        shifted_qty.groupby([df["facility_id"], df["medicine_id"]])
        .transform(lambda s: s.rolling(window=7, min_periods=1).mean())
    )
    df["rolling_mean_14"] = (
        shifted_qty.groupby([df["facility_id"], df["medicine_id"]])
        .transform(lambda s: s.rolling(window=14, min_periods=1).mean())
    )
    df["rolling_mean_30"] = (
        shifted_qty.groupby([df["facility_id"], df["medicine_id"]])
        .transform(lambda s: s.rolling(window=30, min_periods=1).mean())
    )
    df["rolling_std_7"] = (
        shifted_qty.groupby([df["facility_id"], df["medicine_id"]])
        .transform(lambda s: s.rolling(window=7, min_periods=2).std())
        .fillna(0.0)
    )
    df["trend_ratio"] = df["rolling_mean_7"] / np.maximum(df["rolling_mean_30"], 0.1)
    df["day_of_week"] = df["log_date"].dt.dayofweek.astype(int)
    df["is_weekend"] = (df["day_of_week"] >= 5).astype(int)
    df["facility_tier_code"] = (
        df["facility_type"].map(FACILITY_TIER_MAP).fillna(1).astype(int)
    )
    df["patient_visits_lag_1"] = shifted_visits.fillna(0.0)
    df["target"] = df["quantity_consumed"].astype(float)

    # Require at least 7 prior days (lag_7 present) for clean supervised training rows.
    supervised = df.dropna(subset=["lag_7", "lag_1", "rolling_mean_7"]).copy()
    return supervised.reset_index(drop=True)


def build_next_day_feature_row(
    series_df: pd.DataFrame,
    facility_type: str,
    target_date: pd.Timestamp,
) -> pd.DataFrame:
    """Build a single feature vector to forecast demand on `target_date` from prior logs."""
    ordered = series_df.sort_values("log_date").reset_index(drop=True)
    qty = ordered["quantity_consumed"].astype(float).to_numpy()
    visits = ordered["patient_visits"].astype(float).to_numpy()

    lag_1 = float(qty[-1])
    lag_7 = float(qty[-7]) if len(qty) >= 7 else float(np.mean(qty))
    rolling_7 = float(np.mean(qty[-7:]))
    rolling_14 = float(np.mean(qty[-14:]))
    rolling_30 = float(np.mean(qty[-30:]))
    rolling_std_7 = float(np.std(qty[-7:], ddof=1)) if len(qty[-7:]) >= 2 else 0.0
    trend_ratio = rolling_7 / max(rolling_30, 0.1)
    dow = int(target_date.dayofweek)

    row = {
        "lag_1": lag_1,
        "lag_7": lag_7,
        "rolling_mean_7": rolling_7,
        "rolling_mean_14": rolling_14,
        "rolling_mean_30": rolling_30,
        "rolling_std_7": rolling_std_7,
        "trend_ratio": trend_ratio,
        "day_of_week": dow,
        "is_weekend": int(dow >= 5),
        "facility_tier_code": FACILITY_TIER_MAP.get(facility_type, 1),
        "patient_visits_lag_1": float(visits[-1]) if len(visits) > 0 else 0.0,
    }
    return pd.DataFrame([row], columns=FEATURE_COLUMNS)
