from pathlib import Path
import pandas as pd

DATA_DIR = Path("input_data")

FILES = {
    "ar_invoices": "ar_invoices.csv",
    "cash_receipts": "cash_receipts.csv",
    "customer_master": "customer_master.csv",
    "company_codes": "company_codes.csv",
    "fx_rates": "fx_rates.csv"
}
def extract_data():
    data = {}
    for name, filename in FILES.items():
        file_path = DATA_DIR/filename
        if not file_path.exists():
            raise FileNotFoundError
        data[name] = pd.read_csv(file_path)
        print(
            f"{name}: "
            f"{len(data[name])} rows extracted"
        )

    print("\nAll five datasets extracted successfully.")

    return data