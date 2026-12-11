# Stock Income Engine

A research and paper-trading system for a four-stock, stock-backed income portfolio.

## Initial scope
- Four independent sleeves: HDFCBANK, RELIANCE, IOC, SBIN.
- Maximum capital: ₹10,00,000 per sleeve; ₹40,00,000 portfolio-wide.
- Each sleeve cap includes shares plus cash reserve.
- Cash reserve is calculated from explicit inputs, not a fixed percentage.
- Pledged collateral is tracked separately from cash.
- No naked calls, live orders, broker credentials, or automatic execution.

## First milestone
The capital allocator calculates cash reserves, share budget, whole shares, whole covered option lots, post-haircut collateral, and cap compliance.

Market prices, lot sizes, haircuts, margin cash requirements and settlement reserves must be supplied from verified, dated sources. The engine does not guess broker-specific values.

## Run
```bash
python -m pip install -e ".[dev]"
pytest
python -m stock_income_engine.cli --config config/portfolio.example.json
```

## Accounting rule
`cash_reserve` remains cash. `pledge_collateral_value` is collateral after haircut. They are different fields and must never be added together and labelled cash.

## Planned milestones
1. Capital allocation and pledge simulator.
2. Verified market/contract reference data.
3. Paper ledger and daily snapshots.
4. Covered-call rule engine and realistic option fills.
5. Dividend entitlement and payment ledger.
6. Portfolio analytics and scheduled reports.
