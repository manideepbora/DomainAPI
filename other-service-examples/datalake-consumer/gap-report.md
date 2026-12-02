# Vocabulary gap report — datalake-consumer

Historical sample output generated 2026-09-18 against vocabulary `2026.Q2.4`.
This is not a current scan; regenerate it with `vocab init` before using its
counts or locations as a migration backlog.

## Summary

| | Count |
|---|---|
| Fields scanned | 5 |
| Already canonical | 2 |
| Unmapped (no concept reference) | 2 |
| **Conflicts with canonical** | **0** |
| Referencing deprecated concepts | 0 |
| Provisional concept warnings | 1 |

## Unmapped fields, by likely domain

These fields are grandfathered by `.vocab-baseline.yaml` in ratchet mode.
Confirm migration priority with the service and business owners.

### pnl (2)

| Field | Location | Suggested concept |
|---|---|---|
| `ts_profit_loss` | `specs/pnl.openapi.yaml:40` | `pnl/v1/profit_loss` |
| `ts_realized_gain_loss` | `specs/pnl.openapi.yaml:43` | `pnl/v1/profit_loss` |
## Provisional concept references

`settlement_currency` references `local/pnl/settlement_currency`. The current
validator warns but does not block, open a proposal, or enforce an expiry.
Formalize it through a reviewed vocabulary change.

## What to do next

1. No canonical conflicts were reported in this historical scan.
2. CI is already configured for `mode: ratchet`; new unmapped fields block, while baseline entries remain exempt.
3. Review the two unmapped fields with the service and business owners; remove baseline entries only after migration.
4. Submit a reviewed vocabulary change for the provisional concept; it has no automatic expiry.
5. Use `mode: strict` after the baseline is fully retired and validated.
