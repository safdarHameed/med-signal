"""clinical domain schema

Creates patients, ICU stays, observations, data-quality and risk assessments,
alerts and alert audit events. Schema only; no data is loaded.

Revision ID: dbca514c24f4
Revises:
Create Date: 2026-11-13 13:41:22.450597+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "dbca514c24f4"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "patients",
        sa.Column("patient_identifier", sa.String(length=64), nullable=False),
        sa.Column("display_identifier", sa.String(length=64), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_patients")),
        sa.UniqueConstraint("display_identifier", name=op.f("uq_patients_display_identifier")),
        sa.UniqueConstraint("patient_identifier", name=op.f("uq_patients_patient_identifier")),
    )
    op.create_table(
        "icu_stays",
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("admission_identifier", sa.String(length=64), nullable=False),
        sa.Column("unit_name", sa.String(length=128), nullable=False),
        sa.Column("admission_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("discharge_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "discharge_time IS NULL OR discharge_time >= admission_time",
            name=op.f("ck_icu_stays_discharge_after_admission"),
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_icu_stays_patient_id_patients"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_icu_stays")),
        sa.UniqueConstraint("admission_identifier", name=op.f("uq_icu_stays_admission_identifier")),
        sa.UniqueConstraint("id", "patient_id", name="uq_icu_stays_id_patient_id"),
    )
    op.create_index(
        "ix_icu_stays_patient_id_admission_time",
        "icu_stays",
        ["patient_id", "admission_time"],
        unique=False,
    )
    op.create_index(op.f("ix_icu_stays_unit_name"), "icu_stays", ["unit_name"], unique=False)
    op.create_table(
        "data_quality_assessments",
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("icu_stay_id", sa.Uuid(), nullable=True),
        sa.Column("assessment_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "freshness_status",
            sa.Enum(
                "PASS",
                "WARNING",
                "FAIL",
                "NOT_ASSESSED",
                name="freshness_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="NOT_ASSESSED",
            nullable=False,
        ),
        sa.Column(
            "completeness_status",
            sa.Enum(
                "PASS",
                "WARNING",
                "FAIL",
                "NOT_ASSESSED",
                name="completeness_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="NOT_ASSESSED",
            nullable=False,
        ),
        sa.Column(
            "plausibility_status",
            sa.Enum(
                "PASS",
                "WARNING",
                "FAIL",
                "NOT_ASSESSED",
                name="plausibility_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="NOT_ASSESSED",
            nullable=False,
        ),
        sa.Column(
            "consistency_status",
            sa.Enum(
                "PASS",
                "WARNING",
                "FAIL",
                "NOT_ASSESSED",
                name="consistency_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="NOT_ASSESSED",
            nullable=False,
        ),
        sa.Column("reliability_score", sa.Double(), nullable=True),
        sa.Column(
            "findings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("method_name", sa.String(length=128), nullable=True),
        sa.Column("method_version", sa.String(length=64), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "reliability_score IS NULL OR (reliability_score >= 0 AND reliability_score <= 1)",
            name=op.f("ck_data_quality_assessments_reliability_score_range"),
        ),
        sa.ForeignKeyConstraint(
            ["icu_stay_id", "patient_id"],
            ["icu_stays.id", "icu_stays.patient_id"],
            name="fk_data_quality_assessments_icu_stay_patient",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_data_quality_assessments_patient_id_patients"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_data_quality_assessments")),
    )
    op.create_index(
        "ix_dq_assessments_icu_stay_id", "data_quality_assessments", ["icu_stay_id"], unique=False
    )
    op.create_index(
        "ix_dq_assessments_patient_assessment_time",
        "data_quality_assessments",
        ["patient_id", "assessment_time"],
        unique=False,
    )
    op.create_table(
        "observations",
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("icu_stay_id", sa.Uuid(), nullable=True),
        sa.Column(
            "observation_type",
            sa.Enum(
                "HEART_RATE",
                "RESPIRATORY_RATE",
                "OXYGEN_SATURATION",
                "SYSTOLIC_BLOOD_PRESSURE",
                "DIASTOLIC_BLOOD_PRESSURE",
                "MEAN_ARTERIAL_PRESSURE",
                "TEMPERATURE",
                name="observation_type",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("numeric_value", sa.Double(), nullable=False),
        sa.Column("unit", sa.String(length=32), nullable=False),
        sa.Column("charted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("source_reference", sa.String(length=128), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["icu_stay_id", "patient_id"],
            ["icu_stays.id", "icu_stays.patient_id"],
            name="fk_observations_icu_stay_patient",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_observations_patient_id_patients"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_observations")),
    )
    op.create_index(
        "ix_observations_patient_type_charted_at",
        "observations",
        ["patient_id", "observation_type", "charted_at"],
        unique=False,
    )
    op.create_index(
        "ix_observations_stay_charted_at",
        "observations",
        ["icu_stay_id", "charted_at"],
        unique=False,
    )
    op.create_index(
        "ix_observations_stay_type_charted_at",
        "observations",
        ["icu_stay_id", "observation_type", "charted_at"],
        unique=False,
    )
    op.create_table(
        "risk_assessments",
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("icu_stay_id", sa.Uuid(), nullable=True),
        sa.Column("assessment_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "risk_level",
            sa.Enum(
                "LOW",
                "MODERATE",
                "HIGH",
                "UNKNOWN",
                name="risk_level",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("risk_score", sa.Double(), nullable=True),
        sa.Column("prediction_horizon_minutes", sa.Integer(), nullable=True),
        sa.Column("model_name", sa.String(length=128), nullable=True),
        sa.Column("model_version", sa.String(length=64), nullable=True),
        sa.Column(
            "contributing_factors",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "prediction_horizon_minutes IS NULL OR prediction_horizon_minutes > 0",
            name=op.f("ck_risk_assessments_prediction_horizon_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["icu_stay_id", "patient_id"],
            ["icu_stays.id", "icu_stays.patient_id"],
            name="fk_risk_assessments_icu_stay_patient",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_risk_assessments_patient_id_patients"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_risk_assessments")),
    )
    op.create_index(
        "ix_risk_assessments_icu_stay_id", "risk_assessments", ["icu_stay_id"], unique=False
    )
    op.create_index(
        "ix_risk_assessments_patient_assessment_time",
        "risk_assessments",
        ["patient_id", "assessment_time"],
        unique=False,
    )
    op.create_table(
        "alerts",
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("icu_stay_id", sa.Uuid(), nullable=True),
        sa.Column(
            "alert_type",
            sa.Enum(
                "URGENT_CLINICAL_REVIEW",
                "MEASUREMENT_VERIFICATION",
                "OBSERVATION_UPDATE_REQUIRED",
                "INFORMATIONAL",
                name="alert_type",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column(
            "priority",
            sa.Enum(
                "CRITICAL",
                "HIGH",
                "MEDIUM",
                "LOW",
                name="alert_priority",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "NEW",
                "ACKNOWLEDGED",
                "RESOLVED",
                "DISMISSED",
                name="alert_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="NEW",
            nullable=False,
        ),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("risk_assessment_id", sa.Uuid(), nullable=True),
        sa.Column("data_quality_assessment_id", sa.Uuid(), nullable=True),
        sa.Column("triggered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status <> 'NEW' OR (acknowledged_at IS NULL AND resolved_at IS NULL)",
            name=op.f("ck_alerts_new_has_no_lifecycle_times"),
        ),
        sa.CheckConstraint(
            "status <> 'RESOLVED' OR resolved_at IS NOT NULL",
            name=op.f("ck_alerts_resolved_has_resolved_at"),
        ),
        sa.CheckConstraint(
            "acknowledged_at IS NULL OR acknowledged_at >= triggered_at",
            name=op.f("ck_alerts_acknowledged_after_triggered"),
        ),
        sa.CheckConstraint(
            "resolved_at IS NULL OR resolved_at >= triggered_at",
            name=op.f("ck_alerts_resolved_after_triggered"),
        ),
        sa.ForeignKeyConstraint(
            ["data_quality_assessment_id"],
            ["data_quality_assessments.id"],
            name=op.f("fk_alerts_data_quality_assessment_id_data_quality_assessments"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["icu_stay_id", "patient_id"],
            ["icu_stays.id", "icu_stays.patient_id"],
            name="fk_alerts_icu_stay_patient",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_alerts_patient_id_patients"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["risk_assessment_id"],
            ["risk_assessments.id"],
            name=op.f("fk_alerts_risk_assessment_id_risk_assessments"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_alerts")),
    )
    op.create_index(
        op.f("ix_alerts_data_quality_assessment_id"),
        "alerts",
        ["data_quality_assessment_id"],
        unique=False,
    )
    op.create_index("ix_alerts_icu_stay_id", "alerts", ["icu_stay_id"], unique=False)
    op.create_index(
        "ix_alerts_patient_triggered_at", "alerts", ["patient_id", "triggered_at"], unique=False
    )
    op.create_index(
        op.f("ix_alerts_risk_assessment_id"), "alerts", ["risk_assessment_id"], unique=False
    )
    op.create_index(
        "ix_alerts_status_priority_triggered_at",
        "alerts",
        ["status", "priority", "triggered_at"],
        unique=False,
    )
    op.create_index("ix_alerts_triggered_at", "alerts", ["triggered_at"], unique=False)
    op.create_table(
        "data_quality_assessment_observations",
        sa.Column("assessment_id", sa.Uuid(), nullable=False),
        sa.Column("observation_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["assessment_id"],
            ["data_quality_assessments.id"],
            name=op.f(
                "fk_data_quality_assessment_observations_assessment_id_data_quality_assessments"
            ),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["observation_id"],
            ["observations.id"],
            name=op.f("fk_data_quality_assessment_observations_observation_id_observations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "assessment_id", "observation_id", name=op.f("pk_data_quality_assessment_observations")
        ),
    )
    op.create_index(
        op.f("ix_data_quality_assessment_observations_observation_id"),
        "data_quality_assessment_observations",
        ["observation_id"],
        unique=False,
    )
    op.create_table(
        "alert_events",
        sa.Column("alert_id", sa.Uuid(), nullable=False),
        sa.Column(
            "event_type",
            sa.Enum(
                "CREATED",
                "ACKNOWLEDGED",
                "RESOLVED",
                "DISMISSED",
                "REOPENED",
                "NOTE_ADDED",
                name="alert_event_type",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["alert_id"],
            ["alerts.id"],
            name=op.f("fk_alert_events_alert_id_alerts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_alert_events")),
    )
    op.create_index(
        "ix_alert_events_alert_occurred_at",
        "alert_events",
        ["alert_id", "occurred_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_alert_events_alert_occurred_at", table_name="alert_events")
    op.drop_table("alert_events")
    op.drop_index(
        op.f("ix_data_quality_assessment_observations_observation_id"),
        table_name="data_quality_assessment_observations",
    )
    op.drop_table("data_quality_assessment_observations")
    op.drop_index("ix_alerts_triggered_at", table_name="alerts")
    op.drop_index("ix_alerts_status_priority_triggered_at", table_name="alerts")
    op.drop_index(op.f("ix_alerts_risk_assessment_id"), table_name="alerts")
    op.drop_index("ix_alerts_patient_triggered_at", table_name="alerts")
    op.drop_index("ix_alerts_icu_stay_id", table_name="alerts")
    op.drop_index(op.f("ix_alerts_data_quality_assessment_id"), table_name="alerts")
    op.drop_table("alerts")
    op.drop_index("ix_risk_assessments_patient_assessment_time", table_name="risk_assessments")
    op.drop_index("ix_risk_assessments_icu_stay_id", table_name="risk_assessments")
    op.drop_table("risk_assessments")
    op.drop_index("ix_observations_stay_type_charted_at", table_name="observations")
    op.drop_index("ix_observations_stay_charted_at", table_name="observations")
    op.drop_index("ix_observations_patient_type_charted_at", table_name="observations")
    op.drop_table("observations")
    op.drop_index(
        "ix_dq_assessments_patient_assessment_time", table_name="data_quality_assessments"
    )
    op.drop_index("ix_dq_assessments_icu_stay_id", table_name="data_quality_assessments")
    op.drop_table("data_quality_assessments")
    op.drop_index(op.f("ix_icu_stays_unit_name"), table_name="icu_stays")
    op.drop_index("ix_icu_stays_patient_id_admission_time", table_name="icu_stays")
    op.drop_table("icu_stays")
    op.drop_table("patients")
