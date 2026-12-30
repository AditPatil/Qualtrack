"""Master records with integer identities and canonical name constraints."""
from datetime import date

from sqlalchemy import CheckConstraint, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


class NamedMaster:
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    normalized_name: Mapped[str] = mapped_column(unique=True)


class Shop(NamedMaster, Base):
    __tablename__ = "shops"
    code: Mapped[str] = mapped_column(unique=True)


class CarLine(NamedMaster, Base):
    __tablename__ = "car_lines"
    default_shop_id: Mapped[int | None] = mapped_column(ForeignKey("shops.id"), index=True)
    default_shop: Mapped[Shop | None] = relationship(lazy="joined")


class VehicleModel(NamedMaster, Base):
    __tablename__ = "vehicle_models"


class ShopModel(Base):
    """One default queue per recognized model."""
    __tablename__ = "shop_models"
    model_id: Mapped[int] = mapped_column(ForeignKey("vehicle_models.id"), primary_key=True, autoincrement=False)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    model: Mapped[VehicleModel] = relationship()
    shop: Mapped[Shop] = relationship()


class Aggregate(NamedMaster, Base):
    __tablename__ = "aggregates"


class Plant(NamedMaster, Base):
    __tablename__ = "plants"


class Dealership(Base):
    __tablename__ = "dealerships"
    __table_args__ = (UniqueConstraint("name", "city"), UniqueConstraint("normalized_name", "normalized_city"))
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    city: Mapped[str]
    normalized_name: Mapped[str]
    normalized_city: Mapped[str]


class Agency(NamedMaster, Base):
    __tablename__ = "agencies"


class Reason(Base):
    __tablename__ = "administrative_reasons"
    __table_args__ = (CheckConstraint("priority in ('early_failure', 'repetitive', 'safety')"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    description: Mapped[str] = mapped_column(unique=True)
    normalized_name: Mapped[str] = mapped_column(unique=True)
    priority: Mapped[str | None]


class FailureMode(NamedMaster, Base):
    __tablename__ = "failure_modes"


class Vehicle(Base):
    __tablename__ = "vehicles"
    __table_args__ = (
        CheckConstraint("length(vin) = 17 AND vin = upper(vin)"),
        CheckConstraint("production_month between 1 and 12 AND production_year is not null OR production_month is null"),
        CheckConstraint("production_year between 1000 and 9999"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    vin: Mapped[str | None] = mapped_column(unique=True)
    model_id: Mapped[int | None] = mapped_column(ForeignKey("vehicle_models.id"), index=True)
    plant_id: Mapped[int | None] = mapped_column(ForeignKey("plants.id"), index=True)
    production_year: Mapped[int | None]
    production_month: Mapped[int | None]
    sale_date: Mapped[date | None]
    model: Mapped[VehicleModel | None] = relationship(lazy="joined")
    plant: Mapped[Plant | None] = relationship(lazy="joined")
