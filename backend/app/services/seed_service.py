"""Idempotent simulated healthcare dataset generator for MediStock AI.

All generated records are explicitly marked `is_simulated=True` and represent
realistic last-mile district supply chain scenarios for demonstration only.
"""

from datetime import date, timedelta
import random
from typing import Dict, List, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.consumption_log import ConsumptionLog
from app.models.facility import Facility
from app.models.inventory_batch import InventoryBatch
from app.models.medicine import Medicine
from app.models.supplier import Supplier
from app.schemas.inventory import SeedSummaryResponse

SIMULATED_SUPPLIERS: List[dict] = [
    {
        "name": "MedSupply Regional Hub (Simulated)",
        "avg_lead_time_days": 4,
        "reliability_score": 0.94,
        "contact_region": "State Capital Depot",
    },
    {
        "name": "Lifeline Cold-Chain Logistics (Simulated)",
        "avg_lead_time_days": 6,
        "reliability_score": 0.91,
        "contact_region": "Central Pharma Corridor",
    },
    {
        "name": "RuralCare Essential Generics (Simulated)",
        "avg_lead_time_days": 9,
        "reliability_score": 0.86,
        "contact_region": "National Wholesale Hub",
    },
]

SIMULATED_FACILITIES: List[dict] = [
    {
        "code": "DH-01",
        "name": "District General Hospital (Simulated)",
        "facility_type": "DISTRICT_HOSPITAL",
        "district": "District Central",
        "latitude": 18.5204,
        "longitude": 73.8567,
        "has_cold_chain": True,
    },
    {
        "code": "PHC-01",
        "name": "Riverbend Primary Health Center (Simulated)",
        "facility_type": "PHC",
        "district": "Riverbend Block",
        "latitude": 18.6298,
        "longitude": 73.7997,
        "has_cold_chain": True,
    },
    {
        "code": "PHC-02",
        "name": "Hillcrest Primary Health Center (Simulated)",
        "facility_type": "PHC",
        "district": "Hillcrest Block",
        "latitude": 18.4575,
        "longitude": 74.0211,
        "has_cold_chain": True,
    },
    {
        "code": "PHC-03",
        "name": "Sunvalley Primary Health Center (Simulated)",
        "facility_type": "PHC",
        "district": "Sunvalley Block",
        "latitude": 18.7112,
        "longitude": 73.6814,
        "has_cold_chain": False,
    },
    {
        "code": "RC-01",
        "name": "Pinewood Rural Clinic (Simulated)",
        "facility_type": "RURAL_CLINIC",
        "district": "Pinewood Village",
        "latitude": 18.3910,
        "longitude": 73.6120,
        "has_cold_chain": False,
    },
    {
        "code": "RC-02",
        "name": "Lakeland Rural Clinic (Simulated)",
        "facility_type": "RURAL_CLINIC",
        "district": "Lakeland Village",
        "latitude": 18.7850,
        "longitude": 73.9420,
        "has_cold_chain": True,
    },
    {
        "code": "RC-03",
        "name": "Meadowbrook Outreach Post (Simulated)",
        "facility_type": "RURAL_CLINIC",
        "district": "Meadowbrook",
        "latitude": 18.2980,
        "longitude": 74.1150,
        "has_cold_chain": False,
    },
]

