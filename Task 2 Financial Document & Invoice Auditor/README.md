# Financial Invoice Auditing Pipeline (Week 1)

## Project Overview
This repository implements the initial data ingestion and auditing pipeline for a financial invoice auditing system. Built strictly with **Python**, **Pandas**, **NumPy**, and **Pytest**, it profiles raw invoice headers (`invoices.csv`) and line-item records (`line_items.csv`) against the `2026-12-22` UTC snapshot without modifying the source files.

## Repository Structure
```text
├── configs/                      # Configuration files
├── data/
│   ├── raw/                      # Immutable raw CSV datasets (excluded from Git)
│   └── quarantine/               # Directory for future quarantine workflows
├── reports/
│   ├── day1_invoice_audit.json   # Programmatically generated statistical & anomaly report
│   └── data_quality_report.md    # 300-word summary of audit findings and impacts
├── src/
│   └── audit_raw_invoices.py     # Main ingestion and auditing script
├── tests/
│   └── test_audit.py             # Pytest unit tests for audit logic
├── .gitignore
├── README.md
└── requirements.txt
```

## Installation & Environment Setup
1. **Clone the repository:**
   ```bash
   git clone https://github.com/laibamahfooz/septaneuron-ai-ml-internship
   cd septaneuron-ai-ml-internship
   ```
2. **Create and activate a Python virtual environment:**
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```
3. **Install pinned dependencies (`pandas`, `numpy`, `pytest`):**
   ```bash
   pip install -r requirements.txt
   ```

## Dataset Setup
1. Extract `Invoice_Audit_Interns.zip`.
2. Place `invoices.csv` (50,000 rows) and `line_items.csv` (150,000 rows) inside `data/raw/`.

## Execution & Testing
* **Run the audit pipeline:**
  ```bash
  python src/audit_raw_invoices.py
  ```
  This outputs the full audit metrics to `reports/day1_invoice_audit.json`.

* **Run unit tests with Pytest:**
  ```bash
  pytest
  ```

## Summary of Audit Findings
* **Distinct Vendors (Trimmed):** `1,200`
* **Duplicate Invoice IDs (Beyond First):** `250`
* **Normalized Currency Distribution:** `USD` (`17,276`), `PKR` (`10,904`), `EUR` (`7,183`), `GBP` (`7,009`), `AED` (`4,555`), `CAD` (`3,073`)
* **Total Amount Quantiles (Pooled Check Only):** `p01`: `12.6714`, `p05`: `41.3095`, `p50`: `804.345`, `p95`: `371,715.884`, `p99`: `1,071,535.153`
* **Key Data Quality Anomalies:**
  * **Invoices:** `505` missing `vendor_id` (`1.01%`), `250` duplicate `invoice_id`s, `195` future dates (`> 2026-12-22`), `295` out-of-bounds tax rates, `295` tax arithmetic failures, and `435` total arithmetic failures.
  * **Line Items:** `460` non-positive quantities, `210` negative unit prices, `1,250` line-total arithmetic failures, and `240` orphan line items.
