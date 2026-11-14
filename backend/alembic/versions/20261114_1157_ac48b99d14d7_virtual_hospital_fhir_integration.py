"""virtual hospital fhir integration

Adds the VIRTUAL_HOSPITAL source dataset, ``observations.received_at`` (MedSignal receipt
time for live feeds; NULL for every existing row, so existing availability is unchanged)
and the FHIR ingestion ledger tables ``fhir_resource_receipts`` and ``fhir_sync_runs``.
No existing row is modified.

Revision ID: ac48b99d14d7
Revises: 2a69e0f88ea0
Create Date: 2026-11-14 11:57:53.110987+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "ac48b99d14d7"
down_revision: str | Sequence[str] | None = "2a69e0f88ea0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SOURCE_DATASET_TABLES = ("patients", "icu_stays", "observations", "treatment_events")
OLD_SOURCE_DATASETS = ("SYNTHETIC_DEMO", "MIMIC_IV_DEMO", "UNSPECIFIED")
NEW_SOURCE_DATASETS = ("SYNTHETIC_DEMO", "MIMIC_IV_DEMO", "VIRTUAL_HOSPITAL", "UNSPECIFIED")


def _set_source_datasets(values: tuple[str, ...]) -> None:
    allowed = ", ".join(repr(v) for v in values)
    for table in SOURCE_DATASET_TABLES:
        name = op.f(f"ck_{table}_source_dataset")
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, f"source_dataset IN ({allowed})")


def upgrade() -> None:
    _set_source_datasets(NEW_SOURCE_DATASETS)
    op.create_table(
        "fhir_resource_receipts",
        sa.Column("source_system", sa.String(length=128), nullable=False),
        sa.Column("resource_type", sa.String(length=32), nullable=False),
        sa.Column("resource_id", sa.String(length=64), nullable=False),
        sa.Column("version_id", sa.String(length=64), nullable=False),
        sa.Column("source_last_updated", sa.DateTime(timezone=True), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "outcome",
            sa.Enum(
                "INGESTED",
                "UPDATED",
                "NOT_APPLIED",
                "UNMAPPED",
                "QUARANTINED",
                "DEFERRED",
                name="fhir_receipt_outcome",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("reason", sa.String(length=64), nullable=True),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("target_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fhir_resource_receipts")),
        sa.UniqueConstraint(
            "source_system",
            "resource_type",
            "resource_id",
            "version_id",
            name="uq_fhir_resource_receipts_version",
        ),
    )
    op.create_index(
        "ix_fhir_resource_receipts_cursor",
        "fhir_resource_receipts",
        ["source_system", "resource_type", "source_last_updated"],
        unique=False,
    )
    op.create_index(
        "ix_fhir_resource_receipts_outcome",
        "fhir_resource_receipts",
        ["source_system", "outcome"],
        unique=False,
    )
    op.create_table(
        "fhir_sync_runs",
        sa.Column("source_system", sa.String(length=128), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "RUNNING",
                "SUCCEEDED",
                "FAILED",
                name="fhir_sync_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("resources_received", sa.Integer(), nullable=False),
        sa.Column("outcome_counts", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("error", sa.String(length=256), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fhir_sync_runs")),
    )
    op.create_index(
        "ix_fhir_sync_runs_source_started",
        "fhir_sync_runs",
        ["source_system", "started_at"],
        unique=False,
    )
    op.add_column(
        "observations", sa.Column("received_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    # Refuse rather than silently delete virtual-hospital data.
    bind = op.get_bind()
    for table in SOURCE_DATASET_TABLES:
        n = bind.execute(
            sa.text(f"SELECT count(*) FROM {table} WHERE source_dataset = 'VIRTUAL_HOSPITAL'")
        ).scalar_one()
        if n:
            raise RuntimeError(
                f"{table} contains VIRTUAL_HOSPITAL rows; remove them "
                "(python -m app.virtual_hospital.cli reset --yes) before downgrading."
            )
    op.drop_column("observations", "received_at")
    op.drop_index("ix_fhir_sync_runs_source_started", table_name="fhir_sync_runs")
    op.drop_table("fhir_sync_runs")
    op.drop_index("ix_fhir_resource_receipts_outcome", table_name="fhir_resource_receipts")
    op.drop_index("ix_fhir_resource_receipts_cursor", table_name="fhir_resource_receipts")
    op.drop_table("fhir_resource_receipts")
    _set_source_datasets(OLD_SOURCE_DATASETS)
