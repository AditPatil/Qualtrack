from datetime import date, datetime

from sqlalchemy import String, Float, DateTime, ForeignKey, Text, Integer, JSON, Boolean, UniqueConstraint, LargeBinary, Date
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base

class Inspection(Base):
    __tablename__ = "inspections"

    id: Mapped[int] = mapped_column(primary_key=True)
    description: Mapped[str] = mapped_column(Text)
    part: Mapped[str] = mapped_column(String(255))
    sub_part: Mapped[str] = mapped_column(String(255))
    defect: Mapped[str] = mapped_column(String(500))
    resolution: Mapped[str] = mapped_column(Text)
    image_mime: Mapped[str | None] = mapped_column(String(30))
    image_data: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    vehicle_model: Mapped[str | None] = mapped_column(String(80))
    defect_position: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    marked_image_data: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    workday: Mapped[date | None] = mapped_column(Date, index=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    shop: Mapped[str | None] = mapped_column(String(80))
    line: Mapped[str | None] = mapped_column(String(80))
    category: Mapped[str | None] = mapped_column(String(255))
    subcategory: Mapped[str | None] = mapped_column(String(255))
    demerit: Mapped[int | None] = mapped_column(Integer)
    agency: Mapped[str | None] = mapped_column(String(255))
    catalog_defect_id: Mapped[str | None] = mapped_column(String(32))
    version: Mapped[int] = mapped_column(Integer, default=1)
