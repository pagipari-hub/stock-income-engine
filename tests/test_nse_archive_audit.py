from pathlib import Path
import sys

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from audit_nse_archive import (
    OPTION_COLUMNS,
    UNDERLYING_COLUMNS,
    extract_csv,
    validate_headers,
)


def test_extracts_only_target_underlying_rows(tmp_path: Path):
    source = tmp_path / "underlying.csv"
    pd.DataFrame([
        ["2026-01-02", "HDFCBANK", 100, 102, 99, 101],
        ["2026-01-02", "OTHER", 200, 202, 199, 201],
        ["2026-01-05", "IOC", 150, 152, 149, 151],
    ], columns=UNDERLYING_COLUMNS).to_csv(source, index=False)

    result = extract_csv(
        source, tmp_path / "filtered.csv", UNDERLYING_COLUMNS,
        chunksize=2, is_options=False,
    )
    filtered = pd.read_csv(tmp_path / "filtered.csv")
    assert result["total_source_rows"] == 3
    assert result["target_rows"] == 2
    assert set(filtered["symbol"]) == {"HDFCBANK", "IOC"}
    assert result["by_symbol"]["HDFCBANK"]["sessions"] == 1


def test_extracts_options_and_normalizes_option_types(tmp_path: Path):
    source = tmp_path / "options.csv"
    pd.DataFrame([
        ["2026-01-02", "IOC", "2026-01-29", "CE", 155, 2.0, 2.5, 1.8, 2.2],
        ["2026-01-02", "IOC", "2026-01-29", "PE", 145, 1.5, 1.8, 1.2, 1.6],
        ["2026-01-02", "OTHER", "2026-01-29", "CE", 100, 2.0, 2.5, 1.8, 2.2],
    ], columns=OPTION_COLUMNS).to_csv(source, index=False)

    result = extract_csv(
        source, tmp_path / "filtered.csv", OPTION_COLUMNS,
        chunksize=2, is_options=True,
    )
    filtered = pd.read_csv(tmp_path / "filtered.csv")
    assert result["target_rows"] == 2
    assert set(filtered["option_type"]) == {"C", "P"}
    assert result["by_symbol"]["IOC"]["expiries"] == 1
    assert result["by_symbol"]["IOC"]["call_rows"] == 1
    assert result["by_symbol"]["IOC"]["put_rows"] == 1


def test_header_validation_fails_closed(tmp_path: Path):
    source = tmp_path / "bad.csv"
    source.write_text("date,symbol,close\n2026-01-02,IOC,150\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing required columns"):
        validate_headers(source, UNDERLYING_COLUMNS)
