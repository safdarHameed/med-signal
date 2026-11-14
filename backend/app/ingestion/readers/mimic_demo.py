"""Read-only, chunked access to MIMIC-IV demo source files.

Source row identity: neither ``chartevents`` (no row-id column) nor ``inputevents``
(``orderid`` is not unique table-wide) offers a reliable natural key. Each row is
therefore identified by its **1-based data-row number within the source file**. This is
stable for a given file, so execute mode requires the file checksum to match the
dataset's published ``SHA256SUMS.txt``.
"""

import hashlib
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from app.data_inspection.dataset import Dataset

ROW_NUMBER = "source_row_number"  # no leading underscore: itertuples() would rename it


@dataclass(frozen=True)
class FileChecksum:
    file: str
    present: bool
    sha256: str | None
    expected_sha256: str | None

    @property
    def verified(self) -> bool:
        return self.sha256 is not None and self.sha256 == self.expected_sha256

    def as_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "present": self.present,
            "sha256": self.sha256,
            "expected_sha256": self.expected_sha256,
            "verified": self.verified,
        }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


class MimicDemoReader:
    def __init__(self, root: Path, chunksize: int = 100_000) -> None:
        self.root = root
        self.dataset = Dataset(root=root, chunksize=chunksize)

    @staticmethod
    def _key(file: str) -> str:
        return file.removesuffix(".csv.gz")

    def manifest(self) -> dict[str, str]:
        path = self.root / "SHA256SUMS.txt"
        if not path.is_file():
            return {}
        entries = {}
        for line in path.read_text().splitlines():
            parts = line.strip().split(maxsplit=1)
            if len(parts) == 2:
                entries[parts[1].lstrip("*").strip()] = parts[0]
        return entries

    def checksums(self, files: Sequence[str]) -> list[FileChecksum]:
        manifest = self.manifest()
        results = []
        for file in files:
            path = self.root / file
            results.append(
                FileChecksum(
                    file=file,
                    present=path.is_file(),
                    sha256=_sha256(path) if path.is_file() else None,
                    expected_sha256=manifest.get(file),
                )
            )
        return results

    def read(self, file: str, usecols: Sequence[str] | None = None) -> pd.DataFrame:
        return self.dataset.read(self._key(file), usecols)

    def missing_columns(self, file: str, columns: Sequence[str]) -> list[str]:
        return self.dataset.has_columns(self._key(file), columns)

    def chunks_with_row_numbers(
        self, file: str, usecols: Sequence[str], dtype: dict[str, Any] | None = None
    ) -> Iterator[pd.DataFrame]:
        """Yield chunks with a ``source_row_number`` column (1-based, header excluded)."""
        for chunk in self.dataset.chunks(self._key(file), usecols, dtype=dtype):
            # pandas keeps a continuous RangeIndex across chunks of one reader.
            yield chunk.assign(**{ROW_NUMBER: chunk.index.to_numpy() + 1})
