"""Ingestion configuration and dataset constants."""

from dataclasses import dataclass, field
from pathlib import Path

from app.data_inspection.dataset import DEFAULT_ROOT, REPO_ROOT
from app.models.enums import SourceDataset

SOURCE_DATASET = SourceDataset.MIMIC_IV_DEMO
DATASET_VERSION = "2.2"
# Human-readable source label stored in observations.source (non-identifying).
DATASET_LABEL = f"mimic-iv-demo-{DATASET_VERSION}"
DEFAULT_REPORT_DIR = REPO_ROOT / "data" / "processed" / "ingestion"

# Files the pipeline reads; their checksums are verified and reported.
SOURCE_FILES = (
    "hosp/patients.csv.gz",
    "hosp/admissions.csv.gz",
    "icu/icustays.csv.gz",
    "icu/d_items.csv.gz",
    "icu/chartevents.csv.gz",
    "icu/inputevents.csv.gz",
)

# Pseudonym formats. Raw source IDs never appear in these.
PATIENT_IDENTIFIER_FORMAT = "MIMIC-IV-DEMO-P{rank:0{width}d}"
DISPLAY_IDENTIFIER_FORMAT = "MIMIC-DEMO-{rank:0{width}d}"
STAY_IDENTIFIER_FORMAT = "{display}-S{index}"


@dataclass(frozen=True)
class IngestionConfig:
    root: Path = DEFAULT_ROOT
    report_dir: Path = DEFAULT_REPORT_DIR
    chunksize: int = 100_000
    batch_size: int = 5_000
    # Execute mode refuses to write unless source checksums verify against SHA256SUMS.txt,
    # because source row identifiers are row ordinals within these exact files.
    require_verified_checksums: bool = True
    source_files: tuple[str, ...] = field(default=SOURCE_FILES)
