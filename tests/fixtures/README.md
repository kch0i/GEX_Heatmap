# Test fixtures

All data here is synthetic. Do not add real market data.

- `*.json`: calculation-core inputs in the `chain_snapshot_v1` format.
- `expected/*.json`: reference results (`gex_expected_v1`), produced by `tests/vectors/generate.py`
  from a third-party Black-Scholes library (vollib) and plain arithmetic.

How to compare a result with an expected file:

- Only the fields present in the expected file are checked.
- `null` in the expected file must be `null` in the result (never `0`).
- Money-like fields (`gex*`, `dex*`): relative tolerance `money_rel`, absolute `money_abs`.
- `vex*`, `cex*`: `vex_cex_rel` / `vex_cex_abs` (the reference values use finite differences).
- Price levels (`call_wall`, `put_wall`, `gamma_flip`, `gamma_flip_all`, strikes `K`): `price_abs`.
- `zero_gamma`: absolute tolerance `0.01 * spot * sweep_step`.
- Ratios (`coverage_oi`, `gamma_src_vs_bs_median_rel_diff`): `ratio_abs`.
- Counts and strings must match exactly. Lists must match in order and length.
- If the expected file has `"error": "ValueError"`, `compute()` must raise `ValueError` for that input
  and return nothing.

Regenerate with `python tests/vectors/generate.py`; the self-check test fails if the committed
files differ from a fresh run.
