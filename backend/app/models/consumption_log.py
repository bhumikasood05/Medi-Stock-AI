"""ConsumptionLog ORM model storing daily dispensing history for ML."""

from datetime import date

from sqlalchemy import Boolean, Date, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class ConsumptionLog(Base):
    """Daily medicine consumption record per facility-medicine pair."""

    __tablename__ = "consumption_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    facility_id: Mapped[int] = mapped_column(
        ForeignKey("facilities.id"), nullable=False, index=True
    )
    medicine_id: Mapped[int] = mapped_column(
        ForeignKey("medicines.id"), nullable=False, index=True
    )
    log_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    quantity_consumed: Mapped[int] = mapped_column(Integer, nullable=False)
    patient_visits: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    facility = relationship("Facility", back_populates="consumption_logs")
    medicine = relationship("Medicine", back_populates="consumption_logs")
