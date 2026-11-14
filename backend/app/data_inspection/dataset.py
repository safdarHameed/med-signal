"""Dataset discovery and safe, chunked reading of MIMIC-IV demo tables."""

import hashlib
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ROOT = REPO_ROOT / "data" / "raw" / "mimic-iv-demo" / "2.2"
DEFAULT_OUTPUT = REPO_ROOT / "data" / "processed" / "inspection"
DEFAULT_CHUNKSIZE = 200_000

ID_COLUMNS = ("subject_id", "hadm_id", "stay_id")


@dataclass(frozen=True)
class TableSpec:
    module: str  # "hosp" | "icu"
    name: str
    time_columns: tuple[str, ...] = ()
    description: str = ""

    @property
    def key(self) -> str:
        return f"{self.module}/{self.name}"

    @property
    def filename(self) -> str:
        return f"{self.name}.csv.gz"


T = TableSpec
EXPECTED_TABLES: tuple[TableSpec, ...] = (
    # hosp
    T("hosp", "patients", ("dod",), "Patient demographics (anchor age/year)"),
    T(
        "hosp",
        "admissions",
        ("admittime", "dischtime", "deathtime", "edregtime", "edouttime"),
        "Hospital admissions",
    ),
    T("hosp", "transfers", ("intime", "outtime"), "Ward/unit transfers"),
    T("hosp", "services", ("transfertime",), "Hospital service changes"),
    T("hosp", "labevents", ("charttime", "storetime"), "Laboratory results"),
    T("hosp", "d_labitems", (), "Laboratory item dictionary"),
    T(
        "hosp",
        "microbiologyevents",
        ("chartdate", "charttime", "storedate", "storetime"),
        "Microbiology",
    ),
    T("hosp", "prescriptions", ("starttime", "stoptime"), "Medication prescriptions"),
    T(
        "hosp",
        "pharmacy",
        ("starttime", "stoptime", "entertime", "verifiedtime", "expirationdate"),
        "Pharmacy orders",
    ),
    T(
        "hosp",
        "emar",
        ("charttime", "scheduletime", "storetime"),
        "Electronic medication administration",
    ),
    T("hosp", "emar_detail", (), "eMAR administration details"),
    T("hosp", "poe", ("ordertime",), "Provider order entry"),
    T("hosp", "poe_detail", (), "Provider order details"),
    T("hosp", "diagnoses_icd", (), "ICD diagnoses (billing)"),
    T("hosp", "procedures_icd", ("chartdate",), "ICD procedures (billing)"),
    T("hosp", "d_icd_diagnoses", (), "ICD diagnosis dictionary"),
    T("hosp", "d_icd_procedures", (), "ICD procedure dictionary"),
    T("hosp", "drgcodes", (), "Diagnosis-related groups"),
    T("hosp", "hcpcsevents", ("chartdate",), "HCPCS events"),
    T("hosp", "d_hcpcs", (), "HCPCS dictionary"),
    T("hosp", "omr", ("chartdate",), "Online medical record (outpatient measurements)"),
    T("hosp", "provider", (), "Provider identifiers"),
    # icu
    T("icu", "icustays", ("intime", "outtime"), "ICU stays"),
    T("icu", "chartevents", ("charttime", "storetime"), "Charted ICU observations (vitals etc.)"),
    T("icu", "d_items", (), "ICU item dictionary"),
    T("icu", "datetimeevents", ("charttime", "storetime"), "Charted date/time values"),
    T("icu", "inputevents", ("starttime", "endtime", "storetime"), "ICU inputs (infusions etc.)"),
    T("icu", "ingredientevents", ("starttime", "endtime", "storetime"), "Input ingredients"),
    T("icu", "outputevents", ("charttime", "storetime"), "ICU outputs"),
    T("icu", "procedureevents", ("starttime", "endtime", "storetime"), "ICU procedures"),
    T("icu", "caregiver", (), "Caregiver identifiers"),
)
TABLES_BY_KEY = {t.key: t for t in EXPECTED_TABLES}


class MissingTableError(FileNotFoundError):
    """Raised when a required table file is absent; callers record it and continue."""


@dataclass
class Dataset:
    root: Path = DEFAULT_ROOT
    chunksize: int = DEFAULT_CHUNKSIZE
    _headers: dict[str, list[str]] = field(default_factory=dict, repr=False)

    def path(self, key: str) -> Path:
        spec = TABLES_BY_KEY[key]
        return self.root / spec.module / spec.filename

    def exists(self, key: str) -> bool:
        return self.path(key).is_file()

    def header(self, key: str) -> list[str]:
        if key not in self._headers:
            if not self.exists(key):
                raise MissingTableError(str(self.path(key)))
            self._headers[key] = list(pd.read_csv(self.path(key), nrows=0).columns)
        return self._headers[key]

    def has_columns(self, key: str, columns: Sequence[str]) -> list[str]:
        """Return which of ``columns`` are missing from the table (empty list = all present)."""
        present = set(self.header(key))
        return [c for c in columns if c not in present]

    def chunks(
        self,
        key: str,
        usecols: Sequence[str] | None = None,
        dtype: dict[str, Any] | None = None,
    ) -> Iterator[pd.DataFrame]:
        """Stream a table in chunks, silently restricting ``usecols`` to columns that exist."""
        cols = None
        if usecols is not None:
            available = set(self.header(key))
            cols = [c for c in usecols if c in available]
        types = {k: v for k, v in (dtype or {}).items() if cols is None or k in cols}
        yield from pd.read_csv(
            self.path(key),
            usecols=cols,
            dtype=types or None,
            chunksize=self.chunksize,
            low_memory=False,
        )

    def read(self, key: str, usecols: Sequence[str] | None = None) -> pd.DataFrame:
        """Read a (small) table fully, e.g. dictionaries and cohort tables."""
        frames = list(self.chunks(key, usecols))
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def discover(ds: Dataset) -> dict[str, Any]:
    """File inventory: presence and size of every expected table, plus unexpected files."""
    tables = []
    for spec in EXPECTED_TABLES:
        path = ds.path(spec.key)
        tables.append(
            {
                "table": spec.key,
                "description": spec.description,
                "present": path.is_file(),
                "size_bytes": path.stat().st_size if path.is_file() else None,
            }
        )
    expected = {ds.path(t.key).resolve() for t in EXPECTED_TABLES}
    unexpected = (
        sorted(
            str(p.relative_to(ds.root))
            for p in ds.root.rglob("*.csv.gz")
            if p.resolve() not in expected
        )
        if ds.root.is_dir()
        else []
    )
    return {
        "root_exists": ds.root.is_dir(),
        "tables": tables,
        "missing": [t["table"] for t in tables if not t["present"]],
        "unexpected_files": unexpected,
    }


def verify_checksums(ds: Dataset) -> dict[str, Any]:
    """Verify files against SHA256SUMS.txt (tolerates single- or double-space format)."""
    manifest = ds.root / "SHA256SUMS.txt"
    if not manifest.is_file():
        return {"manifest_present": False}
    ok, mismatched, missing = 0, [], []
    for line in manifest.read_text().splitlines():
        parts = line.strip().split(maxsplit=1)
        if len(parts) != 2:
            continue
        expected, rel = parts[0], parts[1].lstrip("*").strip()
        path = ds.root / rel
        if not path.is_file():
            missing.append(rel)
            continue
        digest = hashlib.sha256()
        with path.open("rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                digest.update(block)
        if digest.hexdigest() == expected:
            ok += 1
        else:
            mismatched.append(rel)
    return {"manifest_present": True, "ok": ok, "mismatched": mismatched, "missing": missing}
