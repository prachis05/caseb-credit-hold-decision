
import pandas as pd
from sqlalchemy import text

from src.load import get_database_engine


REPORT_DATE = pd.Timestamp("2026-06-30")


def run_analysis():
    engine = get_database_engine()

    queries = {
        "monthly_dso": """
            SELECT *
            FROM monthly_dso
            ORDER BY month_start
        """,

        "ar_aging": """
            SELECT *
            FROM ar_aging_by_country
        """,

        "invoice_outstanding": """
            SELECT *
            FROM invoice_outstanding_usd
        """,

        "receipt_exceptions": """
            SELECT cr.*
            FROM cash_receipts cr
            WHERE cr.applied_invoice_no IS NULL
               OR NOT EXISTS (
                   SELECT 1
                   FROM ar_invoices i
                   WHERE i.invoice_no = cr.applied_invoice_no
               )
        """
    }

    results = {}

    with engine.connect() as connection:
        for name, query in queries.items():
            results[name] = pd.read_sql(
                text(query),
                connection
            )
            print(f"{name}: {len(results[name])} rows retrieved")

    # Customer risk analysis
    invoices = results["invoice_outstanding"].copy()

    invoices["due_date"] = pd.to_datetime(
        invoices["due_date"],
        errors="coerce"
    )

    # Consider positive outstanding balances for risk ranking
    invoices = invoices[
        (invoices["outstanding_usd"] > 0)
        & (invoices["customer_country"].isin(["IN", "GB"]))
    ].copy()

    invoices["days_past_due"] = (
        REPORT_DATE - invoices["due_date"]
    ).dt.days

    invoices["overdue_usd"] = invoices[
        "outstanding_usd"
    ].where(invoices["days_past_due"] > 0, 0)

    invoices["ar_90_plus_usd"] = invoices[
        "outstanding_usd"
    ].where(invoices["days_past_due"] > 90, 0)

    results["customer_risk"] = (
        invoices.groupby(
            ["customer_country", "customer_id"],
            as_index=False
        )
        .agg(
            total_ar_usd=("outstanding_usd", "sum"),
            overdue_ar_usd=("overdue_usd", "sum"),
            ar_90_plus_usd=("ar_90_plus_usd", "sum"),
            open_invoice_count=("invoice_no", "nunique")
        )
        .sort_values(
            ["customer_country", "overdue_ar_usd"],
            ascending=[True, False]
        )
    )

    # Data quality exceptions
    all_invoices = results["invoice_outstanding"]

    results["unresolved_due_dates"] = all_invoices[
        all_invoices["due_date"].isna()
    ].copy()

    results["provisional_country_mappings"] = all_invoices[
    all_invoices["country_source"] == "Assumed from issuing entity"
    ].copy()

    print(
        f"customer_risk: "
        f"{len(results['customer_risk'])} rows generated"
    )
    print(
        f"unresolved_due_dates: "
        f"{len(results['unresolved_due_dates'])} rows"
    )
    print(
        f"provisional_country_mappings: "
        f"{len(results['provisional_country_mappings'])} rows"
    )
    print(
        f"receipt_exceptions: "
        f"{len(results['receipt_exceptions'])} rows"
    )

    print("\nAll analysis completed successfully.")

    return results
