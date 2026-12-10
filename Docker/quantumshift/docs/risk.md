# How risk is scored

1. **Algorithm** (`vulnerability`): RSA/ECC/DH/DSA = 1.0 (Shor). SHA/AES are low (Grover). MD5/SHA-1 get 0.5 for classical weakness. Hybrid post-quantum groups = 0.
2. **Usage**: key exchange (harvest-now-decrypt-later) weighs most; signatures less because forging needs a quantum computer *at signing time*.
3. **Data lifetime (Mosca)**: X = `retention_years` of the finding's data class, Y = `migration_years`, Z = `years_to_crqc`. If `X + Y > Z` the factor is 0.6 to 1.0 (growing with the margin); otherwise 0.2 to 0.6. Usages that are less retention-driven (signatures, hashing, KDF) blend toward 1.0 via `lifetime_sensitivity`.
4. **Exposure** (public/internal/unknown) and **sensitivity** (low..critical) come from `path_rules` and data classes; TLS endpoints count as public.
5. **Confidence** scales the final score (×0.5 to ×1.0).

Every number is an assumption and is configurable in `risk_weights.yml`. Z in particular is a planning value, not a forecast.
