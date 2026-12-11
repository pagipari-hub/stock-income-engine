# Stock Income Engine

A research and paper-trading system for a four-stock, stock-backed income portfolio.

## Initial scope
- Four independent sleeves: HDFCBANK, RELIANCE, IOC, SBIN.
- Maximum capital: ₹10,00,000 per sleeve; ₹40,00,000 portfolio-wide.
- Each sleeve cap includes shares plus its own cash reserve.
- Cash reserve is split into option-margin cash, physical-settlement liquidity and operating buffer; values must be explicit.
- Pledged collateral is tracked separately from cash. Pledged shares are excluded from delivery coverage unless a verified broker release process is modelled.
- Broker scope: **Angel One**.
- No naked calls, live orders, broker credentials, or automatic execution.

## Milestone 1 — capital allocator
The core allocator calculates cash reserves, share budget, whole shares, whole covered option lots, post-haircut collateral and cap compliance.

## Milestone 2 — provenance-aware reference data
Reference records carry source, URL, observation timestamp, effective dates, scope and exact decimal-string values. The selector fails closed on missing, stale, future-observed, expired or overlapping records. CI is configured to run pytest on pushes and pull requests.

## Milestone 3 — Angel One-aware source-driven allocation
The portfolio allocator:
- Loads each stock's closing price from NSE records and the option lot size from an NSE record scoped to the exact option expiry. This matters when lot sizes change for later expiries.
- Loads each stock's Angel One scrip category and Angel One prescribed VaR from broker-scoped records, plus exchange VaR from NSE-scoped records.
- Derives the pledge haircut using the published Angel One risk-policy rules: Blue Chip/Good use the higher applicable VaR; Average uses the higher of 50% and applicable VaR; Poor is not accepted as leverage collateral.
- Requires explicit cash reserves separately for each ₹10 lakh sleeve.
- Requires an explicit pledged-share quantity per stock. Pledged shares generate collateral; only unpledged/free shares count toward covered-call delivery lots.
- Keeps cash and post-haircut collateral as separate values.
- Rejects missing, stale, ambiguous or out-of-date reference data and inconsistent portfolio caps.

Angel One's risk policy says the actual scrip-category list is reviewed by the broker and updated in the client back-office. The public policy does not establish the current category for each of our four stocks. The engine must therefore load those categories from a current verified broker record rather than infer them from market capitalisation or F&O status.

## Physical settlement and broker controls
Angel One's published risk policy describes delivery-margin tranches of 10%, 25%, 45% and 70% in the four days before expiry, and reserves the right to liquidate positions where required margin is not provided. Its policy says delivery-sell positions such as ITM short calls are subject to best-effort expiry-day auto-square-off, while positions fully covered by existing equity holdings are excluded from that auto-square-off rule. This is not a guarantee of settlement funding or release of pledged shares. The physical-settlement reserve must be stress-tested against the actual short-call assignment/delivery obligation and current broker margin schedule. Do not treat pledged collateral as delivery cash.

Angel One's published support page lists a pledge/unpledge charge of ₹20 + GST per scrip. Record applicable charges in the ledger rather than silently netting them from collateral.

## Required inputs to unlock a live-dated paper allocation
1. NSE closing price for each stock on the configured as-of date.
2. Exact option expiry and the NSE permitted lot size for that expiry (not a generic stock-level lot size).
3. Angel One's current per-scrip category for each stock.
4. Current NSE VaR and Angel One prescribed VaR inputs used for the pledge haircut.
5. Broker/product-specific option margin cash requirements.
6. Physical-delivery settlement liquidity, stress-tested for assignment/exercise scenarios.
7. Explicit pledged-share quantity for each sleeve; those shares cannot also count as delivery inventory.
8. A documented operating buffer.

The three reserve amounts are per sleeve, not shared or silently duplicated across the portfolio. They must fit inside each sleeve's ₹10 lakh cap.

## Run
```bash
python -m pip install -e ".[dev]"
pytest -q
python -m stock_income_engine.cli --config config/portfolio.example.json
```

The example CLI should report **ALLOCATION BLOCKED** until the required inputs are supplied.

## Accounting rule
Cash reserve remains cash. Pledge collateral after haircut is collateral, not cash. Never add them together and label the result cash.
