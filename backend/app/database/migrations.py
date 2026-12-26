"""Initialize and upgrade the schema for the active applications."""
from sqlalchemy import inspect, select, update
from sqlalchemy.orm import Session

from app.database import session


def migrate_qualtrack(connection, tables):
    from app.features.qualtrack.tasks import enabled
    from app.features.qualtrack.complaints import route_complaints, sync_imported_task_priorities
    from app.features.qualtrack.intake.parser import suggested_priority, typed_fields
    from app.features.qualtrack.models import ImportedComplaint, QualityTask, allow_unclassified_tasks, import_legacy_tasks

    allow_unclassified_tasks(connection, inspect(connection))
    if QualityTask.__tablename__ not in tables and "qualtrack_tasks" in tables:
        import_legacy_tasks(connection)
    complaint_columns = {column["name"] for column in inspect(connection).get_columns(ImportedComplaint.__tablename__)}
    if "excel_priority" not in complaint_columns:
        connection.exec_driver_sql("ALTER TABLE qualtrack_imported_complaints ADD COLUMN excel_priority VARCHAR(20)")
        rows = connection.execute(select(ImportedComplaint.id, ImportedComplaint.reason, ImportedComplaint.task_id)).all()
        for complaint_id, reason, task_id in rows:
            priority = suggested_priority(reason)
            if priority is None:
                continue
            connection.execute(update(ImportedComplaint).where(ImportedComplaint.id == complaint_id)
                               .values(excel_priority=priority))
            if task_id is not None:
                connection.execute(update(QualityTask).where(QualityTask.id == task_id)
                                   .values(priority=priority, version=QualityTask.version + 1))
    typed_columns = {
        "escalated_on": "DATE", "mileage_km": "FLOAT", "vehicle_age_days": "INTEGER",
        "vin": "VARCHAR(64)", "external_id": "VARCHAR(255)",
    }
    missing = typed_columns.keys() - complaint_columns
    for name in missing:
        connection.exec_driver_sql(f"ALTER TABLE qualtrack_imported_complaints ADD COLUMN {name} {typed_columns[name]}")
    if missing:
        rows = connection.execute(select(ImportedComplaint.id, ImportedComplaint.fields)).all()
        for complaint_id, fields in rows:
            connection.execute(update(ImportedComplaint).where(ImportedComplaint.id == complaint_id)
                               .values(**typed_fields(fields)))
    for name in ("escalated_on", "vin", "external_id"):
        connection.exec_driver_sql(
            f"CREATE INDEX IF NOT EXISTS ix_qualtrack_imported_complaints_{name} "
            f"ON qualtrack_imported_complaints ({name})"
        )
    event_columns = {column["name"] for column in inspect(connection).get_columns("qualtrack_shop_events")}
    for name in ("from_agencies", "to_agencies"):
        if name not in event_columns:
            connection.exec_driver_sql(f"ALTER TABLE qualtrack_shop_events ADD COLUMN {name} JSON")
    photo_columns = {column["name"] for column in inspect(connection).get_columns("qualtrack_one_pager_photos")}
    for name, declaration in {
        "work_id": "INTEGER REFERENCES qualtrack_complaint_shop_work(id)",
        "caption": "TEXT NOT NULL DEFAULT ''", "stage": "VARCHAR(12) NOT NULL DEFAULT 'other'",
        "included": "BOOLEAN NOT NULL DEFAULT 1",
    }.items():
        if name not in photo_columns:
            connection.exec_driver_sql(f"ALTER TABLE qualtrack_one_pager_photos ADD COLUMN {name} {declaration}")
    connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_qualtrack_one_pager_photos_work_id ON qualtrack_one_pager_photos (work_id)")
    if enabled():
        with Session(bind=connection) as db:
            sync_imported_task_priorities(db)
            route_complaints(db)


def initialize_database():
    from app.database import models
    from app.features.qualtrack import models as qualtrack_models

    with session.engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.commit()
        try:
            with connection.begin():
                connection.exec_driver_sql("BEGIN IMMEDIATE")
                tables = set(inspect(connection).get_table_names())
                session.Base.metadata.create_all(bind=connection)
                migrate_qualtrack(connection, tables)
        finally:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
