# Reference data policy

All external values used in allocation or trading decisions must be versioned and attributable.

## Record fields
- `key`: controlled field name, e.g. `spot_close`, `option_lot_size`, `pledge_haircut_pct`, `cash_margin_requirement`, `physical_settlement_reserve`.
- `symbol`: NSE trading symbol, or `PORTFOLIO` for portfolio-level settings.
- `value`: string representation; never store financial decimals as JSON floating-point values.
- `unit`: explicit unit, e.g. `INR/share`, `shares/lot`, `percent`, `INR`.
- `scope`: `NSE`, `SEBI`, or the exact broker/product scope. Broker-specific values must never be labelled as exchange-wide.
- `source_name` and `source_url`: primary source and direct HTTPS URL.
- `observed_at`: timezone-aware timestamp when the value was retrieved.
- `effective_from` / `effective_to`: validity dates supplied by the source or contract record.
- `notes`: context, circular number, contract expiry or limitations.

## Required controls
1. Never infer lot size from old examples, search snippets, or an underlying price.
2. Use NSE's current permitted-lot-size / dated F&O contract file for each relevant contract. NSE's individual-securities contract page explicitly directs users to the dated `NSE_FO_contract_ddmmyyyy.csv.gz` file for the applicable lot size.
3. Store contract adjustments and effective dates; do not overwrite historical values.
4. Price records must identify the exchange/source, trading date, timestamp and whether the value is close, LTP, or another field.
5. Pledge eligibility, haircut and cash-component rules must be tied to the selected broker and its dated policy. They are not universal NSE values.
6. If no single valid record exists, or records overlap, the engine must stop rather than guess.
7. Staleness limits are field-specific. A daily spot close and a broker haircut do not share the same refresh schedule.

## Initial status
No live values are populated in this project yet. The sample portfolio config intentionally blocks allocation until reference records are collected and checked.
