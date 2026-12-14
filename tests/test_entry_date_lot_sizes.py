import gzip
import importlib.util
import io
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "fetch_nse_entry_lot_sizes.py"
SPEC = importlib.util.spec_from_file_location("fetch_nse_entry_lot_sizes", SCRIPT_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
load_entry_dates = MODULE.load_entry_dates
parse_master = MODULE.parse_master
build_session_date_file = MODULE.build_session_date_file


def _master_bytes():
    frame = pd.DataFrame({
        "TckrSymb": ["HDFCBANK", "HDFCBANK", "RELIANCE"],
        "XpryDt": ["29-MAY-2025", "29-MAY-2025", "29-MAY-2025"],
        "NewBrdLotQty": [550, 550, 250],
        "FinInstrmNm": ["OPTSTK", "OPTSTK", "OPTSTK"],
        "OptnTp": ["CE", "PE", "CE"],
    })
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb") as gz:
        gz.write(frame.to_csv(index=False).encode())
    return buf.getvalue()


def test_parse_master_retains_exact_date_and_both_option_types():
    result = parse_master(_master_bytes(), date(2025, 5, 6), "https://nse.example/file", "abc")
    assert len(result) == 3
    assert set(result.option_type) == {"CE", "PE"}
    assert set(result.lot_size) == {550, 250}
    assert set(result.trade_date.dt.date) == {date(2025, 5, 6)}
    assert set(result.source_sha256) == {"abc"}


def test_parse_master_rejects_missing_required_columns():
    buf = io.BytesIO()
    pd.DataFrame({"symbol": ["IOC"]}).to_csv(buf, index=False, compression="gzip")
    with pytest.raises(ValueError, match="missing columns"):
        parse_master(buf.getvalue(), date(2025, 5, 6), "url", "sha")


def test_entry_dates_require_exact_supported_dates(tmp_path):
    path = tmp_path / "dates.csv"
    pd.DataFrame({"entry_date": ["2025-05-06", "2025-05-06", "2025-05-13"]}).to_csv(path, index=False)
    assert load_entry_dates(str(path)) == [date(2025, 5, 6), date(2025, 5, 13)]
    pd.DataFrame({"entry_date": ["2024-02-04"]}).to_csv(path, index=False)
    with pytest.raises(ValueError, match="not available before"):
        load_entry_dates(str(path))



def test_build_session_date_file_uses_every_underlying_session_in_range(tmp_path):
    underlying = tmp_path / "underlying.csv"
    pd.DataFrame({
        "date": ["2024-12-02", "2024-12-03", "2024-12-04", "2024-12-05"],
        "symbol": ["HDFCBANK"] * 4,
    }).to_csv(underlying, index=False)
    path = build_session_date_file(
        str(underlying), str(tmp_path / "out"), date(2024, 12, 3), date(2024, 12, 4)
    )
    result = pd.read_csv(path)
    assert result.entry_date.tolist() == ["2024-12-03", "2024-12-04"]
