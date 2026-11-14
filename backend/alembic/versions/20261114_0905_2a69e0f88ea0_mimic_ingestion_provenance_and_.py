"""mimic ingestion provenance and treatment events

Adds source provenance to patients, ICU stays and observations, and the new
treatment_events table. Existing rows are preserved and backfilled:
  * patients with identifier 'SYN-%' and observations with source 'synthetic%' are
    labelled SYNTHETIC_DEMO; everything else pre-existing is UNSPECIFIED;
  * ICU stays inherit their patient's dataset.
No data is deleted.

Revision ID: 2a69e0f88ea0
Revises: dbca514c24f4
Create Date: 2026-11-14 09:05:18.660882+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2a69e0f88ea0"
down_revision: str | Sequence[str] | None = "dbca514c24f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


SOURCE_DATASETS = ("SYNTHETIC_DEMO", "MIMIC_IV_DEMO", "UNSPECIFIED")
MEASUREMENT_METHODS = ("NON_INVASIVE", "ARTERIAL", "MANUAL", "VENTILATOR", "OTHER", "UNKNOWN")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _add_source_dataset(table: str) -> None:
    # VARCHAR + named CHECK (same representation as other enums in this schema).
    op.add_column(
        table,
        sa.Column(
            "source_dataset", sa.String(length=40), server_default="UNSPECIFIED", nullable=False
        ),
    )
    op.create_check_constraint(
        op.f(f"ck_{table}_source_dataset"), table, _in("source_dataset", SOURCE_DATASETS)
    )


def upgrade() -> None:
    op.create_table(
        "treatment_events",
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("icu_stay_id", sa.Uuid(), nullable=True),
        sa.Column(
            "source_dataset",
            sa.Enum(
                "SYNTHETIC_DEMO",
                "MIMIC_IV_DEMO",
                "UNSPECIFIED",
                name="source_dataset",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="UNSPECIFIED",
            nullable=False,
        ),
        sa.Column("source_table", sa.String(length=64), nullable=False),
        sa.Column("source_row_identifier", sa.String(length=64), nullable=False),
        sa.Column("source_item_identifier", sa.String(length=32), nullable=False),
        sa.Column("source_order_identifier", sa.String(length=32), nullable=True),
        sa.Column("source_link_order_identifier", sa.String(length=32), nullable=True),
        sa.Column("medication_name", sa.String(length=128), nullable=False),
        sa.Column("administration_category", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=64), nullable=True),
        sa.Column("start_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("original_rate", sa.Double(), nullable=True),
        sa.Column("original_unit", sa.String(length=32), nullable=True),
        sa.Column("original_amount", sa.Double(), nullable=True),
        sa.Column("original_amount_unit", sa.String(length=32), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "end_time IS NULL OR end_time >= start_time",
            name=op.f("ck_treatment_events_end_after_start"),
        ),
        sa.ForeignKeyConstraint(
            ["icu_stay_id", "patient_id"],
            ["icu_stays.id", "icu_stays.patient_id"],
            name="fk_treatment_events_icu_stay_patient",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_treatment_events_patient_id_patients"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_treatment_events")),
        sa.UniqueConstraint(
            "source_dataset",
            "source_table",
            "source_row_identifier",
            name="uq_treatment_events_source_record",
        ),
    )
    op.create_index(
        "ix_treatment_events_patient_start",
        "treatment_events",
        ["patient_id", "start_time"],
        unique=False,
    )
    op.create_index(
        "ix_treatment_events_stay_start",
        "treatment_events",
        ["icu_stay_id", "start_time"],
        unique=False,
    )
    # --- patients -------------------------------------------------------------------
    _add_source_dataset("patients")
    op.add_column(
        "patients", sa.Column("source_patient_identifier", sa.String(length=64), nullable=True)
    )
    op.execute(
        "UPDATE patients SET source_dataset = 'SYNTHETIC_DEMO' "
        "WHERE patient_identifier LIKE 'SYN-%'"
    )
    op.create_unique_constraint(
        "uq_patients_source_dataset_source_patient_identifier",
        "patients",
        ["source_dataset", "source_patient_identifier"],
    )

    # --- icu_stays ------------------------------------------------------------------
    _add_source_dataset("icu_stays")
    op.add_column(
        "icu_stays", sa.Column("source_stay_identifier", sa.String(length=64), nullable=True)
    )
    op.add_column(
        "icu_stays", sa.Column("source_admission_identifier", sa.String(length=64), nullable=True)
    )
    op.execute(
        "UPDATE icu_stays AS s SET source_dataset = p.source_dataset "
        "FROM patients AS p WHERE s.patient_id = p.id"
    )
    op.create_unique_constraint(
        "uq_icu_stays_source_dataset_source_stay_identifier",
        "icu_stays",
        ["source_dataset", "source_stay_identifier"],
    )

    # --- observations ---------------------------------------------------------------
    _add_source_dataset("observations")
    op.add_column("observations", sa.Column("source_table", sa.String(length=64), nullable=True))
    op.add_column(
        "observations", sa.Column("source_row_identifier", sa.String(length=64), nullable=True)
    )
    op.add_column(
        "observations", sa.Column("source_item_identifier", sa.String(length=32), nullable=True)
    )
    op.add_column(
        "observations",
        sa.Column(
            "measurement_method",
            sa.String(length=40),
            server_default="UNKNOWN",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        op.f("ck_observations_measurement_method"),
        "observations",
        _in("measurement_method", MEASUREMENT_METHODS),
    )
    op.add_column("observations", sa.Column("original_value", sa.String(length=64), nullable=True))
    op.add_column("observations", sa.Column("original_unit", sa.String(length=32), nullable=True))
    op.add_column("observations", sa.Column("normalized_value", sa.Double(), nullable=True))
    op.add_column("observations", sa.Column("normalized_unit", sa.String(length=32), nullable=True))
    op.add_column(
        "observations", sa.Column("normalization_rule", sa.String(length=64), nullable=True)
    )
    op.add_column(
        "observations",
        sa.Column(
            "recorded_at_is_fallback", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
    )
    op.execute(
        "UPDATE observations SET source_dataset = 'SYNTHETIC_DEMO' WHERE source LIKE 'synthetic%'"
    )
    op.create_unique_constraint(
        "uq_observations_source_record",
        "observations",
        ["source_dataset", "source_table", "source_row_identifier"],
    )


def downgrade() -> None:
    # Removes provenance columns and the treatment_events table (and its rows).
    op.drop_constraint("uq_observations_source_record", "observations", type_="unique")
    op.drop_constraint(op.f("ck_observations_measurement_method"), "observations", type_="check")
    op.drop_constraint(op.f("ck_observations_source_dataset"), "observations", type_="check")
    for column in (
        "recorded_at_is_fallback",
        "normalization_rule",
        "normalized_unit",
        "normalized_value",
        "original_unit",
        "original_value",
        "measurement_method",
        "source_item_identifier",
        "source_row_identifier",
        "source_table",
        "source_dataset",
    ):
        op.drop_column("observations", column)

    op.drop_constraint(
        "uq_icu_stays_source_dataset_source_stay_identifier", "icu_stays", type_="unique"
    )
    op.drop_constraint(op.f("ck_icu_stays_source_dataset"), "icu_stays", type_="check")
    for column in ("source_admission_identifier", "source_stay_identifier", "source_dataset"):
        op.drop_column("icu_stays", column)

    op.drop_constraint(
        "uq_patients_source_dataset_source_patient_identifier", "patients", type_="unique"
    )
    op.drop_constraint(op.f("ck_patients_source_dataset"), "patients", type_="check")
    for column in ("source_patient_identifier", "source_dataset"):
        op.drop_column("patients", column)

    op.drop_index("ix_treatment_events_stay_start", table_name="treatment_events")
    op.drop_index("ix_treatment_events_patient_start", table_name="treatment_events")
    op.drop_table("treatment_events")
