# Reference data policy

All external values used in allocation or trading decisions must be versioned and attributable.

## Record fields
- `key`: controlled field name, including `spot_close`, `option_lot_size`, `angel_scrip_category`, `exchange_var_pct`, `angel_var_pct`, `cash_margin_requirement`, and `physical_settlement_reserve`.
- `symbol`: NSE trading symbol, or `PORTFOLIO` for portfolio-level settings.
- `value`: string representation; never store financial decimals as JSON floating-point values.
- `unit`: explicit unit, e.g. `INR/share`, `shares/lot`, `percent`, or category name.
- `scope`: `NSE`, `SEBI`, or exact broker/product scope. Angel One fields use `ANGEL_ONE`.
- `source_name` and `source_url`: primary source and direct HTTPS URL.
- `observed_at`: timezone-aware timestamp when the value was retrieved.
- `effective_from` / `effective_to`: validity dates supplied by the source or contract record.
- `notes`: context, circular number, contract expiry or limitations.

## Allocation record requirements
- `spot_close`: one record per stock, `scope=NSE`, effective on the configured allocation date.
- `option_lot_size`: one record per stock and exact expiry, with `scope=NSE_FO:YYYY-MM-DD` and the applicable dated contract/lot-size source. Never reuse a lot size across expiries when the exchange has announced a transition.
- `angel_scrip_category`: one record per stock, `scope=ANGEL_ONE`, from the current Angel One client back-office category list. Never infer it from market cap or F&O status.
- `exchange_var_pct`: current applicable exchange VaR percentage, `scope=NSE`.
- `angel_var_pct`: current Angel One prescribed VaR percentage, `scope=ANGEL_ONE`.
- The Angel One haircut calculator applies the stricter of exchange and Angel One VaR for Blue Chip/Good categories; Average uses the higher of 50% and those VaR values; Poor is ineligible for leverage collateral.
- Conflicting or overlapping records are an error; the allocator does not select the newest record silently.
- Each stock has its own ₹10,00,000 capital cap and its own three cash-reserve inputs. Reserve inputs are not shared across sleeves.
- Each sleeve must explicitly specify `pledged_shares`. These shares alone contribute pledge collateral; they are excluded from free delivery shares and covered-call lot coverage. Never count pledged shares simultaneously as available for physical delivery.
- Cash reserves must be explicit: option-margin cash, physical-settlement liquidity and operating buffer. A zero is valid only when deliberately entered and justified; null means not yet verified and blocks allocation.

## Required controls
1. Never infer lot size from old examples, search snippets, or an underlying price.
2. Use NSE's current permitted-lot-size / dated F&O contract file for each relevant contract. NSE's individual-securities contract page directs users to the dated `NSE_FO_contract_ddmmyyyy.csv.gz` file for the applicable lot size.
3. Store contract adjustments and effective dates; do not overwrite historical values.
4. Price records must identify the exchange/source, trading date, timestamp and whether the value is close, LTP, or another field.
5. Angel One's scrip categories can change and the actual list is maintained in the client back-office. A public category criteria table is not proof of an individual scrip's current category.
6. Angel One pledge haircut inputs must be tied to its dated policy and applicable exchange/Angel VaR data. They are not one static percentage.
7. Poor-category scrips must be blocked as collateral in leverage segments.
8. Angel One's published policy specifies delivery-margin tranches of 10%, 25%, 45% and 70% in the four days before expiry. Store the applicable dated schedule and do not infer a day mapping where the broker's live schedule is not explicit.
9. Physical-settlement liquidity is cash, not pledged collateral. Stress it against the short-call delivery quantity and applicable delivery-margin schedule.
10. Pledged shares are excluded from free delivery inventory unless a verified broker release workflow and timing are explicitly modelled.
11. Pledged collateral after haircut is not cash and cannot be counted toward the ₹10 lakh cash-reserve requirement.
12. If no single valid record exists, or records overlap, the engine must stop rather than guess. Staleness limits are field-specific.

## Initial status
The dated reference store contains NSE closing prices for HDFCBANK, RELIANCE, IOC and SBIN for 10-Dec-2026. No option lot sizes, Angel One categories/VaR, pledge quantities or per-sleeve reserve inputs have been populated yet; allocation remains blocked until those values are verified.

## Cross-broker proxy evidence (research only)

- `observed_other_broker_haircut_pct` records may store a public broker's stock-specific haircut under that broker's scope (for example, `UPSTOX`). They are secondary evidence only and must never be relabelled as `ANGEL_ONE`.
- Current Upstox public pledge table records a 15% haircut for HDFCBANK, RELIANCE and SBIN. These values are not used to assert Angel One eligibility.
- Where a stock-specific public figure is unavailable, the research-only allocator uses the explicitly configured 25% conservative planning haircut. This is a model fallback, not an observed market or broker value.
- Research-only maximum-share sizing uses the configured reserve assumption. A zero reserve is only an upper-bound illustration, never a deployment recommendation.
