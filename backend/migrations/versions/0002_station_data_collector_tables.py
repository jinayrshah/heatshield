"""station data collector tables

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-01

Tables for the A4 data collector: stations, observations, forecast_archive.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('forecast_archive',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('source', sa.String(length=32), nullable=False),
    sa.Column('cell_lat', sa.Float(), nullable=False),
    sa.Column('cell_lon', sa.Float(), nullable=False),
    sa.Column('issued_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('valid_time', sa.DateTime(timezone=True), nullable=False),
    sa.Column('lead_hours', sa.Integer(), nullable=True),
    sa.Column('temperature_2m', sa.Float(), nullable=True),
    sa.Column('relative_humidity_2m', sa.Float(), nullable=True),
    sa.Column('surface_pressure', sa.Float(), nullable=True),
    sa.Column('wind_speed_10m', sa.Float(), nullable=True),
    sa.Column('shortwave_radiation', sa.Float(), nullable=True),
    sa.Column('direct_radiation', sa.Float(), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('source', 'cell_lat', 'cell_lon', 'issued_at', 'valid_time', name='uq_forecast_archive')
    )
    with op.batch_alter_table('forecast_archive', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_forecast_archive_valid_time'), ['valid_time'], unique=False)

    op.create_table('stations',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('source', sa.String(length=16), nullable=False),
    sa.Column('code', sa.String(length=16), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('lat', sa.Float(), nullable=False),
    sa.Column('lon', sa.Float(), nullable=False),
    sa.Column('ward', sa.String(length=8), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('observations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('station_id', sa.String(length=32), nullable=False),
    sa.Column('time_utc', sa.DateTime(timezone=True), nullable=False),
    sa.Column('air_c', sa.Float(), nullable=True),
    sa.Column('rh_pct', sa.Float(), nullable=True),
    sa.Column('wind_ms', sa.Float(), nullable=True),
    sa.Column('solar_wm2', sa.Float(), nullable=True),
    sa.Column('pressure_hpa', sa.Float(), nullable=True),
    sa.Column('flags', sa.String(length=120), nullable=False),
    sa.Column('raw', sa.JSON(), nullable=False),
    sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['station_id'], ['stations.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('station_id', 'time_utc', name='uq_observation_station_time')
    )
    with op.batch_alter_table('observations', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_observations_station_id'), ['station_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_observations_time_utc'), ['time_utc'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('observations', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_observations_time_utc'))
        batch_op.drop_index(batch_op.f('ix_observations_station_id'))

    op.drop_table('observations')
    op.drop_table('stations')
    with op.batch_alter_table('forecast_archive', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_forecast_archive_valid_time'))

    op.drop_table('forecast_archive')
