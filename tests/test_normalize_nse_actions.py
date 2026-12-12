from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from normalize_nse_actions import normalize_actions


def test_normalizes_split_and_dividend_actions(tmp_path: Path):
    source = tmp_path / "raw.csv"
    pd.DataFrame([
        ["IOC", "EQ", "2026-02-01", "Split from Rs. 10 to Rs. 5", "split", 2.0],
        ["IOC", "EQ", "2026-03-01", "Interim Dividend of Rs. 3.50 per share", "", None],
        ["IOC", "EQ", "2026-04-01", "Dividend at 50% on face value of Rs. 10", "", None],
        ["HDFCBANK", "EQ", "2026-05-01", "Dividend Rs 15 Per Sh", "", None],
        ["IOC", "EQ", "2026-06-01", "Annual General Meeting/Dividend - Re 1 Per Share", "", None],
        ["OTHER", "BE", "2026-03-01", "Dividend of Rs. 9.00 per share", "", None],
    ], columns=["symbol", "series", "ex_date", "subject", "action_type", "share_factor"]).to_csv(source, index=False)

    report = normalize_actions(str(source), str(tmp_path / "out"))
    shares = pd.read_csv(tmp_path / "out" / "share_actions.csv")
    dividends = pd.read_csv(tmp_path / "out" / "dividends.csv")
    unparsed = pd.read_csv(tmp_path / "out" / "unparsed_dividend_actions.csv")
    assert report["share_unit_actions"] == 1
    assert report["parsed_dividend_events"] == 3
    assert report["unparsed_dividend_events"] == 1
    assert shares.iloc[0].share_factor == 2.0
    assert set(dividends.dividend_per_share) == {3.5, 15.0, 1.0}
    assert len(unparsed) == 1
