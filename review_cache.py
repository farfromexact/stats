"""Reusable derived columns for a validated, ordered set of portfolio snapshots."""
from __future__ import annotations

import hashlib
import io
import json
import logging
import tempfile
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow

import manager_attribution
import strategy_books
from portfolio_data import load_parquet_bundle


CACHE_NAME = ".review-columns.cache"
_LOG = logging.getLogger(__name__)


def _calculation_revision() -> str:
    """Invalidate both caches when the loader, calculations or data types change."""
    digest = hashlib.sha256(f"{pd.__version__}/{np.__version__}/{pyarrow.__version__}".encode())
    for name in ("config", "portfolio_data", "strategy_books", "manager_attribution",
                 "outsourced_funding", "review_cache"):
        digest.update(Path(__file__).with_name(f"{name}.py").read_bytes())
    return digest.hexdigest()


CALCULATION_REVISION = _calculation_revision()


def _changed_columns(before: pd.DataFrame, after: pd.DataFrame) -> pd.DataFrame:
    # Some source columns are normalized or adjusted. Preserve those changes in
    # their own layer, especially the attribution-only funding adjustment.
    if not before.index.equals(after.index):
        raise ValueError("Derived columns must preserve snapshot row order")
    return after[[c for c in after if c not in before or not after[c].equals(before[c])]]


def with_columns(data: pd.DataFrame, columns: pd.DataFrame) -> pd.DataFrame:
    if not columns.index.equals(data.index):
        raise ValueError("Derived columns do not match snapshot rows")
    result = data.copy(deep=False)
    for column in columns:
        result[column] = columns[column]
    return result


def _read_columns(path: Path, key: str, data: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame] | None:
    with zipfile.ZipFile(path) as archive:
        metadata = json.loads(archive.read("metadata.json"))
        if metadata["revision"] != key:
            return None

        def read_layer(name: str) -> pd.DataFrame:
            # Each member's CRC is checked before passing it to Arrow. Pandas
            # can infer strings for an object column on a small snapshot.
            frame = pd.read_parquet(io.BytesIO(archive.read(name)))
            for column in metadata[name]:
                frame[column] = frame[column].astype(object)
            return frame

        strategy = read_layer("strategy.parquet")
        attribution = read_layer("attribution.parquet")
    if not attribution.index.equals(data.index):
        return None
    return with_columns(data, strategy), attribution


def _write_columns(path: Path, key: str, strategy: pd.DataFrame, attribution: pd.DataFrame) -> None:
    # Readers see either the old or the new cache, even during a concurrent import.
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".tmp",
                                     delete=False) as handle:
        temporary = Path(handle.name)
    try:
        with zipfile.ZipFile(temporary, "w") as archive:
            metadata: dict[str, str | list[str]] = {"revision": key}
            for name, layer in (("strategy.parquet", strategy), ("attribution.parquet", attribution)):
                metadata[name] = [col for col in layer if layer[col].dtype == object]
                archive.writestr(name, layer.to_parquet())
            archive.writestr("metadata.json", json.dumps(metadata))
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def prepare_review(
    data: pd.DataFrame, validation: pd.DataFrame, parquet_dir: Path
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return the unadjusted strategy view and a separate manager-only overlay."""
    hashes = validation.attrs.get("parquet_hashes")
    path = parquet_dir / CACHE_NAME
    if hashes:
        key = hashlib.sha256((CALCULATION_REVISION + "".join(hashes)).encode()).hexdigest()
        try:
            cached = _read_columns(path, key, data)
            if cached is not None:
                return cached
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError, zipfile.BadZipFile, pyarrow.ArrowException):
            _LOG.warning("Cannot read cached review columns. Recomputing from validated data.")

    classified = strategy_books.assign_strategy_book_columns(data)
    manager = manager_attribution.build_manager_attribution_rows(classified)
    attribution = _changed_columns(classified, manager)
    if hashes:
        try:
            _write_columns(path, key, _changed_columns(data, classified), attribution)
        except (OSError, ValueError, pyarrow.ArrowException):
            _LOG.warning("Cannot persist review columns. Using in-memory calculations.")
    return classified, attribution


def precompute_review(parquet_dir: Path) -> None:
    """Warm the local cache after a successful import, never during a dry run."""
    bundle = load_parquet_bundle(parquet_dir)
    if bundle is None:
        raise ValueError(f"Cannot prepare an invalid snapshot bundle: {parquet_dir}")
    data, validation, _ = bundle
    prepare_review(data, validation, parquet_dir)
