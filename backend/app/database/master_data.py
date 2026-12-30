"""Resolve approved aliases and register canonical master records by unique key."""
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.database.master_rules_v1 import canonical_label, dealership_labels, label_key, reason_priority
from app.database.models import Dealership, Reason, Shop


def register(db, table, **values):
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    db.execute(insert(table).values(**values).on_conflict_do_nothing())


def resolve_master(db, entity, value, **attributes):
    name = canonical_label(entity.__tablename__, value)
    if not name:
        return None
    key = label_key(name)
    query = select(entity).where(entity.normalized_name == key)
    record = db.scalar(query)
    if record is None:
        field = "description" if entity is Reason else "name"
        if entity is Reason:
            attributes["priority"] = reason_priority(name)
        register(db, entity, **{field: name}, normalized_name=key, **attributes)
        record = db.scalar(query)
    return record


def resolve_dealership(db, name, city):
    name, city = dealership_labels(name, city)
    if not (name or city):
        return None
    keys = {"normalized_name": label_key(name), "normalized_city": label_key(city)}
    query = select(Dealership).filter_by(**keys)
    record = db.scalar(query)
    if record is None:
        register(db, Dealership, name=name, city=city, **keys)
        record = db.scalar(query)
    return record


def shop_id(db, code):
    return db.scalar(select(Shop.id).where(Shop.code == code)) if code else None
