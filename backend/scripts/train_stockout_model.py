r"""Reproducible training script for MediStock AI stockout demand forecasting.

Usage (from backend/):
    .\.venv\Scripts\python.exe -m scripts.train_stockout_model
"""

import pandas as pd
from sqlalchemy import select

from app.core.database import SessionLocal
from app.ml.stockout_model import METRICS_PATH, MODEL_PATH, train_and_evaluate_models
from app.models.consumption_log import ConsumptionLog
from app.models.facility import Facility


def main() -> None:
    """Load simulated consumption logs from PostgreSQL, train, evaluate, and save artifacts."""
    if SessionLocal is None:
        raise RuntimeError("Database is not configured. Check backend/.env.")

    with SessionLocal() as db:
        rows = db.execute(
            select(
                ConsumptionLog.facility_id,
                ConsumptionLog.medicine_id,
                ConsumptionLog.log_date,
                ConsumptionLog.quantity_consumed,
                ConsumptionLog.patient_visits,
                Facility.facility_type,
            ).join(Facility, Facility.id == ConsumptionLog.facility_id)
        ).all()

    if not rows:
        raise RuntimeError("No consumption logs found. Run scripts.seed_db first.")

    logs_df = pd.DataFrame(
        rows,
        columns=[
            "facility_id",
            "medicine_id",
            "log_date",
            "quantity_consumed",
            "patient_visits",
            "facility_type",
        ],
    )

    _, report = train_and_evaluate_models(logs_df, save_artifacts=True)

    print("MediStock AI Model Training Complete (Simulated Dataset):")
    print(f"  Selected Model : {report['selected_model']}")
    split = report["split_summary"]
    print(
        f"  Split Rows     : train={split['train_rows']}, "
        f"val={split['validation_rows']}, test={split['test_rows']}"
    )
    for entry in report["models_compared"]:
        vm = entry["validation_metrics"]
        tm = entry["test_metrics"]
        print(
            f"  - {entry['model_name']:28s} | "
            f"Val MAE={vm['mae']:.3f}, RMSE={vm['rmse']:.3f} | "
            f"Test MAE={tm['mae']:.3f}, RMSE={tm['rmse']:.3f}, R2={tm['r2']:.4f}"
        )
    print(f"  Saved Model    : {MODEL_PATH}")
    print(f"  Saved Metrics  : {METRICS_PATH}")


if __name__ == "__main__":
    main()