# Tuple: (sku, name, category, unit, cold_chain, unit_cost, criticality, supplier_name, base_daily_demand)
SIMULATED_MEDICINES: List[Tuple[str, str, str, str, bool, float, str, str, float]] = [
    (
        "MED-AMOX-500",
        "Amoxicillin 500mg Capsules",
        "Antibiotic",
        "capsules",
        False,
        0.08,
        "HIGH",
        "MedSupply Regional Hub (Simulated)",
        28.0,
    ),
    (
        "MED-ORS-PKT",
        "Oral Rehydration Salts (ORS)",
        "IV Fluid/ORS",
        "sachets",
        False,
        0.15,
        "CRITICAL",
        "MedSupply Regional Hub (Simulated)",
        34.0,
    ),
    (
        "MED-ART-ACT",
        "Artemether-Lumefantrine (ACT)",
        "Antimalarial",
        "blister_packs",
        False,
        1.20,
        "CRITICAL",
        "RuralCare Essential Generics (Simulated)",
        14.0,
    ),
    (
        "MED-OXY-10IU",
        "Oxytocin 10 IU/mL Ampoules",
        "Maternal Health",
        "ampoules",
        True,
        0.65,
        "CRITICAL",
        "Lifeline Cold-Chain Logistics (Simulated)",
        8.0,
    ),
    (
        "MED-INS-REG",
        "Human Regular Insulin 100 IU/mL",
        "Chronic Care",
        "vials",
        True,
        4.50,
        "CRITICAL",
        "Lifeline Cold-Chain Logistics (Simulated)",
        5.0,
    ),
    (
        "MED-PAR-500",
        "Paracetamol 500mg Tablets",
        "Analgesic",
        "tablets",
        False,
        0.02,
        "MEDIUM",
        "MedSupply Regional Hub (Simulated)",
        55.0,
    ),
    (
        "MED-MET-500",
        "Metformin 500mg Tablets",
        "Chronic Care",
        "tablets",
        False,
        0.04,
        "HIGH",
        "RuralCare Essential Generics (Simulated)",
        30.0,
    ),
    (
        "MED-AZI-250",
        "Azithromycin 250mg Tablets",
        "Antibiotic",
        "tablets",
        False,
        0.25,
        "HIGH",
        "MedSupply Regional Hub (Simulated)",
        16.0,
    ),
    (
        "MED-RL-500",
        "Ringer's Lactate 500mL IV Bag",
        "IV Fluid/ORS",
        "bags",
        False,
        1.10,
        "CRITICAL",
        "RuralCare Essential Generics (Simulated)",
        12.0,
    ),
    (
        "MED-TT-VAC",
        "Tetanus Toxoid Vaccine (10-dose)",
        "Vaccine/Biologic",
        "vials",
        True,
        1.80,
        "HIGH",
        "Lifeline Cold-Chain Logistics (Simulated)",
        4.0,
    ),
]

TIER_DEMAND_MULTIPLIER: Dict[str, float] = {
    "DISTRICT_HOSPITAL": 2.4,
    "PHC": 1.0,
    "RURAL_CLINIC": 0.45,
}

