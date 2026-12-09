# OUSG and USYC, August 2026 (real, Ethereum mainnet)

Replayed on 2026-11-10 with rwa-liquidity v0.1.1 (`EvmRpcSource`, public JSON-RPC
endpoint) for blocks 25,656,293 to 25,878,704, read at head block 26,086,416.

* `raw/ousg_2026-08_transfers.csv`, `raw/usyc_2026-08_transfers.csv`: every Transfer
  event of the two tokens in the window, as exported from the replay, with the
  pipeline's category (29 and 112 rows).
* `raw/ousg_balances_2026-08.csv`, `raw/usyc_balances_2026-08.csv`: closing balance of
  every address with a nonzero balance at block 25,878,704, rebuilt from the full
  Transfer history (2,214 OUSG events since block 16,492,862; 43,959 USYC events since
  block 17,473,712). They sum exactly to the panel's closing supply.
* `transfer_events.csv`, `holder_balances.csv`, `asset_snapshots.csv`, `dataset.json`:
  the same data in rwa-liquidity's sample schema, which `rwa-lens build --events` reads.
  `amount_usd` and prices are left empty; turnover uses native units.

Rerunning the pipeline for August reproduced the panel row of 14 of the 15 measured
assets; the endpoint refused the log queries for USDM. `SHA256SUMS` lists the hashes.
