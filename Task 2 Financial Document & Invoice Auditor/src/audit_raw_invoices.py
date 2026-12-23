import json
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from pathlib import Path
from typing import Dict, Optional, Tuple
import numpy as np
import pandas as pd

SNAPSHOT_DATE = pd.Timestamp("2026-12-22")
UNUSUAL_TOKENS = {"null", "none", "nan", "unknown", "tbd", "error", "-", "--", "?"}


def read_raw_csv(file_path: Path) -> pd.DataFrame:
    """Read UTF-8 CSV preserving raw strings without auto-converting tokens."""
    if not file_path.exists():
        raise FileNotFoundError(f"Missing required dataset file: {file_path}")
    return pd.read_csv(
        file_path,
        dtype=str,
        encoding="utf-8",
        keep_default_na=False,
    )


def analyze_missing_and_unusual(df: pd.DataFrame) -> Tuple[Dict[str, float], Dict[str, int]]:
    """
    Treat empty fields ('') and 'N/A' (case-insensitive after strip) as missing.
    Count other unusual placeholder values separately.
    """
    missing_pct = {}
    unusual_counts = {}
    total_rows = len(df)

    for col in df.columns:
        stripped = df[col].str.strip()
        lowered = stripped.str.lower()

        is_missing = (stripped == "") | (lowered == "n/a")
        missing_pct[col] = round(float(is_missing.sum() / total_rows * 100), 4) if total_rows > 0 else 0.0

        is_unusual = (~is_missing) & lowered.isin(UNUSUAL_TOKENS)
        unusual_counts[col] = int(is_unusual.sum())

    return missing_pct, unusual_counts


def is_missing_series(series: pd.Series) -> pd.Series:
    """Boolean mask for empty fields and 'N/A'."""
    stripped = series.str.strip()
    return (stripped == "") | (stripped.str.lower() == "n/a")


def compute_quantiles(series: pd.Series) -> Optional[Dict[str, float]]:
    """Calculate p01, p05, p50, p95, p99 using linear interpolation via NumPy."""
    clean = series.dropna()
    if clean.empty:
        return None
    q = np.percentile(clean, [1, 5, 50, 95, 99], method="linear")
    return {
        "p01": round(float(q[0]), 4),
        "p05": round(float(q[1]), 4),
        "p50": round(float(q[2]), 4),
        "p95": round(float(q[3]), 4),
        "p99": round(float(q[4]), 4),
    }


