"""Training, chronological evaluation, and inference for medicine demand forecasting."""

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.ml.feature_engineering import (
    FEATURE_COLUMNS,
    build_next_day_feature_row,
    build_supervised_features,
)

ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"
MODEL_PATH = ARTIFACTS_DIR / "stockout_model.joblib"
METRICS_PATH = ARTIFACTS_DIR / "evaluation_metrics.json"

_MODEL_CACHE: Dict[str, Any] = {"mtime_ns": None, "bundle": None}
_EVAL_CACHE: Dict[str, Any] = {"mtime_ns": None, "report": None}


def _compute_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> Dict[str, float]:
    """Compute regression metrics cleanly with zero-safe MAPE."""
    mae = float(mean_absolute_error(y_true, y_pred))
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    r2 = float(r2_score(y_true, y_pred)) if len(y_true) > 1 else 0.0
    non_zero = y_true > 0
    mape = (
        float(np.mean(np.abs((y_true[non_zero] - y_pred[non_zero]) / y_true[non_zero])) * 100.0)
        if np.any(non_zero)
        else 0.0
    )
    return {
        "mae": round(mae, 3),
        "rmse": round(rmse, 3),
        "r2": round(r2, 4),
        "mape_pct": round(mape, 2),
    }


def train_and_evaluate_models(
    logs_df: pd.DataFrame,
    save_artifacts: bool = True,
) -> Tuple[Any, Dict[str, Any]]:
    """Train baseline + Scikit-learn models using strict chronological splitting.

    Splits unique dates chronologically into:
    - 70% Train
    - 15% Validation (model selection)
    - 15% Test (unbiased final evaluation)
    """
    supervised = build_supervised_features(logs_df)
    if len(supervised) < 30:
        raise ValueError(
            f"Insufficient historical rows ({len(supervised)}) to run chronological train/val/test split."
        )

    unique_dates = np.sort(supervised["log_date"].unique())
    n_dates = len(unique_dates)
    train_end_idx = max(1, int(n_dates * 0.70))
    val_end_idx = max(train_end_idx + 1, int(n_dates * 0.85))
    if val_end_idx >= n_dates:
        val_end_idx = n_dates - 1

    train_dates = set(unique_dates[:train_end_idx])
    val_dates = set(unique_dates[train_end_idx:val_end_idx])
    test_dates = set(unique_dates[val_end_idx:])

    train_df = supervised[supervised["log_date"].isin(train_dates)].copy()
    val_df = supervised[supervised["log_date"].isin(val_dates)].copy()
    test_df = supervised[supervised["log_date"].isin(test_dates)].copy()

    X_train, y_train = train_df[FEATURE_COLUMNS], train_df["target"].to_numpy()
    X_val, y_val = val_df[FEATURE_COLUMNS], val_df["target"].to_numpy()
    X_test, y_test = test_df[FEATURE_COLUMNS], test_df["target"].to_numpy()

    # 1. Baseline: 7-day trailing moving average (no ML weights)
    baseline_val_pred = np.clip(val_df["rolling_mean_7"].to_numpy(), 0.0, None)
    baseline_test_pred = np.clip(test_df["rolling_mean_7"].to_numpy(), 0.0, None)

    model_results: List[Dict[str, Any]] = [
        {
            "model_name": "Baseline_7DayMovingAvg",
            "model_type": "heuristic_baseline",
            "validation_metrics": _compute_metrics(y_val, baseline_val_pred),
            "test_metrics": _compute_metrics(y_test, baseline_test_pred),
        }
    ]

    # 2. Candidate Scikit-learn models
    candidates = {
        "RidgeRegression": Pipeline(
            [
                ("scaler", StandardScaler()),
                ("regressor", Ridge(alpha=1.0, random_state=42)),
            ]
        ),
        "RandomForestRegressor": RandomForestRegressor(
            n_estimators=80,
            max_depth=8,
            min_samples_leaf=4,
            random_state=42,
            n_jobs=1,
        ),
        "GradientBoostingRegressor": GradientBoostingRegressor(
            n_estimators=100,
            max_depth=4,
            learning_rate=0.08,
            random_state=42,
        ),
    }

    best_name = "Baseline_7DayMovingAvg"
    best_model: Any = None
    best_val_mae = model_results[0]["validation_metrics"]["mae"]
    best_test_preds = baseline_test_pred

    for name, estimator in candidates.items():
        estimator.fit(X_train, y_train)
        val_pred = np.clip(estimator.predict(X_val), 0.0, None)
        test_pred = np.clip(estimator.predict(X_test), 0.0, None)
        val_metrics = _compute_metrics(y_val, val_pred)
        test_metrics = _compute_metrics(y_test, test_pred)

        model_results.append(
            {
                "model_name": name,
                "model_type": "scikit_learn",
                "validation_metrics": val_metrics,
                "test_metrics": test_metrics,
            }
        )

        if val_metrics["mae"] < best_val_mae:
            best_val_mae = val_metrics["mae"]
            best_name = name
            best_model = estimator
            best_test_preds = test_pred

    # Build daily aggregated + sample test predictions for Actual vs Predicted UI chart
    test_eval_df = test_df[["facility_id", "medicine_id", "log_date", "target"]].copy()
    test_eval_df["predicted"] = np.round(best_test_preds, 2)
    daily_agg = (
        test_eval_df.groupby("log_date", as_index=False)
        .agg(actual_total=("target", "sum"), predicted_total=("predicted", "sum"))
        .sort_values("log_date")
    )
    actual_vs_predicted = [
        {
            "date": row["log_date"].strftime("%Y-%m-%d"),
            "actual_consumption": round(float(row["actual_total"]), 2),
            "predicted_consumption": round(float(row["predicted_total"]), 2),
        }
        for _, row in daily_agg.iterrows()
    ]

    # Refit selected sklearn model on Train + Val before saving? No—keep Train-fitted or
    # document exact fit scope! Keeping Train-only or refitting on Train+Val should match
    # reported Test metrics cleanly; we save the exact Train-fitted estimator evaluated on Test
    # so reported metrics correspond 1:1 to the saved artifact.
    evaluation_report: Dict[str, Any] = {
        "trained_at_utc": datetime.now(timezone.utc).isoformat(),
        "is_simulated": True,
        "clinically_validated": False,
        "selected_model": best_name,
        "selection_criterion": "Lowest Validation MAE across chronological split",
        "feature_columns": FEATURE_COLUMNS,
        "split_summary": {
            "total_supervised_rows": int(len(supervised)),
            "train_rows": int(len(train_df)),
            "validation_rows": int(len(val_df)),
            "test_rows": int(len(test_df)),
            "train_date_range": [
                pd.Timestamp(min(train_dates)).strftime("%Y-%m-%d"),
                pd.Timestamp(max(train_dates)).strftime("%Y-%m-%d"),
            ],
            "validation_date_range": [
                pd.Timestamp(min(val_dates)).strftime("%Y-%m-%d"),
                pd.Timestamp(max(val_dates)).strftime("%Y-%m-%d"),
            ],
            "test_date_range": [
                pd.Timestamp(min(test_dates)).strftime("%Y-%m-%d"),
                pd.Timestamp(max(test_dates)).strftime("%Y-%m-%d"),
            ],
        },
        "models_compared": model_results,
        "test_daily_actual_vs_predicted": actual_vs_predicted,
    }

    if save_artifacts and best_model is not None:
        ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {"model_name": best_name, "estimator": best_model, "features": FEATURE_COLUMNS},
            MODEL_PATH,
        )
        METRICS_PATH.write_text(json.dumps(evaluation_report, indent=2), encoding="utf-8")

    return best_model, evaluation_report


