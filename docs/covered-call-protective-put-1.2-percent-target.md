# Covered-call + protective-put strategy: 1.2% monthly target

Status: research specification; not a live-trading rule and not a validated return expectation.

## Objective

Target a 1.2% monthly return on allocated portfolio equity. The target is an evaluation objective, not a trade quota, minimum guaranteed return, or instruction to force trades. The engine must be willing to hold shares without writing a call, buy protection without writing a call, or remain in cash when the available setup fails risk and execution checks.

A 1.2% monthly compounded target corresponds to 15.39% over 12 months. Report actual monthly and rolling 12-month results; do not infer that this target is achievable.

## Two return measures — report both

Do not silently choose between an income target and a total-return target. Report both side by side:

1. **Net option income yield** = (call premium received - call buybacks/roll debits - protective-put premiums - all trading/settlement charges) / beginning allocated sleeve equity.
2. **Total portfolio return** = (ending marked-to-market portfolio equity - beginning portfolio equity + external distributions, if any) / beginning portfolio equity, with dividends, realised and unrealised share P&L, option liabilities/assets, cash and all charges included exactly once.

Show whether each measure reaches 1.2%. The primary dashboard may highlight total portfolio return, but net option income must remain separately visible. Premium received is not profit while an open short call liability remains; mark open options to market.

## Strategy structure

- Hold shares as the underlying ownership position.
- Write calls only against deliverable, unencumbered shares; never write naked calls.
- Buy puts as downside insurance for the shares. The put quantity must not exceed the shares being insured unless a separately documented hedge ratio is tested.
- Calls and puts must use valid historical NSE contracts, expiry-specific lot sizes, strikes and dates.
- Model the combined position as a collar when both options are held together.
- Track pledged collateral separately. Pledged shares do not count as free delivery inventory unless a verified broker release/settlement process is explicitly modelled.
- No borrowed margin and no live order placement in this research engine.

## Required scenario matrix

Run comparable scenarios for HDFCBANK, RELIANCE, IOC and SBIN, and portfolio-wide results:

- Shares only as an accounting reference.
- Shares + covered calls.
- Shares + protective puts.
- Shares + covered calls + protective puts (collar).

For protective puts, test 3%, 5% and 8% OTM as research distances, not fixed recommendations. For calls, retain configurable OTM distances and test alternatives. Include put cost, call income, net option income, capped upside, downside floor, drawdown and total wealth.

## Ownership and assignment

The current prototype automatically repurchases shares after assignment when cash permits. This is not an approved ownership rule and must not be treated as the intended strategy.

Until an ownership/re-entry rule is approved, report assignment outcomes as separate scenarios:
- remain in cash after assignment until the next eligible technical re-entry;
- reacquire shares at the next scheduled entry using available cash only;
- manage/close or roll the call before assignment under a separately parameterised rule.

Never silently auto-repurchase shares. Report days out of shares and any missed dividends/upside.

## Accounting and risk controls

Record separately:
- opening shares and cost basis;
- call premium receipts, buyback debits and roll cashflows;
- put premium paid, put sale/close proceeds and expiry payoff;
- assignment/delivery proceeds and any reacquisition cost;
- dividends, including ex-dates and actual share ownership on those dates;
- brokerage, STT, exchange transaction charges, GST, stamp duty, SEBI charges, exercise/settlement charges and other applicable costs;
- daily cash, share market value, option mark-to-market liabilities/assets and total portfolio equity.

Calculate maximum drawdown, worst month, rolling 3/6/12-month returns, annualised volatility where meaningful, capital utilisation, assignment count, days without shares, dividend capture/loss, and upside surrendered. Avoid double-counting premium, settlement proceeds or dividends.

## Decision logic

1. Validate current/historical data, expiry-specific lot size, contract liquidity and quote quality. Fail closed on missing or ambiguous inputs.
2. Confirm free shares available to cover the call and shares/puts matched for the intended hedge ratio.
3. Evaluate call and put combinations using conservative executable-price assumptions (bid/ask where available; otherwise disclose the proxy and apply conservative haircuts).
4. Estimate net option income and stress the combined position under gap-down, gradual decline, flat, moderate rise and sharp rally scenarios.
5. Reject a trade if it breaches configured risk limits, has inadequate liquidity, or has unacceptable net expected economics. Do not force a trade to reach 1.2%.
6. Manage open positions by explicit, versioned rules. Until unresolved management rules are specified, test alternatives as separate scenarios rather than selecting one silently.
7. Mark the complete portfolio to market daily and evaluate both return measures against the 1.2% monthly target.

## Research integrity gates

- No look-ahead in strike, expiry, signal or data selection.
- Use historical expiry-specific lot sizes and corporate-action-adjusted share/option bases.
- Include all available costs; clearly label any unavailable cost or quote field.
- Daily OHLC option opens are indicative marks, not guaranteed executable fills. If bid/ask or intraday data are unavailable, label results preliminary and run sensitivity haircuts.
- Do not claim the target is met from gross premiums or closed trades alone.
- Keep this work isolated from existing spread/RSI workflows and preserve the current main branch.
- No live trading or automatic execution.

## Open decisions — do not silently assume

- Whether 1.2% is a hard hurdle for total portfolio return, net option income, or a dual reporting target. For now, report both.
- Call expiry/DTE and strike-selection rules.
- Put expiry/DTE and strike-selection rules, including whether put and call expiries must match.
- Call buyback, roll, assignment-avoidance and put-exit rules.
- Share reacquisition/re-entry rule after assignment.
- Maximum acceptable drawdown, insurance budget and minimum liquidity.
- Capital allocation and contract sizing per stock.
- Broker-specific execution and physical-settlement handling.

## Acceptance criteria before results are called decision-grade

- Correct ownership ledger and no unapproved automatic repurchase.
- Full option mark-to-market and assignment/settlement accounting.
- Verified contract/lot-size history and corporate-action handling.
- Costs included or explicitly quantified as unavailable.
- Unit tests for collar payoff, put protection, call cap, assignment, dividend eligibility, cash constraints and no-naked-call coverage.
- Reproducible backtest outputs with per-stock and portfolio summaries.