# Intentional stock scenarios: (facility_code, sku, batch_suffix, qty, days_until_expiry, days_since_received, status)
BATCH_SCENARIOS: List[Tuple[str, str, str, int, int, int, str]] = [
    # District General Hospital (DH-01): strong stock + some near-expiry surpluses for redistribution
    ("DH-01", "MED-AMOX-500", "A1", 2400, 190, 45, "ACTIVE"),
    ("DH-01", "MED-AMOX-500", "A2", 950, 26, 150, "ACTIVE"),
    ("DH-01", "MED-ORS-PKT", "B1", 3200, 210, 30, "ACTIVE"),
    ("DH-01", "MED-ORS-PKT", "B2", 1100, 35, 140, "ACTIVE"),
    ("DH-01", "MED-ART-ACT", "C1", 1250, 175, 40, "ACTIVE"),
    ("DH-01", "MED-OXY-10IU", "D1", 620, 42, 95, "ACTIVE"),
    ("DH-01", "MED-INS-REG", "E1", 380, 88, 60, "ACTIVE"),
    ("DH-01", "MED-PAR-500", "F1", 5200, 280, 25, "ACTIVE"),
    ("DH-01", "MED-MET-500", "G1", 2900, 240, 35, "ACTIVE"),
    ("DH-01", "MED-AZI-250", "H1", 1300, 150, 45, "ACTIVE"),
    ("DH-01", "MED-RL-500", "I1", 980, 165, 50, "ACTIVE"),
    ("DH-01", "MED-TT-VAC", "J1", 310, 52, 90, "ACTIVE"),
    # PHC-01: healthy + near-expiry Oxytocin & ORS surplus
    ("PHC-01", "MED-AMOX-500", "A1", 720, 140, 40, "ACTIVE"),
    ("PHC-01", "MED-ORS-PKT", "B1", 1450, 28, 120, "ACTIVE"),
    ("PHC-01", "MED-ART-ACT", "C1", 260, 110, 30, "ACTIVE"),
    ("PHC-01", "MED-OXY-10IU", "D1", 290, 22, 85, "ACTIVE"),
    ("PHC-01", "MED-INS-REG", "E1", 145, 75, 50, "ACTIVE"),
    ("PHC-01", "MED-PAR-500", "F1", 1600, 200, 35, "ACTIVE"),
    ("PHC-01", "MED-RL-500", "I1", 180, 95, 45, "ACTIVE"),
    # PHC-02: mixed stock + 1 expired batch requiring quarantine
    ("PHC-02", "MED-AMOX-500", "A1", 190, 90, 60, "ACTIVE"),
    ("PHC-02", "MED-ORS-PKT", "B1", 130, 75, 40, "ACTIVE"),
    ("PHC-02", "MED-ART-ACT", "C1", 520, 38, 110, "ACTIVE"),
    ("PHC-02", "MED-OXY-10IU", "D1", 42, -5, 180, "EXPIRED"),
    ("PHC-02", "MED-OXY-10IU", "D2", 85, 115, 30, "ACTIVE"),
    ("PHC-02", "MED-INS-REG", "E1", 22, 65, 45, "ACTIVE"),
    ("PHC-02", "MED-MET-500", "G1", 890, 185, 30, "ACTIVE"),
    ("PHC-02", "MED-TT-VAC", "J1", 34, 48, 70, "ACTIVE"),
    # PHC-03 (no cold chain): low antibiotic & ORS stock
    ("PHC-03", "MED-AMOX-500", "A1", 110, 120, 50, "ACTIVE"),
    ("PHC-03", "MED-ORS-PKT", "B1", 95, 105, 35, "ACTIVE"),
    ("PHC-03", "MED-ART-ACT", "C1", 48, 88, 45, "ACTIVE"),
    ("PHC-03", "MED-PAR-500", "F1", 1150, 210, 25, "ACTIVE"),
    ("PHC-03", "MED-AZI-250", "H1", 75, 92, 40, "ACTIVE"),
    # Rural Clinics: acute stockout risks needing redistribution & procurement
    ("RC-01", "MED-AMOX-500", "A1", 42, 85, 35, "ACTIVE"),
    ("RC-01", "MED-ORS-PKT", "B1", 38, 95, 30, "ACTIVE"),
    ("RC-01", "MED-ART-ACT", "C1", 18, 70, 40, "ACTIVE"),
    ("RC-01", "MED-PAR-500", "F1", 480, 190, 25, "ACTIVE"),
    ("RC-02", "MED-AMOX-500", "A1", 210, 130, 35, "ACTIVE"),
    ("RC-02", "MED-ORS-PKT", "B1", 45, 80, 30, "ACTIVE"),
    ("RC-02", "MED-OXY-10IU", "D1", 11, 60, 45, "ACTIVE"),
    ("RC-02", "MED-INS-REG", "E1", 9, 55, 40, "ACTIVE"),
    ("RC-02", "MED-TT-VAC", "J1", 18, 15, 110, "ACTIVE"),
    ("RC-03", "MED-AMOX-500", "A1", 35, 78, 30, "ACTIVE"),
    ("RC-03", "MED-ORS-PKT", "B1", 24, 68, 25, "ACTIVE"),
    ("RC-03", "MED-ART-ACT", "C1", 14, 72, 35, "ACTIVE"),
    ("RC-03", "MED-RL-500", "I1", 16, 110, 30, "ACTIVE"),
]


