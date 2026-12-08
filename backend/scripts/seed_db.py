r"""Standalone CLI script to idempotently seed simulated MediStock AI data.

Usage (from backend/):
    .\.venv\Scripts\python.exe -m scripts.seed_db
"""

from app.core.database import SessionLocal, init_db_tables
from app.services.seed_service import seed_simulated_data


def main() -> None:
    """Initialize tables if needed and run idempotent simulated seeding."""
    init_db_tables()
    if SessionLocal is None:
        raise RuntimeError("Database is not configured. Check backend/.env.")

    with SessionLocal() as db:
        summary = seed_simulated_data(db)

    print("MediStock AI Simulated Seeding Complete (is_simulated=True):")
    print(f"  Suppliers : +{summary.suppliers_inserted} inserted, {summary.suppliers_skipped} skipped")
    print(f"  Facilities: +{summary.facilities_inserted} inserted, {summary.facilities_skipped} skipped")
    print(f"  Medicines : +{summary.medicines_inserted} inserted, {summary.medicines_skipped} skipped")
    print(f"  Batches   : +{summary.batches_inserted} inserted, {summary.batches_skipped} skipped")
    print(
        f"  Logs (90d): +{summary.consumption_logs_inserted} inserted, "
        f"{summary.consumption_logs_skipped} skipped"
    )


if __name__ == "__main__":
    main()
