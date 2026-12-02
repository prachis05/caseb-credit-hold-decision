
import os
# reads env variables
import pandas as pd
from sqlalchemy import create_engine, text
# creates a connection interface to mysql ; lets us execute SQL statements thorugh sqlalcehmy

def get_database_engine():
    password = os.getenv("MYSQL_PASSWORD")

    if not password:
        raise ValueError("MYSQL_PASSWORD environment variable is not set.")

    user = os.getenv("MYSQL_USER", "root")
    host = os.getenv("MYSQL_HOST", "localhost")

    connection_string = (
        f"mysql+mysqlconnector://{user}:{password}"
        f"@{host}:3306/caseb_credit_hold"
    )

    return create_engine(connection_string)


def load_data(cleaned_data):
    engine = get_database_engine()

    
    table_columns = {
        "ar_invoices": [
            "invoice_no", "company_code", "customer_id",
            "invoice_date", "due_date", "currency",
            "invoice_amount", "doc_type", "sales_order",
            "customer_country", "country_source", "due_date_source"
        ],
        "cash_receipts": [
            "receipt_id", "company_code", "customer_id",
            "receipt_date", "amount_received", "currency",
            "applied_invoice_no", "bank_ref"
        ],
        "customer_master": [
            "customer_id", "customer_name", "country", "region",
            "customer_segment", "payment_terms",
            "credit_limit_usd", "status"
        ],
        "company_codes": [
            "company_code", "entity_name", "country",
            "local_currency", "segment", "region", "source_erp"
        ],
        "fx_rates": [
            "rate_month", "from_currency", "to_currency",
            "avg_rate", "rate_source"
        ]
    }

    # Prepare and validate DataFrames before changing the database
    tables_to_load = {}

    for table_name, columns in table_columns.items():
        dataframe = cleaned_data[table_name].copy()

        missing_columns = set(columns) - set(dataframe.columns)

        if missing_columns:
            raise ValueError(
                f"{table_name} is missing columns: {missing_columns}"
            )

        tables_to_load[table_name] = dataframe[columns]

    # Delete child tables first, then load parent tables first
    delete_order = [
        "cash_receipts",
        "ar_invoices",
        "customer_master",
        "company_codes",
        "fx_rates"
    ]

    insert_order = [
        "customer_master",
        "company_codes",
        "fx_rates",
        "ar_invoices",
        "cash_receipts"
    ]

    try:
        with engine.begin() as connection:

            # Remove existing rows without dropping tables
            for table_name in delete_order:
                connection.execute(
                    text(f"DELETE FROM `{table_name}`")
                )

            # Insert the refreshed data
            for table_name in insert_order:
                dataframe = tables_to_load[table_name]

                dataframe.to_sql(
                    name=table_name,
                    con=connection,
                    if_exists="append",
                    index=False
                )

                print(
                    f"{table_name}: "
                    f"{len(dataframe)} rows loaded"
                )

        print("\nDatabase refresh completed successfully.")

    except Exception:
        print("\nDatabase refresh failed. Transaction rolled back.")
        raise

    finally:
        engine.dispose()