def seed_simulated_data(db: Session, history_days: int = 90) -> SeedSummaryResponse:
    """Idempotently seed realistic simulated healthcare supply chain records.

    Existing records matched by natural keys are preserved without duplication.
    """
    rng = random.Random(42)
    today = date.today()

    # 1. Suppliers
    existing_suppliers = {
        s.name: s for s in db.scalars(select(Supplier)).all()
    }
    suppliers_inserted = 0
    suppliers_skipped = 0
    for item in SIMULATED_SUPPLIERS:
        if item["name"] in existing_suppliers:
            suppliers_skipped += 1
            continue
        supplier = Supplier(**item, is_simulated=True)
        db.add(supplier)
        db.flush()
        existing_suppliers[supplier.name] = supplier
        suppliers_inserted += 1

    # 2. Facilities
    existing_facilities = {
        f.code: f for f in db.scalars(select(Facility)).all()
    }
    facilities_inserted = 0
    facilities_skipped = 0
    for item in SIMULATED_FACILITIES:
        if item["code"] in existing_facilities:
            facilities_skipped += 1
            continue
        facility = Facility(**item, is_simulated=True)
        db.add(facility)
        db.flush()
        existing_facilities[facility.code] = facility
        facilities_inserted += 1

    # 3. Medicines
    existing_medicines = {
        m.sku: m for m in db.scalars(select(Medicine)).all()
    }
    medicines_inserted = 0
    medicines_skipped = 0
    med_base_demand: Dict[str, float] = {}
    for (
        sku,
        name,
        category,
        unit,
        cold_chain,
        cost,
        criticality,
        supplier_name,
        base_demand,
    ) in SIMULATED_MEDICINES:
        med_base_demand[sku] = base_demand
        if sku in existing_medicines:
            medicines_skipped += 1
            continue
        medicine = Medicine(
            sku=sku,
            name=name,
            category=category,
            unit=unit,
            requires_cold_chain=cold_chain,
            unit_cost_usd=cost,
            criticality_level=criticality,
            default_supplier_id=existing_suppliers[supplier_name].id,
            is_simulated=True,
        )
        db.add(medicine)
        db.flush()
        existing_medicines[medicine.sku] = medicine
        medicines_inserted += 1

    # 4. Inventory Batches (keyed by facility_id, medicine_id, batch_number)
    existing_batch_keys = set(
        db.execute(
            select(
                InventoryBatch.facility_id,
                InventoryBatch.medicine_id,
                InventoryBatch.batch_number,
            )
        ).all()
    )
    batches_inserted = 0
    batches_skipped = 0
    for (
        fac_code,
        sku,
        suffix,
        qty,
        days_to_expiry,
        days_since_recv,
        batch_status,
    ) in BATCH_SCENARIOS:
        facility = existing_facilities[fac_code]
        medicine = existing_medicines[sku]
        batch_number = f"SIM-{fac_code}-{sku.split('-')[1]}-{suffix}"
        key = (facility.id, medicine.id, batch_number)
        if key in existing_batch_keys:
            batches_skipped += 1
            continue

        received_dt = today - timedelta(days=days_since_recv)
        expiry_dt = today + timedelta(days=days_to_expiry)
        if expiry_dt < received_dt:
            received_dt = expiry_dt - timedelta(days=120)

        db.add(
            InventoryBatch(
                facility_id=facility.id,
                medicine_id=medicine.id,
                batch_number=batch_number,
                quantity_on_hand=qty,
                expiry_date=expiry_dt,
                received_date=received_dt,
                status=batch_status,
                is_simulated=True,
            )
        )
        existing_batch_keys.add(key)
        batches_inserted += 1

    # 5. Historical Daily Consumption Logs (90 days per valid facility-medicine pair)
    existing_log_keys = set(
        db.execute(
            select(
                ConsumptionLog.facility_id,
                ConsumptionLog.medicine_id,
                ConsumptionLog.log_date,
            )
        ).all()
    )
    logs_to_insert: List[ConsumptionLog] = []
    logs_skipped = 0

    start_date = today - timedelta(days=history_days)
    for facility in existing_facilities.values():
        if facility.code not in {f["code"] for f in SIMULATED_FACILITIES}:
            continue
        tier_mult = TIER_DEMAND_MULTIPLIER.get(facility.facility_type, 1.0)
        for sku, medicine in existing_medicines.items():
            if sku not in med_base_demand:
                continue
            if medicine.requires_cold_chain and not facility.has_cold_chain:
                continue

            base = med_base_demand[sku] * tier_mult
            # Mild seasonal uptick in the most recent 21 days for outbreak-prone items
            surge_item = sku in {"MED-ORS-PKT", "MED-ART-ACT", "MED-AMOX-500"}

            for offset in range(history_days):
                log_dt = start_date + timedelta(days=offset)
                log_key = (facility.id, medicine.id, log_dt)
                if log_key in existing_log_keys:
                    logs_skipped += 1
                    continue

                weekday_factor = 0.72 if log_dt.weekday() == 6 else (0.9 if log_dt.weekday() == 5 else 1.08)
                trend_factor = 1.0 + (0.22 * (offset / history_days) if surge_item else 0.05 * (offset / history_days))
                noise = rng.uniform(0.80, 1.22)
                consumed = max(1, int(round(base * weekday_factor * trend_factor * noise)))
                patient_visits = max(consumed, int(round(consumed * rng.uniform(1.1, 1.6))))

                logs_to_insert.append(
                    ConsumptionLog(
                        facility_id=facility.id,
                        medicine_id=medicine.id,
                        log_date=log_dt,
                        quantity_consumed=consumed,
                        patient_visits=patient_visits,
                        is_simulated=True,
                    )
                )
                existing_log_keys.add(log_key)

    if logs_to_insert:
        db.add_all(logs_to_insert)

    db.commit()

    return SeedSummaryResponse(
        facilities_inserted=facilities_inserted,
        facilities_skipped=facilities_skipped,
        suppliers_inserted=suppliers_inserted,
        suppliers_skipped=suppliers_skipped,
        medicines_inserted=medicines_inserted,
        medicines_skipped=medicines_skipped,
        batches_inserted=batches_inserted,
        batches_skipped=batches_skipped,
        consumption_logs_inserted=len(logs_to_insert),
        consumption_logs_skipped=logs_skipped,
    )
