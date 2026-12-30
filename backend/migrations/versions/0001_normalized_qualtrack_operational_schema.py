"""Normalized QualTrack operational schema

Revision ID: 0001
Revises:
Create Date: 2026-12-28 10:43:53.364541

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0001'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('administrative_reasons',
        sa.Column('description', sa.String(), nullable=False),
        sa.Column('priority', sa.String(), nullable=True),
        sa.CheckConstraint("priority in ('early_failure', 'repetitive', 'safety')"),
        sa.PrimaryKeyConstraint('description')
    )
    op.create_table('agencies',
        sa.Column('name', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('name')
    )
    op.create_table('aggregates',
        sa.Column('name', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('name')
    )
    op.create_table('dealerships',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('city', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name', 'city')
    )
    op.create_table('failure_modes',
        sa.Column('name', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('name')
    )
    op.create_table('plants',
        sa.Column('name', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('name')
    )
    op.create_table('shops',
        sa.Column('code', sa.String(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('code'),
        sa.UniqueConstraint('name')
    )
    op.bulk_insert(sa.table("shops", sa.column("code", sa.String()), sa.column("name", sa.String())), [
        {"code": "punch_altroz", "name": "Altroz / Punch"},
        {"code": "harrier_safari", "name": "Harrier / Safari"},
        {"code": "nexon", "name": "Nexon"},
        {"code": "curvv", "name": "Curvv"},
        {"code": "tiago_tigor", "name": "Tiago / Tigor"},
        {"code": "sierra", "name": "Sierra"},
    ])
    op.create_table('vehicle_models',
        sa.Column('name', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('name')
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
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('default_shop', sa.String(), nullable=True),
        sa.ForeignKeyConstraint(['default_shop'], ['shops.code'], ),
        sa.PrimaryKeyConstraint('name')
    )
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
        sa.Column('model', sa.String(), nullable=False),
        sa.Column('shop', sa.String(), nullable=False),
        sa.ForeignKeyConstraint(['model'], ['vehicle_models.name'], ),
        sa.ForeignKeyConstraint(['shop'], ['shops.code'], ),
        sa.PrimaryKeyConstraint('model')
    )
    with op.batch_alter_table('shop_models', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_shop_models_shop'), ['shop'], unique=False)

    op.create_table('vehicles',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('vin', sa.String(), nullable=True),
        sa.Column('model', sa.String(), nullable=True),
        sa.Column('plant', sa.String(), nullable=True),
        sa.Column('production_year', sa.Integer(), nullable=True),
        sa.Column('production_month', sa.Integer(), nullable=True),
        sa.Column('sale_date', sa.Date(), nullable=True),
        sa.CheckConstraint('length(vin) = 17 AND vin = upper(vin)'),
        sa.CheckConstraint('production_month between 1 and 12 AND production_year is not null OR production_month is null'),
        sa.CheckConstraint('production_year between 1000 and 9999'),
        sa.ForeignKeyConstraint(['model'], ['vehicle_models.name'], ),
        sa.ForeignKeyConstraint(['plant'], ['plants.name'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('vin')
    )
    with op.batch_alter_table('vehicles', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_vehicles_model'), ['model'], unique=False)

    op.create_table('complaints',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('vehicle_id', sa.Integer(), nullable=False),
        sa.Column('model_exception', sa.String(), nullable=True),
        sa.Column('car_line', sa.String(), nullable=True),
        sa.Column('aggregate', sa.String(), nullable=True),
        sa.Column('reason', sa.String(), nullable=True),
        sa.Column('dealership_id', sa.Integer(), nullable=True),
        sa.Column('complaint', sa.String(), nullable=False),
        sa.Column('escalated_on', sa.Date(), nullable=True),
        sa.Column('mileage_km', sa.Double(), nullable=True),
        sa.Column('vehicle_age_days', sa.Integer(), nullable=True),
        sa.Column('external_id', sa.String(), nullable=True),
        sa.CheckConstraint('length(trim(complaint)) > 0'),
        sa.CheckConstraint('mileage_km >= 0'),
        sa.CheckConstraint('vehicle_age_days >= 0'),
        sa.ForeignKeyConstraint(['aggregate'], ['aggregates.name'], ),
        sa.ForeignKeyConstraint(['car_line'], ['car_lines.name'], ),
        sa.ForeignKeyConstraint(['dealership_id'], ['dealerships.id'], ),
        sa.ForeignKeyConstraint(['model_exception'], ['vehicle_models.name'], ),
        sa.ForeignKeyConstraint(['reason'], ['administrative_reasons.description'], ),
        sa.ForeignKeyConstraint(['vehicle_id'], ['vehicles.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('complaints', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_complaints_escalated_on'), ['escalated_on'], unique=False)
        batch_op.create_index(batch_op.f('ix_complaints_external_id'), ['external_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_complaints_vehicle_id'), ['vehicle_id'], unique=False)

    op.create_table('complaint_classifications',
        sa.Column('complaint_id', sa.Integer(), nullable=False),
        sa.Column('failure_mode', sa.String(), nullable=True),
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
        sa.ForeignKeyConstraint(['failure_mode'], ['failure_modes.name'], ),
        sa.PrimaryKeyConstraint('complaint_id')
    )
    with op.batch_alter_table('complaint_classifications', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_complaint_classifications_failure_mode'), ['failure_mode'], unique=False)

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
        sa.Column('failure_mode', sa.String(), nullable=True),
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
        sa.ForeignKeyConstraint(['complaint_id'], ['complaints.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['failure_mode'], ['failure_modes.name'], ),
        sa.PrimaryKeyConstraint('complaint_id', 'origin')
    )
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
        sa.Column('shop', sa.String(), nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("status in ('open','in_progress','completed')"),
        sa.CheckConstraint('version > 0'),
        sa.ForeignKeyConstraint(['complaint_id'], ['complaints.id'], ),
        sa.ForeignKeyConstraint(['shop'], ['shops.code'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('complaint_id')
    )
    with op.batch_alter_table('shop_tasks', schema=None) as batch_op:
        batch_op.create_index('ix_tasks_queue', ['shop', 'status'], unique=False)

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
        sa.Column('shop', sa.String(), nullable=False),
        sa.Column('author', sa.String(), nullable=False),
        sa.Column('changes', sa.JSON(), nullable=False),
        sa.Column('previous_values', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['complaint_id'], ['shop_tasks.complaint_id'], ),
        sa.ForeignKeyConstraint(['shop'], ['shops.code'], ),
        sa.PrimaryKeyConstraint('complaint_id', 'id'),
        sa.UniqueConstraint('request_id')
    )
    op.create_table('task_agencies',
        sa.Column('task_id', sa.Integer(), nullable=False),
        sa.Column('agency', sa.String(), nullable=False),
        sa.ForeignKeyConstraint(['agency'], ['agencies.name'], ),
        sa.ForeignKeyConstraint(['task_id'], ['shop_tasks.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('task_id', 'agency')
    )
    with op.batch_alter_table('task_agencies', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_task_agencies_agency'), ['agency'], unique=False)

    op.create_table('task_events',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('task_id', sa.Integer(), nullable=False),
        sa.Column('from_shop', sa.String(), nullable=True),
        sa.Column('to_shop', sa.String(), nullable=False),
        sa.Column('previous_status', sa.String(), nullable=True),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("previous_status in ('open','in_progress','completed')"),
        sa.CheckConstraint("status in ('open','in_progress','completed')"),
        sa.ForeignKeyConstraint(['from_shop'], ['shops.code'], ),
        sa.ForeignKeyConstraint(['task_id'], ['shop_tasks.id'], ),
        sa.ForeignKeyConstraint(['to_shop'], ['shops.code'], ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('task_events', schema=None) as batch_op:
        batch_op.create_index('ix_event_history', ['task_id', 'id'], unique=False)
        batch_op.create_index(batch_op.f('ix_task_events_from_shop'), ['from_shop'], unique=False)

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


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('photo_selections')
    op.drop_table('photos')
    with op.batch_alter_table('task_events', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_task_events_from_shop'))
        batch_op.drop_index('ix_event_history')

    op.drop_table('task_events')
    with op.batch_alter_table('task_agencies', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_task_agencies_agency'))

    op.drop_table('task_agencies')
    op.drop_table('shop_work')
    with op.batch_alter_table('review_candidates', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_review_candidates_complaint_id'))

    op.drop_table('review_candidates')
    op.drop_table('vehicle_marks')
    with op.batch_alter_table('source_records', schema=None) as batch_op:
        batch_op.drop_index('ix_source_review')
        batch_op.drop_index(batch_op.f('ix_source_records_fingerprint'))

    op.drop_table('source_records')
    with op.batch_alter_table('shop_tasks', schema=None) as batch_op:
        batch_op.drop_index('ix_tasks_queue')

    op.drop_table('shop_tasks')
    op.drop_table('one_pagers')
    op.drop_table('investigations')
    with op.batch_alter_table('complaint_classifications', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_complaint_classifications_failure_mode'))

    op.drop_table('complaint_classifications')
    with op.batch_alter_table('complaints', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_complaints_vehicle_id'))
        batch_op.drop_index(batch_op.f('ix_complaints_external_id'))
        batch_op.drop_index(batch_op.f('ix_complaints_escalated_on'))

    op.drop_table('complaints')
    with op.batch_alter_table('vehicles', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_vehicles_model'))

    op.drop_table('vehicles')
    with op.batch_alter_table('shop_models', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_shop_models_shop'))

    op.drop_table('shop_models')
    with op.batch_alter_table('import_runs', schema=None) as batch_op:
        batch_op.drop_index('ix_runs_reuse')

    op.drop_table('import_runs')
    op.drop_table('car_lines')
    op.drop_table('workbooks')
    op.drop_table('vehicle_models')
    op.drop_table('shops')
    op.drop_table('plants')
    op.drop_table('failure_modes')
    op.drop_table('dealerships')
    op.drop_table('aggregates')
    op.drop_table('agencies')
    op.drop_table('administrative_reasons')
