# Reusing the archived NSE market dataset

The historical NSE archive is stored in the separate private repository
`pagipari-hub/Options-Selling` as a GitHub Actions artifact:

- Source workflow run: `47060718254`
- Artifact: `nse-market-data-2019-01-01-2026-12-01`
- Coverage: 2019-01-01 through 2026-12-01
- Reported size: approximately 638.8 MB
- Reported rows: 3,570,090 underlying and 73,803,338 options
- Reported complete sessions: 1,952; incomplete sessions: 1

The artifact is too large for the connector's direct-download path. This
repository therefore restores it on a GitHub Actions runner using
`actions/download-artifact`, then filters it down to HDFCBANK, RELIANCE, IOC
and SBIN. The source repository is read-only; no changes are made there.

## One-time access setup

Create a fine-grained GitHub token with **Actions: read** permission for
`pagipari-hub/Options-Selling`, then add it to this repository as the Actions
secret:

`OPTIONS_SELLING_READ_TOKEN`

Do not put the token in code or workflow inputs.

## Run

Open Actions → **Import and Audit Archived NSE Data** → Run workflow.
Defaults point to the existing source artifact; no new market-data download is
performed.

The workflow produces a compact artifact containing:

- `dataset_audit.json`
- `target_underlying.csv`
- `target_options.csv`

The audit reports actual per-stock date/session coverage, option rows, expiry
counts, invalid OHLC observations and source hashes.

## Backtest constraints

The normalized archive contains daily OHLC marks, not bid/ask quotes or
intraday paths. It also omits historical lot sizes. Therefore:

- Premium and strategy research can use the recorded option prices with
  conservative, explicit execution assumptions.
- Lot-scaled capital returns require expiry-specific historical lot sizes
  from dated NSE contract files.
- Intraday stop fills cannot be claimed from daily OHLC alone.
- Physical settlement and broker funding are a separate simulation layer.
- The audit itself does not produce strategy performance results.
