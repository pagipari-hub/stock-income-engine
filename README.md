# Stock Income Engine

A research and paper-trading system for a four-stock, stock-backed income portfolio.

## Initial scope
- Four independent sleeves: HDFCBANK, RELIANCE, IOC, SBIN.
- Maximum capital: ₹10,00,000 per sleeve; ₹40,00,000 portfolio-wide.
- Each sleeve cap includes shares plus its own cash reserve.
- Cash reserve is split into option-margin cash, physical-settlement liquidity and operating buffer; values must be explicit.
- Pledged collateral is tracked separately from cash.
- No naked calls, live orders, broker credentials, or automatic execution.

## Milestone 1 — capital allocator
The core allocator calculates cash reserves, share budget, whole shares, whole covered option lots, post-haircut collateral and cap compliance.

## Milestone 2 — provenance-aware reference data
Reference records carry source, URL, observation timestamp, effective dates, scope and exact decimal-string values. The selector fails closed on missing, stale, future-observed, expired or overlapping records. CI is configured to run pytest on pushes and pull requests.

## Milestone 3 — source-driven portfolio allocation
The portfolio allocator now:
- Loads each stock's closing price and permitted option lot size from NSE-scoped records.
- Loads each stock's pledge haircut from the exact selected-broker scope.
- Requires explicit cash reserves separately for each ₹10 lakh sleeve.
- Calculates whole shares and only those covered option lots fully backed by shares.
- Keeps cash and post-haircut collateral as separate values.
- Rejects missing, stale, ambiguous or out-of-date reference data and inconsistent portfolio caps.

The example configuration is intentionally **not executable yet**. It has no selected broker, no verified reference records and no reserve values. This is deliberate: the engine must not manufacture an allocation from guesses.

## Required inputs to unlock a live-dated paper allocation
1. NSE closing price for each stock on the configured as-of date.
2. NSE permitted lot size effective on that date.
3. Selected broker's current pledge eligibility and haircut for each stock.
4. Broker/product-specific option margin cash requirements.
5. Physical-delivery settlement liquidity, stress-tested for assignment/exercise scenarios.
6. A documented operating buffer.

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
