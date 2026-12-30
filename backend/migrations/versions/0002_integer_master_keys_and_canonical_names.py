"""Integer master keys and canonical names

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-29 10:46:12.596247

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.database.master_rules_v1 import canonical_label, dealership_labels, label_key, reason_priority


# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def create_schema() -> None:
    """Upgrade schema."""
    op.create_table('administrative_reasons',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('description', sa.String(), nullable=False),
        sa.Column('normalized_name', sa.String(), nullable=False),
        sa.Column('priority', sa.String(), nullable=True),
        sa.CheckConstraint("priority in ('early_failure', 'repetitive', 'safety')"),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('description'),
        sa.UniqueConstraint('normalized_name')
    )
    op.create_table('agencies',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('normalized_name', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
        sa.UniqueConstraint('normalized_name')
    )
    op.create_table('aggregates',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('normalized_name', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
        sa.UniqueConstraint('normalized_name')
    )
    op.create_table('dealerships',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('city', sa.String(), nullable=False),
        sa.Column('normalized_name', sa.String(), nullable=False),
        sa.Column('normalized_city', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name', 'city'),
        sa.UniqueConstraint('normalized_name', 'normalized_city')
    )
    op.create_table('failure_modes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('normalized_name', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
        sa.UniqueConstraint('normalized_name')
    )
    op.create_table('plants',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('normalized_name', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
        sa.UniqueConstraint('normalized_name')
    )
    op.create_table('shops',
        sa.Column('code', sa.String(), nullable=False),
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('normalized_name', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code'),
        sa.UniqueConstraint('name'),
        sa.UniqueConstraint('normalized_name')
    )
    op.create_table('vehicle_models',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('normalized_name', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
        sa.UniqueConstraint('normalized_name')
    )
    op.create_table('workbooks',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('sha256', sa.String(), nullable=False),
        sa.Column('filename', sa.String(), nullable=False),
        sa.Column('contents', sa.LargeBinary(), nullable=False),
        sa.Column('uploaded_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('sha256')
    )
    op.create_table('car_lines',
        sa.Column('default_shop_id', sa.Integer(), nullable=True),
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('normalized_name', sa.String(), nullable=False),
        sa.ForeignKeyConstraint(['default_shop_id'], ['shops.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
        sa.UniqueConstraint('normalized_name')
    )
    with op.batch_alter_table('car_lines', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_car_lines_default_shop_id'), ['default_shop_id'], unique=False)

    op.create_table('import_runs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('workbook_id', sa.Integer(), nullable=False),
        sa.Column('filename', sa.String(), nullable=False),
        sa.Column('parser_version', sa.String(), nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('counts', sa.JSON(none_as_null=True), nullable=True),
        sa.Column('error', sa.String(), nullable=True),
        sa.Column('reused_run_id', sa.Integer(), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.CheckConstraint("(status = 'duplicate') = (reused_run_id IS NOT NULL)"),
        sa.CheckConstraint("status in ('processing','completed','duplicate','failed')"),
        sa.CheckConstraint('reused_run_id <> id'),
        sa.ForeignKeyConstraint(['reused_run_id'], ['import_runs.id'], ),
        sa.ForeignKeyConstraint(['workbook_id'], ['workbooks.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('import_runs', schema=None) as batch_op:
        batch_op.create_index('ix_runs_reuse', ['workbook_id', 'parser_version', 'status'], unique=False)

    op.create_table('shop_models',
        sa.Column('model_id', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('shop_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['model_id'], ['vehicle_models.id'], ),
        sa.ForeignKeyConstraint(['shop_id'], ['shops.id'], ),
        sa.PrimaryKeyConstraint('model_id')
    )
    with op.batch_alter_table('shop_models', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_shop_models_shop_id'), ['shop_id'], unique=False)

    op.create_table('vehicles',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('vin', sa.String(), nullable=True),
        sa.Column('model_id', sa.Integer(), nullable=True),
        sa.Column('plant_id', sa.Integer(), nullable=True),
        sa.Column('production_year', sa.Integer(), nullable=True),
        sa.Column('production_month', sa.Integer(), nullable=True),
        sa.Column('sale_date', sa.Date(), nullable=True),
        sa.CheckConstraint('length(vin) = 17 AND vin = upper(vin)'),
        sa.CheckConstraint('production_month between 1 and 12 AND production_year is not null OR production_month is null'),
        sa.CheckConstraint('production_year between 1000 and 9999'),
        sa.ForeignKeyConstraint(['model_id'], ['vehicle_models.id'], ),
        sa.ForeignKeyConstraint(['plant_id'], ['plants.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('vin')
    )
    with op.batch_alter_table('vehicles', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_vehicles_model_id'), ['model_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_vehicles_plant_id'), ['plant_id'], unique=False)

    op.create_table('complaints',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('vehicle_id', sa.Integer(), nullable=False),
        sa.Column('model_exception_id', sa.Integer(), nullable=True),
        sa.Column('car_line_id', sa.Integer(), nullable=True),
        sa.Column('aggregate_id', sa.Integer(), nullable=True),
        sa.Column('reason_id', sa.Integer(), nullable=True),
        sa.Column('dealership_id', sa.Integer(), nullable=True),
        sa.Column('complaint', sa.String(), nullable=False),
        sa.Column('escalated_on', sa.Date(), nullable=True),
        sa.Column('mileage_km', sa.Double(), nullable=True),
        sa.Column('vehicle_age_days', sa.Integer(), nullable=True),
        sa.Column('external_id', sa.String(), nullable=True),
        sa.CheckConstraint('length(trim(complaint)) > 0'),
        sa.CheckConstraint('mileage_km >= 0'),
        sa.CheckConstraint('vehicle_age_days >= 0'),
        sa.ForeignKeyConstraint(['aggregate_id'], ['aggregates.id'], ),
        sa.ForeignKeyConstraint(['car_line_id'], ['car_lines.id'], ),
        sa.ForeignKeyConstraint(['dealership_id'], ['dealerships.id'], ),
        sa.ForeignKeyConstraint(['model_exception_id'], ['vehicle_models.id'], ),
        sa.ForeignKeyConstraint(['reason_id'], ['administrative_reasons.id'], ),
        sa.ForeignKeyConstraint(['vehicle_id'], ['vehicles.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('complaints', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_complaints_aggregate_id'), ['aggregate_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_complaints_car_line_id'), ['car_line_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_complaints_dealership_id'), ['dealership_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_complaints_escalated_on'), ['escalated_on'], unique=False)
        batch_op.create_index(batch_op.f('ix_complaints_external_id'), ['external_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_complaints_model_exception_id'), ['model_exception_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_complaints_reason_id'), ['reason_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_complaints_vehicle_id'), ['vehicle_id'], unique=False)

    op.create_table('complaint_classifications',
        sa.Column('complaint_id', sa.Integer(), nullable=False),
        sa.Column('failure_mode_id', sa.Integer(), nullable=True),
        sa.Column('new_known', sa.String(), nullable=True),
        sa.Column('asd', sa.String(), nullable=True),
        sa.Column('raybg', sa.String(), nullable=True),
        sa.Column('software', sa.String(), nullable=True),
        sa.Column('mce', sa.String(), nullable=True),
        sa.Column('warranty', sa.String(), nullable=True),
        sa.CheckConstraint("asd in ('assembly','supplier','design','a/s','a/d','s/d','a/s/d')"),
        sa.CheckConstraint("mce in ('pre-mce','mce')"),
        sa.CheckConstraint("new_known in ('new','known')"),
        sa.CheckConstraint("raybg in ('r','a','y','b','g')"),
        sa.CheckConstraint("software in ('software','non-software')"),
        sa.CheckConstraint("warranty in ('out','within')"),
        sa.ForeignKeyConstraint(['complaint_id'], ['complaints.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['failure_mode_id'], ['failure_modes.id'], ),
        sa.PrimaryKeyConstraint('complaint_id')
    )
    with op.batch_alter_table('complaint_classifications', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_complaint_classifications_failure_mode_id'), ['failure_mode_id'], unique=False)

    op.create_table('investigations',
        sa.Column('complaint_id', sa.Integer(), nullable=False),
        sa.Column('origin', sa.String(), nullable=False),
        sa.Column('background', sa.String(), nullable=True),
        sa.Column('dealer_observations', sa.String(), nullable=True),
        sa.Column('dealer_action', sa.String(), nullable=True),
        sa.Column('operation_feedback', sa.String(), nullable=True),
        sa.Column('vehicle_action', sa.String(), nullable=True),
        sa.Column('plant_action', sa.String(), nullable=True),
        sa.Column('planned_action', sa.String(), nullable=True),
        sa.Column('failure_mode_id', sa.Integer(), nullable=True),
        sa.Column('failure_mode_cleared', sa.Boolean(create_constraint=True), nullable=False),
        sa.Column('root_cause', sa.String(), nullable=True),
        sa.Column('ica', sa.String(), nullable=True),
        sa.Column('pca', sa.String(), nullable=True),
        sa.Column('remarks', sa.String(), nullable=True),
        sa.Column('ica_date', sa.Date(), nullable=True),
        sa.Column('pca_date', sa.Date(), nullable=True),
        sa.Column('plant_response', sa.Date(), nullable=True),
        sa.Column('vehicle_reported', sa.Date(), nullable=True),
        sa.Column('delivered', sa.Date(), nullable=True),
        sa.Column('closed', sa.Date(), nullable=True),
        sa.CheckConstraint("origin in ('tracker','shop')"),
        sa.CheckConstraint('NOT failure_mode_cleared OR failure_mode_id IS NULL'),
        sa.ForeignKeyConstraint(['complaint_id'], ['complaints.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['failure_mode_id'], ['failure_modes.id'], ),
        sa.PrimaryKeyConstraint('complaint_id', 'origin')
    )
    with op.batch_alter_table('investigations', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_investigations_failure_mode_id'), ['failure_mode_id'], unique=False)

    op.create_table('one_pagers',
        sa.Column('complaint_id', sa.Integer(), nullable=False),
        sa.Column('overrides', sa.JSON(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint('version > 0'),
        sa.ForeignKeyConstraint(['complaint_id'], ['complaints.id'], ),
        sa.PrimaryKeyConstraint('complaint_id')
    )
    op.create_table('shop_tasks',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('complaint_id', sa.Integer(), nullable=False),
        sa.Column('shop_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("status in ('open','in_progress','completed')"),
        sa.CheckConstraint('version > 0'),
        sa.ForeignKeyConstraint(['complaint_id'], ['complaints.id'], ),
        sa.ForeignKeyConstraint(['shop_id'], ['shops.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('complaint_id')
    )
    with op.batch_alter_table('shop_tasks', schema=None) as batch_op:
        batch_op.create_index('ix_tasks_queue', ['shop_id', 'status'], unique=False)

    op.create_table('source_records',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('run_id', sa.Integer(), nullable=True),
        sa.Column('complaint_id', sa.Integer(), nullable=True),
        sa.Column('sheet', sa.String(), nullable=True),
        sa.Column('row_number', sa.Integer(), nullable=True),
        sa.Column('fields', sa.JSON(), nullable=False),
        sa.Column('fingerprint', sa.String(), nullable=False),
        sa.Column('outcome', sa.String(), nullable=False),
        sa.Column('current_revision', sa.Boolean(), nullable=True),
        sa.Column('review_note', sa.String(), nullable=True),
        sa.CheckConstraint("(outcome = 'manual' AND run_id IS NULL AND row_number IS NULL AND sheet IS NULL) OR (outcome <> 'manual' AND run_id IS NOT NULL AND row_number IS NOT NULL AND row_number > 0 AND sheet IS NOT NULL)"),
        sa.CheckConstraint("(outcome in ('review','skipped')) = (complaint_id IS NULL)"),
        sa.CheckConstraint("outcome in ('imported','updated','duplicates','review','skipped','resolved','manual')"),
        sa.CheckConstraint('current_revision IS NULL OR (current_revision AND complaint_id IS NOT NULL)'),
        sa.ForeignKeyConstraint(['complaint_id'], ['complaints.id'], ),
        sa.ForeignKeyConstraint(['run_id'], ['import_runs.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('complaint_id', 'current_revision'),
        sa.UniqueConstraint('fingerprint', 'current_revision'),
        sa.UniqueConstraint('run_id', 'sheet', 'row_number')
    )
    with op.batch_alter_table('source_records', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_source_records_fingerprint'), ['fingerprint'], unique=False)
        batch_op.create_index('ix_source_review', ['outcome', 'fingerprint'], unique=False)

    op.create_table('vehicle_marks',
        sa.Column('complaint_id', sa.Integer(), nullable=False),
        sa.Column('vehicle_model', sa.String(), nullable=True),
        sa.Column('defect_position', sa.JSON(none_as_null=True), nullable=True),
        sa.Column('marked_image_data', sa.LargeBinary(), nullable=True),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.CheckConstraint('version > 0'),
        sa.ForeignKeyConstraint(['complaint_id'], ['complaints.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('complaint_id')
    )
    op.create_table('review_candidates',
        sa.Column('source_id', sa.Integer(), nullable=False),
        sa.Column('complaint_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['complaint_id'], ['complaints.id'], ),
        sa.ForeignKeyConstraint(['source_id'], ['source_records.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('source_id', 'complaint_id')
    )
    with op.batch_alter_table('review_candidates', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_review_candidates_complaint_id'), ['complaint_id'], unique=False)

    op.create_table('shop_work',
        sa.Column('complaint_id', sa.Integer(), nullable=False),
        sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('request_id', sa.String(), nullable=False),
        sa.Column('shop_id', sa.Integer(), nullable=False),
        sa.Column('author', sa.String(), nullable=False),
        sa.Column('changes', sa.JSON(), nullable=False),
        sa.Column('previous_values', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['complaint_id'], ['shop_tasks.complaint_id'], ),
        sa.ForeignKeyConstraint(['shop_id'], ['shops.id'], ),
        sa.PrimaryKeyConstraint('complaint_id', 'id'),
        sa.UniqueConstraint('request_id')
    )
    with op.batch_alter_table('shop_work', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_shop_work_shop_id'), ['shop_id'], unique=False)

    op.create_table('task_agencies',
        sa.Column('task_id', sa.Integer(), nullable=False),
        sa.Column('agency_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['agency_id'], ['agencies.id'], ),
        sa.ForeignKeyConstraint(['task_id'], ['shop_tasks.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('task_id', 'agency_id')
    )
    with op.batch_alter_table('task_agencies', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_task_agencies_agency_id'), ['agency_id'], unique=False)

    op.create_table('task_events',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('task_id', sa.Integer(), nullable=False),
        sa.Column('from_shop_id', sa.Integer(), nullable=True),
        sa.Column('to_shop_id', sa.Integer(), nullable=False),
        sa.Column('previous_status', sa.String(), nullable=True),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("previous_status in ('open','in_progress','completed')"),
        sa.CheckConstraint("status in ('open','in_progress','completed')"),
        sa.ForeignKeyConstraint(['from_shop_id'], ['shops.id'], ),
        sa.ForeignKeyConstraint(['task_id'], ['shop_tasks.id'], ),
        sa.ForeignKeyConstraint(['to_shop_id'], ['shops.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('task_events', schema=None) as batch_op:
        batch_op.create_index('ix_event_history', ['task_id', 'id'], unique=False)
        batch_op.create_index(batch_op.f('ix_task_events_from_shop_id'), ['from_shop_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_task_events_to_shop_id'), ['to_shop_id'], unique=False)

    op.create_table('photos',
        sa.Column('complaint_id', sa.Integer(), nullable=False),
        sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('category', sa.String(), nullable=False),
        sa.Column('filename', sa.String(), nullable=False),
        sa.Column('width', sa.Integer(), nullable=False),
        sa.Column('height', sa.Integer(), nullable=False),
        sa.Column('image', sa.LargeBinary(), nullable=False),
        sa.Column('work_id', sa.Integer(), nullable=True),
        sa.Column('caption', sa.String(), nullable=False),
        sa.Column('stage', sa.String(), nullable=False),
        sa.Column('included', sa.Boolean(create_constraint=True), nullable=False),
        sa.CheckConstraint("category in ('complaint','plant_action')"),
        sa.CheckConstraint("stage in ('before','after','other')"),
        sa.CheckConstraint("work_id IS NULL OR category = 'plant_action'"),
        sa.CheckConstraint('width > 0 AND height > 0'),
        sa.ForeignKeyConstraint(['complaint_id', 'work_id'], ['shop_work.complaint_id', 'shop_work.id'], ),
        sa.ForeignKeyConstraint(['complaint_id'], ['complaints.id'], ),
        sa.PrimaryKeyConstraint('complaint_id', 'id')
    )
    op.create_table('photo_selections',
        sa.Column('complaint_id', sa.Integer(), nullable=False),
        sa.Column('work_id', sa.Integer(), nullable=False),
        sa.Column('photo_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['complaint_id', 'photo_id'], ['photos.complaint_id', 'photos.id'], ),
        sa.ForeignKeyConstraint(['complaint_id', 'work_id'], ['shop_work.complaint_id', 'shop_work.id'], ),
        sa.PrimaryKeyConstraint('complaint_id', 'work_id', 'photo_id')
    )



# Explicit order for the revision-0001 dependency graph. All old foreign keys
# remain enabled while SQLite renames the tables and their references.
TABLES = (
    "administrative_reasons", "agencies", "aggregates", "dealerships",
    "failure_modes", "plants", "shops", "vehicle_models", "workbooks",
    "car_lines", "import_runs", "shop_models", "vehicles", "complaints",
    "complaint_classifications", "investigations", "one_pagers", "shop_tasks",
    "source_records", "vehicle_marks", "review_candidates", "shop_work",
    "task_agencies", "task_events", "photos", "photo_selections",
)

MASTER_TABLES = (
    "administrative_reasons", "agencies", "aggregates", "dealerships",
    "failure_modes", "plants", "shops", "vehicle_models", "car_lines",
)

REFERENCES = {
    "shop_models": {"model": ("model_id", "vehicle_models"), "shop": ("shop_id", "shops")},
    "vehicles": {"model": ("model_id", "vehicle_models"), "plant": ("plant_id", "plants")},
    "complaints": {
        "model_exception": ("model_exception_id", "vehicle_models"),
        "car_line": ("car_line_id", "car_lines"),
        "aggregate": ("aggregate_id", "aggregates"),
        "reason": ("reason_id", "administrative_reasons"),
        "dealership_id": ("dealership_id", "dealerships"),
    },
    "complaint_classifications": {"failure_mode": ("failure_mode_id", "failure_modes")},
    "investigations": {"failure_mode": ("failure_mode_id", "failure_modes")},
    "shop_tasks": {"shop": ("shop_id", "shops")},
    "shop_work": {"shop": ("shop_id", "shops")},
    "task_agencies": {"agency": ("agency_id", "agencies")},
    "task_events": {"from_shop": ("from_shop_id", "shops"), "to_shop": ("to_shop_id", "shops")},
}


def insert_records(connection, table, records):
    if not records:
        return
    columns = list(records[0])
    names = ", ".join(f'"{column}"' for column in columns)
    placeholders = ", ".join("?" for _ in columns)
    connection.exec_driver_sql(f'INSERT INTO "{table}" ({names}) VALUES ({placeholders})',
                               [tuple(record[column] for column in columns) for record in records])


def rebuild_master(connection, table, maps):
    key_column = {"shops": "code", "dealerships": "id", "administrative_reasons": "description"}.get(table, "name")
    label_column = "description" if table == "administrative_reasons" else "name"
    rows = connection.exec_driver_sql(f'SELECT * FROM "_old_{table}" ORDER BY "{key_column}"').mappings()
    mapped = {}
    canonical = {}
    for row in rows:
        old_key = row[key_column]
        name = canonical_label(table, row[label_column])
        identity = label_key(name)
        if table == "dealerships":
            name, city = dealership_labels(row["name"], row["city"])
            identity = (label_key(name), label_key(city))

        if table == "failure_modes" and not name:
            # A blank was used by the old editor to explicitly clear a finding.
            mapped[old_key] = None
            continue

        record = canonical.get(identity)
        if record is None:
            record = {"id": old_key if table == "dealerships" else len(canonical) + 1,
                      label_column: name, "normalized_name": label_key(name)}
            if table == "shops":
                record["code"] = old_key
            elif table == "dealerships":
                record.update(city=city, normalized_city=label_key(city))
            elif table == "car_lines":
                record["default_shop_id"] = maps["shops"].get(row["default_shop"])
            elif table == "administrative_reasons":
                record["priority"] = reason_priority(name)
            canonical[identity] = record

        # Never silently consolidate incompatible routing or classifications.
        if table == "shops" and record["code"] != old_key:
            raise ValueError("Shop alias would merge distinct stable codes")
        if table == "car_lines" and record["default_shop_id"] != maps["shops"].get(row["default_shop"]):
            raise ValueError("Car line alias would merge distinct routing defaults")
        if table == "administrative_reasons" and record["priority"] != row["priority"]:
            raise ValueError(f"Priority changed unexpectedly for {old_key!r}")
        mapped[old_key] = record["id"]

    insert_records(connection, table, list(canonical.values()))
    maps[table] = mapped


def copy_table(connection, table, maps):
    references = REFERENCES.get(table)
    if references is None:
        # Copy workbook and photo BLOBs, source JSON, audit payloads and other
        # unaffected fields directly in SQLite, preserving exact storage.
        columns = ", ".join(f'"{row[1]}"' for row in connection.exec_driver_sql(f'PRAGMA table_info("{table}")'))
        connection.exec_driver_sql(f'INSERT INTO "{table}" ({columns}) SELECT {columns} FROM "_old_{table}"')
        return

    rows = []
    for old in connection.exec_driver_sql(f'SELECT * FROM "_old_{table}"').mappings():
        record = dict(old)
        for field, (target, parent) in references.items():
            value = record.pop(field)
            record[target] = maps[parent][value] if value is not None else None
        if table == "investigations":
            record["failure_mode_cleared"] = old["failure_mode"] is not None and record["failure_mode_id"] is None
        rows.append(record)

    if table == "shop_models":
        assignments = {}
        for row in rows:
            previous = assignments.setdefault(row["model_id"], row["shop_id"])
            if previous != row["shop_id"]:
                raise ValueError("Model alias would merge distinct shop mappings")
        rows = [{"model_id": model, "shop_id": shop} for model, shop in assignments.items()]
    elif table == "task_agencies":
        rows = [{"task_id": task, "agency_id": agency}
                for task, agency in sorted({(row["task_id"], row["agency_id"]) for row in rows})]

    insert_records(connection, table, rows)


def upgrade() -> None:
    connection = op.get_bind()
    if connection.dialect.name != "sqlite":
        raise RuntimeError("Revision 0002 migrates the deployed SQLite database")
    before = set(sa.inspect(connection).get_table_names())
    if before != set(TABLES) | {"alembic_version"}:
        raise RuntimeError("Unexpected tables in the revision-0001 schema")
    if connection.exec_driver_sql("PRAGMA foreign_key_check").first():
        raise RuntimeError("Repair existing foreign key violations before upgrading")

    for table in TABLES:
        op.rename_table(table, "_old_" + table)
        # Explicit index names are unique per SQLite database. Autoindexes
        # belong to their renamed tables and need no adjustment.
        for index in connection.exec_driver_sql(f'PRAGMA index_list("_old_{table}")').all():
            if index[3] == "c":
                connection.exec_driver_sql('DROP INDEX "' + index[1].replace('"', '""') + '"')

    create_schema()
    maps = {}
    for table in TABLES:
        if table in MASTER_TABLES:
            rebuild_master(connection, table, maps)
        else:
            copy_table(connection, table, maps)

    for table in reversed(TABLES):
        op.drop_table("_old_" + table)
    if connection.exec_driver_sql("PRAGMA foreign_key_check").first():
        raise RuntimeError("Foreign key violations after master key migration")


def downgrade() -> None:
    raise RuntimeError("Revision 0002 consolidates aliases. Restore the pre-upgrade backup to recover the original schema and master values.")
