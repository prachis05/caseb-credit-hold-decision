
from pathlib import Path
import pandas as pd

from src.extract import extract_data
from src.transform import transform_data
from src.load import load_data
from src.analysis import run_analysis


def main():
    print("\n===== CREDIT HOLD ANALYSIS PIPELINE =====")

    print("\n1. EXTRACT")
    raw_data = extract_data()

    print("\n2. TRANSFORM")
    cleaned_data = transform_data(raw_data)

    print("\n3. LOAD")
    load_data(cleaned_data)

    print("\n4. ANALYZE")
    results = run_analysis()

    print("\n5. EXPORT")

    output_dir = Path("output")
    output_dir.mkdir(exist_ok=True)

    output_file = output_dir / "credit_hold_analysis.xlsx"

    with pd.ExcelWriter(output_file, engine="openpyxl") as writer:
        sheet_names = {
            "monthly_dso": "Monthly DSO",
            "ar_aging": "AR Aging",
            "customer_risk": "Customer Risk",
            "unresolved_due_dates": "Due Date Issues",
            "provisional_country_mappings": "Country Issues",
            "receipt_exceptions": "Receipt Issues"
        }

        for key, sheet in sheet_names.items():
            results[key].to_excel(
                writer,
                sheet_name=sheet,
                index=False
            )

    print(f"\nReport saved: {output_file}")
    print("\n===== PIPELINE COMPLETED =====")


if __name__ == "__main__":
    main()