def audit_datasets(invoices_df: pd.DataFrame, items_df: pd.DataFrame) -> dict:
    """Execute full Week 1 invoice and line-item audit using Pandas and NumPy."""
    # 1. Missing percentages & unusual tokens
    inv_missing_pct, inv_unusual = analyze_missing_and_unusual(invoices_df)
    item_missing_pct, item_unusual = analyze_missing_and_unusual(items_df)

    # 2. Duplicate header IDs beyond first occurrence (before joining)
    inv_id_missing = is_missing_series(invoices_df["invoice_id"])
    valid_inv_ids = invoices_df.loc[~inv_id_missing, "invoice_id"].str.strip()
    duplicate_invoice_ids = int(valid_inv_ids.duplicated(keep="first").sum())

    # Duplicate line_item_id beyond first occurrence
    item_id_missing = is_missing_series(items_df["line_item_id"])
    valid_item_ids = items_df.loc[~item_id_missing, "line_item_id"].str.strip()
    duplicate_line_item_ids = int(valid_item_ids.duplicated(keep="first").sum())

    # 3. Distinct vendors after trimming spaces and excluding missing IDs
    vendor_missing = is_missing_series(invoices_df["vendor_id"])
    distinct_vendors = int(
        invoices_df.loc[~vendor_missing, "vendor_id"].str.strip().nunique()
    )

    # 4. Currency & tax_rate distributions (as received + normalized currency)
    currency_as_received = invoices_df["currency"].value_counts().to_dict()

    norm_currency = invoices_df["currency"].str.strip().str.upper()
    norm_currency = norm_currency.mask(is_missing_series(invoices_df["currency"]), "MISSING")
    currency_normalized = norm_currency.value_counts().to_dict()

    tax_rate_as_received = invoices_df["tax_rate"].value_counts().to_dict()

    # 5. Total amount quantiles (pooled & by normalized currency)
    tot_missing = is_missing_series(invoices_df["total_amount"])
    tot_numeric = pd.to_numeric(
        invoices_df["total_amount"].str.strip().mask(tot_missing), errors="coerce"
    )
    unparseable_total_amount = int((~tot_missing & tot_numeric.isna()).sum())

    pooled_quantiles = compute_quantiles(tot_numeric)

    quantiles_by_currency = {}
    for curr, group_vals in tot_numeric.groupby(norm_currency):
        q_res = compute_quantiles(group_vals)
        if q_res is not None:
            quantiles_by_currency[curr] = q_res

    # 6. Date checks (Snapshot date: 2026-12-22)
    inv_date_missing = is_missing_series(invoices_df["invoice_date"])
    parsed_inv_dates = pd.to_datetime(
        invoices_df["invoice_date"].str.strip().mask(inv_date_missing),
        format="%Y-%m-%d",
        errors="coerce",
    )
    invalid_invoice_dates = int((~inv_date_missing & parsed_inv_dates.isna()).sum())
    future_invoice_dates = int((parsed_inv_dates > SNAPSHOT_DATE).sum())

    due_date_missing = is_missing_series(invoices_df["due_date"])
    parsed_due_dates = pd.to_datetime(
        invoices_df["due_date"].str.strip().mask(due_date_missing),
        format="%Y-%m-%d",
        errors="coerce",
    )
    invalid_due_dates = int((~due_date_missing & parsed_due_dates.isna()).sum())
    due_before_invoice_date = int((parsed_due_dates < parsed_inv_dates).sum())

    # 7. Tax rate validation (0 to 1 inclusive)
    tax_rate_missing = is_missing_series(invoices_df["tax_rate"])
    tax_rate_num = pd.to_numeric(
        invoices_df["tax_rate"].str.strip().mask(tax_rate_missing), errors="coerce"
    )
    unparseable_tax_rates = int((~tax_rate_missing & tax_rate_num.isna()).sum())
    out_of_bounds_tax_rates = int(((tax_rate_num < 0) | (tax_rate_num > 1)).sum())

    # 8. Header arithmetic checks (ROUND_HALF_UP, diff > 0.01)
    sub_missing = is_missing_series(invoices_df["subtotal"])
    tax_amt_missing = is_missing_series(invoices_df["tax_amount"])

    header_tax_missing_inputs = int((sub_missing | tax_rate_missing | tax_amt_missing).sum())
    header_total_missing_inputs = int((sub_missing | tax_amt_missing | tot_missing).sum())

    tax_calc_failures = 0
    total_calc_failures = 0

    for row in invoices_df[["subtotal", "tax_rate", "tax_amount", "total_amount"]].itertuples(index=False):
        sub_s, rate_s, tax_s, tot_s = (x.strip() for x in row)
        if not (sub_s == "" or sub_s.lower() == "n/a" or rate_s == "" or rate_s.lower() == "n/a" or tax_s == "" or tax_s.lower() == "n/a"):
            try:
                sub_d = Decimal(sub_s)
                rate_d = Decimal(rate_s)
                tax_d = Decimal(tax_s)
                expected_tax = (sub_d * rate_d).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                if abs(tax_d - expected_tax) > Decimal("0.01"):
                    tax_calc_failures += 1
            except InvalidOperation:
                pass

        if not (sub_s == "" or sub_s.lower() == "n/a" or tax_s == "" or tax_s.lower() == "n/a" or tot_s == "" or tot_s.lower() == "n/a"):
            try:
                sub_d = Decimal(sub_s)
                tax_d = Decimal(tax_s)
                tot_d = Decimal(tot_s)
                expected_tot = sub_d + tax_d
                if abs(tot_d - expected_tot) > Decimal("0.01"):
                    total_calc_failures += 1
            except InvalidOperation:
                pass

    # 9. Line-item validation (positive whole quantities, nonnegative prices, line_total math, orphans)
    qty_missing = is_missing_series(items_df["quantity"])
    price_missing = is_missing_series(items_df["unit_price"])
    ltot_missing = is_missing_series(items_df["line_total"])

    qty_num = pd.to_numeric(items_df["quantity"].str.strip().mask(qty_missing), errors="coerce")
    price_num = pd.to_numeric(items_df["unit_price"].str.strip().mask(price_missing), errors="coerce")

    non_positive_quantities = int((qty_num <= 0).sum())
    non_whole_quantities = int((qty_num.notna() & (qty_num % 1 != 0)).sum())
    negative_unit_prices = int((price_num < 0).sum())

    line_math_missing_inputs = int((qty_missing | price_missing | ltot_missing).sum())
    line_total_calc_failures = 0

    for row in items_df[["quantity", "unit_price", "line_total"]].itertuples(index=False):
        q_s, p_s, lt_s = (x.strip() for x in row)
        if not (q_s == "" or q_s.lower() == "n/a" or p_s == "" or p_s.lower() == "n/a" or lt_s == "" or lt_s.lower() == "n/a"):
            try:
                q_d = Decimal(q_s)
                p_d = Decimal(p_s)
                lt_d = Decimal(lt_s)
                expected_lt = (q_d * p_d).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                if abs(lt_d - expected_lt) > Decimal("0.01"):
                    line_total_calc_failures += 1
            except InvalidOperation:
                pass

    # Referential integrity (orphan line items)
    item_inv_id_missing = is_missing_series(items_df["invoice_id"])
    valid_item_inv_ids = items_df.loc[~item_inv_id_missing, "invoice_id"].str.strip()
    orphan_line_items = int((~valid_item_inv_ids.isin(set(valid_inv_ids))).sum())

    return {
        "audit_metadata": {
            "snapshot_date_utc": "2026-12-22",
            "invoices_row_count": int(len(invoices_df)),
            "line_items_row_count": int(len(items_df)),
        },
        "missing_value_percentages": {
            "invoices": inv_missing_pct,
            "line_items": item_missing_pct,
        },
        "unusual_placeholder_counts": {
            "invoices": inv_unusual,
            "line_items": item_unusual,
        },
        "entity_counts": {
            "distinct_vendors_trimmed": distinct_vendors,
            "duplicate_invoice_ids_beyond_first": duplicate_invoice_ids,
            "duplicate_line_item_ids_beyond_first": duplicate_line_item_ids,
        },
        "distributions": {
            "currency_as_received": currency_as_received,
            "currency_normalized": currency_normalized,
            "tax_rate_as_received": tax_rate_as_received,
        },
        "total_amount_quantiles": {
            "pooled_check_only": pooled_quantiles,
            "by_normalized_currency": quantiles_by_currency,
            "unparseable_total_amount_count": unparseable_total_amount,
        },
        "data_quality_issues": {
            "invoices": {
            "missing_vendor_ids": int(vendor_missing.sum()),
            "duplicate_invoice_ids": duplicate_invoice_ids,
            "future_invoice_dates_after_2026_12_22": future_invoice_dates,
            "invalid_format_invoice_dates": invalid_invoice_dates,
            "invalid_format_due_dates": invalid_due_dates,
            "due_date_before_invoice_date": due_before_invoice_date,
            "out_of_bounds_tax_rates": out_of_bounds_tax_rates,
            "unparseable_tax_rates": unparseable_tax_rates,
            "tax_amount_missing_inputs": header_tax_missing_inputs,
            "tax_amount_arithmetic_failures": tax_calc_failures,
            "total_amount_missing_inputs": header_total_missing_inputs,
            "total_amount_arithmetic_failures": total_calc_failures,
            },
            "line_items": {
            "non_positive_quantities": non_positive_quantities,
            "non_whole_quantities": non_whole_quantities,
            "negative_unit_prices": negative_unit_prices,
            "line_total_missing_inputs": line_math_missing_inputs,
            "line_total_arithmetic_failures": line_total_calc_failures,
            "orphan_line_items": orphan_line_items,
            },
        },
    }

def main() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    raw_dir = base_dir / "data" / "raw"
    reports_dir = base_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    invoices_df = read_raw_csv(raw_dir / "invoices.csv")
    items_df = read_raw_csv(raw_dir / "line_items.csv")

    audit_results = audit_datasets(invoices_df, items_df)

    output_path = reports_dir / "day1_invoice_audit.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(audit_results, f, indent=4)

    print(f"Audit completed successfully. Output written to {output_path}")

if __name__ == "__main__":
    main()