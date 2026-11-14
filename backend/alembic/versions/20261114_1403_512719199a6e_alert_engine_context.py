"""alert engine context

Reuses the existing alerts / alert_events tables for the Phase 11 alert engine:
adds category, source dataset, rule id/version, episode key (unique per stay), evidence
state and evidence JSON, and condition last-met / cleared times; adds alert type
OBSERVATION_REVIEW and event type CONDITION_CLEARED.

Existing (seeded) alerts are preserved: source_dataset is backfilled from the patient,
category from the legacy alert type (INFORMATIONAL stays uncategorised). No row is deleted.

Revision ID: 512719199a6e
Revises: ac48b99d14d7
Create Date: 2026-11-14 14:03:53.823413+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "512719199a6e"
down_revision: str | Sequence[str] | None = "ac48b99d14d7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_TYPES = (
    "URGENT_CLINICAL_REVIEW",
    "MEASUREMENT_VERIFICATION",
    "OBSERVATION_UPDATE_REQUIRED",
    "INFORMATIONAL",
)
NEW_TYPES = (*OLD_TYPES[:1], "OBSERVATION_REVIEW", *OLD_TYPES[1:])
OLD_EVENTS = ("CREATED", "ACKNOWLEDGED", "RESOLVED", "DISMISSED", "REOPENED", "NOTE_ADDED")
NEW_EVENTS = (*OLD_EVENTS, "CONDITION_CLEARED")


def _check(table: str, name: str, column: str, values: tuple[str, ...]) -> None:
    op.drop_constraint(op.f(name), table, type_="check")
    allowed = ", ".join(repr(v) for v in values)
    op.create_check_constraint(op.f(name), table, f"{column} IN ({allowed})")


def upgrade() -> None:
    _check("alerts", "ck_alerts_alert_type", "alert_type", NEW_TYPES)
    _check("alert_events", "ck_alert_events_alert_event_type", "event_type", NEW_EVENTS)
    op.add_column(
        "alerts",
        sa.Column(
            "category",
            sa.Enum(
                "CLINICAL_OBSERVATION",
                "DATA_VERIFICATION",
                name="alert_category",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=True,
        ),
    )
    op.add_column(
        "alerts",
        sa.Column(
            "source_dataset",
            sa.Enum(
                "SYNTHETIC_DEMO",
                "MIMIC_IV_DEMO",
                "VIRTUAL_HOSPITAL",
                "UNSPECIFIED",
                name="source_dataset",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="UNSPECIFIED",
            nullable=False,
        ),
    )
    op.add_column("alerts", sa.Column("rule_id", sa.String(length=64), nullable=True))
    op.add_column("alerts", sa.Column("rule_version", sa.String(length=32), nullable=True))
    op.add_column("alerts", sa.Column("episode_key", sa.String(length=200), nullable=True))
    op.add_column(
        "alerts",
        sa.Column(
            "evidence_state",
            sa.Enum(
                "CLINICAL_CONCERN",
                "MEASUREMENT_NEEDS_VERIFICATION",
                "INSUFFICIENT_INFORMATION",
                "DATA_PROBLEM",
                name="evidence_state",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=True,
        ),
    )
    op.add_column(
        "alerts",
        sa.Column(
            "evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "alerts", sa.Column("condition_last_met_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "alerts", sa.Column("condition_cleared_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index(
        "ix_alerts_source_category_status",
        "alerts",
        ["source_dataset", "category", "status"],
        unique=False,
    )
    op.create_unique_constraint("uq_alerts_stay_episode", "alerts", ["icu_stay_id", "episode_key"])
    op.execute(
        "UPDATE alerts AS a SET source_dataset = p.source_dataset "
        "FROM patients AS p WHERE p.id = a.patient_id"
    )
    op.execute(
        "UPDATE alerts SET category = CASE alert_type "
        "WHEN 'URGENT_CLINICAL_REVIEW' THEN 'CLINICAL_OBSERVATION' "
        "WHEN 'MEASUREMENT_VERIFICATION' THEN 'DATA_VERIFICATION' "
        "WHEN 'OBSERVATION_UPDATE_REQUIRED' THEN 'DATA_VERIFICATION' END"
    )


def downgrade() -> None:
    bind = op.get_bind()
    n = bind.execute(
        sa.text(
            "SELECT count(*) FROM alerts WHERE alert_type = 'OBSERVATION_REVIEW' "
            "OR id IN (SELECT alert_id FROM alert_events WHERE event_type = 'CONDITION_CLEARED')"
        )
    ).scalar_one()
    if n:
        raise RuntimeError("Alert-engine alerts exist; remove them before downgrading.")
    op.drop_constraint("uq_alerts_stay_episode", "alerts", type_="unique")
    op.drop_index("ix_alerts_source_category_status", table_name="alerts")
    op.drop_column("alerts", "condition_cleared_at")
    op.drop_column("alerts", "condition_last_met_at")
    op.drop_column("alerts", "evidence")
    op.drop_column("alerts", "evidence_state")
    op.drop_column("alerts", "episode_key")
    op.drop_column("alerts", "rule_version")
    op.drop_column("alerts", "rule_id")
    op.drop_column("alerts", "source_dataset")
    op.drop_column("alerts", "category")
    _check("alert_events", "ck_alert_events_alert_event_type", "event_type", OLD_EVENTS)
    _check("alerts", "ck_alerts_alert_type", "alert_type", OLD_TYPES)
