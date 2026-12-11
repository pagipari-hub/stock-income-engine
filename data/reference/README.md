# Reference data policy

All external values used in allocation or trading decisions must be versioned and attributable.

## Record fields
- `key`: controlled field name, including `spot_close`, `option_lot_size`, `pledge_haircut_pct`, `cash_margin_requirement`, and `physical_settlement_reserve`.
- `symbol`: NSE trading symbol, or `PORTFOLIO` for portfolio-level settings.
- `value`: string representation; never store financial decimals as JSON floating-point values.
- `unit`: explicit unit, e.g. `INR/share`, `shares/lot`, `percent`, or `INR`.
- `scope`: `NSE`, `SEBI`, or the exact broker/product scope. Broker-specific values must never be labelled as exchange-wide.
- `source_name` and `source_url`: primary source and direct HTTPS URL.
- `observed_at`: timezone-aware timestamp when the value was retrieved.
- `effective_from` / `effective_to`: validity dates supplied by the source or contract record.
- `notes`: context, circular number, contract expiry or limitations.

## Allocation record requirements
- `spot_close`: one record per stock, `scope=NSE`, effective on the configured allocation date.
- `option_lot_size`: one record per stock, `scope=NSE`, with the applicable dated contract/lot-size source.
- `pledge_haircut_pct`: one record per stock, `scope` equal to the exact broker policy identifier selected in `broker_scope`.
- Conflicting or overlapping records are an error; the allocator does not select the newest record silently.
- Each stock has its own ₹10,00,000 capital cap and its own three cash-reserve inputs. The reserve inputs are not shared across sleeves.
- Cash reserves must be explicit: option-margin cash, physical-settlement liquidity and operating buffer. A zero is valid only when deliberately entered and justified; null means not yet verified and blocks allocation.

## Required controls
1. Never infer lot size from old examples, search snippets, or an underlying price.
2. Use NSE's current permitted-lot-size / dated F&O contract file for each relevant contract. NSE's individual-securities contract page explicitly directs users to the dated `NSE_FO_contract_ddmmyyyy.csv.gz` file for the applicable lot size.
3. Store contract adjustments and effective dates; do not overwrite historical values.
4. Price records must identify the exchange/source, trading date, timestamp and whether the value is close, LTP, or another field.
5. Pledge eligibility, haircut and cash-component rules must be tied to the selected broker and its dated policy. They are not universal NSE values.
6. If no single valid record exists, or records overlap, the engine must stop rather than guess.
7. Staleness limits are field-specific. A daily spot close and a broker haircut do not share the same refresh schedule.
8. Pledged collateral after haircut is not cash and cannot be counted toward the ₹10 lakh cash-reserve requirement.

## Initial status
No live values are populated in this project yet. The sample portfolio config intentionally blocks allocation until reference records, broker scope and per-sleeve reserve inputs are supplied.
