"""Medicine ORM model representing the essential medicines catalog."""

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Medicine(Base):
    """Represents an essential medicine tracked across last-mile facilities."""

    __tablename__ = "medicines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    sku: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    requires_cold_chain: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    unit_cost_usd: Mapped[float] = mapped_column(Float, nullable=False)
    criticality_level: Mapped[str] = mapped_column(String(24), default="HIGH", nullable=False)
    default_supplier_id: Mapped[int | None] = mapped_column(
        ForeignKey("suppliers.id"), nullable=True
    )
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    default_supplier = relationship("Supplier", back_populates="medicines")
    batches = relationship("InventoryBatch", back_populates="medicine")
    consumption_logs = relationship("ConsumptionLog", back_populates="medicine")