def load_saved_model() -> Dict[str, Any] | None:
    """Load and cache the Scikit-learn model bundle, invalidating on file mtime change."""
    if not MODEL_PATH.exists():
        _MODEL_CACHE["mtime_ns"] = None
        _MODEL_CACHE["bundle"] = None
        return None
    mtime_ns = MODEL_PATH.stat().st_mtime_ns
    if _MODEL_CACHE["mtime_ns"] == mtime_ns and _MODEL_CACHE["bundle"] is not None:
        return _MODEL_CACHE["bundle"]

    bundle = joblib.load(MODEL_PATH)
    estimator = bundle.get("estimator")
    if hasattr(estimator, "n_jobs"):
        estimator.n_jobs = 1
    _MODEL_CACHE["mtime_ns"] = mtime_ns
    _MODEL_CACHE["bundle"] = bundle
    return bundle


def load_saved_evaluation() -> Dict[str, Any] | None:
    """Load and cache chronological evaluation metrics JSON, invalidating on mtime change."""
    if not METRICS_PATH.exists():
        _EVAL_CACHE["mtime_ns"] = None
        _EVAL_CACHE["report"] = None
        return None
    mtime_ns = METRICS_PATH.stat().st_mtime_ns
    if _EVAL_CACHE["mtime_ns"] == mtime_ns and _EVAL_CACHE["report"] is not None:
        return _EVAL_CACHE["report"]

    report = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    _EVAL_CACHE["mtime_ns"] = mtime_ns
    _EVAL_CACHE["report"] = report
    return report


def predict_next_day_demand(
    series_df: pd.DataFrame,
    facility_type: str,
    target_date: pd.Timestamp,
    model_bundle: Dict[str, Any] | None = None,
) -> Tuple[float, str]:
    """Forecast next-day consumption using saved ML model or weighted moving average fallback."""
    return predict_next_day_demand_batch(
        [(series_df, facility_type)],
        target_date=target_date,
        model_bundle=model_bundle,
    )[0]


def predict_next_day_demand_batch(
    items: List[Tuple[pd.DataFrame, str]],
    target_date: pd.Timestamp,
    model_bundle: Dict[str, Any] | None = None,
) -> List[Tuple[float, str]]:
    """Batch-forecast next-day consumption for multiple facility-medicine series."""
    results: List[Tuple[float, str]] = [(0.0, "no_consumption_history")] * len(items)
    ml_indices: List[int] = []
    feature_frames: List[pd.DataFrame] = []

    for idx, (series_df, facility_type) in enumerate(items):
        if series_df.empty:
            results[idx] = (0.0, "no_consumption_history")
            continue

        qty_series = series_df["quantity_consumed"].astype(float)
        if float(qty_series.sum()) <= 0.0:
            results[idx] = (0.0, "zero_consumption_history")
            continue

        if len(series_df) < 7 or model_bundle is None:
            recent_7 = float(qty_series.tail(7).mean())
            results[idx] = (round(max(recent_7, 0.0), 2), "moving_average_fallback")
            continue

        ml_indices.append(idx)
        feature_frames.append(
            build_next_day_feature_row(series_df, facility_type, target_date)
        )

    if feature_frames and model_bundle is not None:
        X_batch = pd.concat(feature_frames, ignore_index=True)
        estimator = model_bundle["estimator"]
        preds = estimator.predict(X_batch)
        method_label = f"ml:{model_bundle['model_name']}"
        for idx, raw_pred in zip(ml_indices, preds, strict=True):
            results[idx] = (round(max(float(raw_pred), 0.0), 2), method_label)

    return results
