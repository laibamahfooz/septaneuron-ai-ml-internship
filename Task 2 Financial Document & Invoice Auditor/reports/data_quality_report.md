# Day 1 Raw Invoice Data Quality Audit Report

## Overview
A programmatic audit was performed across **50,000** invoice headers (`invoices.csv`) and **150,000** line items (`line_items.csv`) relative to the `2026-12-22` UTC snapshot. While the raw source files remain unaltered, statistical profiling revealed critical schema, referential, and arithmetic anomalies across six currencies (`USD`, `PKR`, `EUR`, `GBP`, `AED`, and `CAD`) that require automated remediation before downstream modeling.

## Key Data Quality Issues & Business Impact
1. **Arithmetic & Tax Rate Anomalies:** Across `invoices.csv`, **295** records contain out-of-bounds `tax_rate` values (`-999`, `18.00`, `5.00`, and `1.25`), causing **295** `tax_amount` calculation failures and **435** `total_amount` mismatches. In `line_items.csv`, **1,250** rows fail `line_total` arithmetic checks (`quantity × unit_price`). Uncorrected, these errors corrupt financial reporting and automated tax compliance.
2. **Invalid Line-Item Quantities & Prices:** Exactly **460** line items record non-positive quantities and **210** contain negative `unit_price` values, distorting revenue aggregation and unit-cost distributions.
3. **Referential & Key Integrity Failures:** The header dataset contains **250** duplicate `invoice_id` entries beyond their first occurrence, while **240** line items are orphaned without matching header IDs. Joining these tables prior to deduplication would multiply line items and double-count liabilities.
4. **Missing Values & Future Timestamps:** Missing data affects `vendor_id` (**505** rows / `1.01%`), `total_amount` (`0.36%`), and `tax_amount` (`0.29%`), alongside minor gaps in line-item quantities (`0.10%`), prices (`0.12%`), and totals (`0.0867%`). Additionally, **195** invoices carry dates after `2026-12-22`, and **555** currency codes exhibit whitespace or lowercase formatting inconsistencies.

## Recommended Solutions
In the next pipeline phase, we will implement deterministic validation scripts using **Python**, **Pandas**, and **NumPy** to standardize currency strings, recompute recoverable totals, and route unrecoverable anomalies (duplicate keys, missing vendors, negative prices, out-of-bounds tax rates, and future dates) to `data/quarantine/` with structured error flags, backed by **Pytest** regression suites.