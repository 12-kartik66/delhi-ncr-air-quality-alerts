"""Create the initial tables (SPEC section 9)

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

UTC_TS = sa.DateTime(timezone=True)


def station_fk() -> sa.Column:
    return sa.Column("station_id", sa.Integer, sa.ForeignKey("stations.id"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "stations",
        # OpenAQ's own location ID, so we never generate one.
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("city", sa.Text, nullable=False),
        sa.Column("lat", sa.Float, nullable=False),
        sa.Column("lon", sa.Float, nullable=False),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
    )
    op.create_table(
        "readings",
        station_fk(),
        sa.Column("ts_utc", UTC_TS, nullable=False),
        sa.Column("pm25", sa.Float, comment="Cleaned value in µg/m³. NULL if rejected."),
        sa.Column("raw_value", sa.Float, comment="Value exactly as received."),
        sa.Column("quality_flag", sa.Text, comment="Why a value was rejected or flagged."),
        sa.PrimaryKeyConstraint("station_id", "ts_utc"),
    )
    op.create_table(
        "weather_forecasts",
        station_fk(),
        sa.Column("valid_ts_utc", UTC_TS, nullable=False),
        sa.Column("lead_days", sa.SmallInteger, nullable=False),
        sa.Column("values", JSONB, nullable=False),
        sa.PrimaryKeyConstraint("station_id", "valid_ts_utc", "lead_days"),
    )
    op.create_table(
        "forecasts",
        station_fk(),
        sa.Column("target_date", sa.Date, nullable=False, comment="Day in Asia/Kolkata."),
        sa.Column("model_version", sa.Text, nullable=False),
        sa.Column("p10", sa.Float, nullable=False),
        sa.Column("p50", sa.Float, nullable=False),
        sa.Column("p90", sa.Float, nullable=False),
        sa.Column("stale", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("actual", sa.Float, comment="Filled in once the target day is over."),
        # Not in the original spec. They prove the forecast came before the result.
        sa.Column("issued_at", UTC_TS, nullable=False, server_default=sa.func.now()),
        sa.Column("data_cutoff", UTC_TS, nullable=False),
        sa.PrimaryKeyConstraint("station_id", "target_date", "model_version"),
        sa.CheckConstraint("p10 <= p50 AND p50 <= p90", name="ck_forecasts_quantile_order"),
    )
    op.create_table(
        "subscribers",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("channel", sa.Text, nullable=False),
        sa.Column("address", sa.Text, comment="Deleted (NULL) when someone unsubscribes."),
        station_fk(),
        sa.Column("level", sa.Text, nullable=False),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.CheckConstraint("level IN ('likely', 'possible')", name="ck_subscribers_level"),
    )
    op.create_table(
        "alerts",
        sa.Column("subscriber_id", sa.Integer, sa.ForeignKey("subscribers.id"), nullable=False),
        station_fk(),
        sa.Column("target_date", sa.Date, nullable=False, comment="Day in Asia/Kolkata."),
        sa.Column("status", sa.Text, nullable=False, server_default="pending"),
        sa.Column("attempts", sa.SmallInteger, nullable=False, server_default="0"),
        sa.Column("sent_at", UTC_TS),
        # The database itself blocks a second alert for the same day.
        sa.PrimaryKeyConstraint("subscriber_id", "station_id", "target_date"),
        sa.CheckConstraint("status IN ('pending', 'sent', 'failed')", name="ck_alerts_status"),
    )


def downgrade() -> None:
    for table in (
        "alerts",
        "subscribers",
        "forecasts",
        "weather_forecasts",
        "readings",
        "stations",
    ):
        op.drop_table(table)
