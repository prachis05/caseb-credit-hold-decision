import pandas as pd

def transform_invoices(data):
    invoices = data["ar_invoices"].copy()
    print(invoices)

    invoices = invoices.drop_duplicates().copy()
    # pipeline removes exact duplicate rows

    for column in ["currency", "customer_id", "company_code", "doc_type"]:
        invoices[column] = invoices[column].astype("string").str.strip()
    invoices["currency"] = invoices["currency"].str.upper()


    # converting invoice amounts into numberic

    invoices["invoice_amount"] = pd.to_numeric(
        invoices["invoice_amount"]
        .astype(str)
        .str.replace(",", "", regex=False)
        .str.strip(),
        errors="coerce"
    )
    invoices["invoice_no"] = (
        pd.to_numeric(invoices["invoice_no"], errors="coerce")
        .astype("Int64")
        .astype("string")
    )

    invoices["invoice_date"] = pd.to_datetime(
        invoices["invoice_date"],
        format="mixed",
        dayfirst=True,
        errors="coerce"
    )

    invoices["due_date"] = pd.to_datetime(
        invoices["due_date"],
        format="mixed",
        dayfirst=True,
        errors="coerce"
    )

    # Getting payment terms from Customer Master
    # Since due sates ar emissing for some invoices 
    # I calculated due dates using payment terms from customer_master

    customers_terms = data["customer_master"][["customer_id", "payment_terms"]].copy()
    #customer_terms contains customer_id alongside thier payment terms

    invoices = invoices.merge(
        customers_terms,
        on = "customer_id",
        how="left"
    )
    # merge() jois two DataFrames, similar to a SQL Join
    # so it performs left join on invoices and cutomer terms
    #how="left" : Keep every invoice from the left Data Frame
    # Extracting payment dasy from payment terms

    invoices["payment_days"] = pd.to_numeric(
        invoices["payment_terms"]
        .astype("string") # converts payment terms col into pandas string data
        .str.extract(r"(\d+)", expand=False), # uses regex to extract digits, expand=False ----> returns series instead of dataframe
        errors="coerce"
    ) # because of last line missing or invalid values becomes NaN
    # Extract payment days from payment terms

    missing_due = invoices["due_date"].isna() # identify invoices with missing due dates. isna() returns a boolean series
    # True/False value is stored in missing_due
    can_reconstruct = (
        missing_due
        & invoices["invoice_date"].notna()
        & invoices["payment_days"].notna()
    ) # we can construct due date only if these conditions meet i.e -- > due data is missing, invoice data is available, payment days are availble 

    invoices.loc[can_reconstruct, "due_date"] = (
        invoices.loc[can_reconstruct, "invoice_date"]
        + pd.to_timedelta(
            invoices.loc[can_reconstruct, "payment_days"],
            unit="D"
        )
    ) # Actual reconstruction happens here
    # loc selects rows and col using labels and boolean conditions
    # here it selects --> 1. only rows where can reconstruct is True , only the due_date col
    # to_timedelta ---> converts payment days into time duration add paymetn duraction to the invoice date
    # reconstructed due date is assigned to the original due date col

    invoices["due_date_source"] = "Original source"
    invoices.loc[
        can_reconstruct, "due_date_source"
    ] = "Reconstructed from payment terms"

    invoices.loc[
        invoices["due_date"].isna(), "due_date_source"
    ] = "Missing - unresolved"

    # Map customer country from Customer Master
    customer_master = data["customer_master"].copy()

    country_map = customer_master.set_index(
        "customer_id"
    )["country"]
    # creating a country lookup
    # set index makes customer_id as index

    invoices["customer_country"] = invoices["customer_id"].map(
        country_map
    )# .map() looks each invoices customer_id in country_map and adds new col as customer_country

    invoices["customer_master_match"] = (
        invoices["customer_id"].isin(customer_master["customer_id"])
    )#it checks whether each invoice customer id exists in customer master

    # Use issuing entity country for unmatched customers
    company_lookup = data["company_codes"].set_index("company_code")
    # company_lookup 
    unmatched = ~invoices["customer_master_match"]
    # identifying invoices whose customers are missing form the customer master
    invoices.loc[unmatched, "customer_country"] = (
        invoices.loc[unmatched, "company_code"]
        .map(company_lookup["country"])
    ) # for unmatched customer it assigns issuing company's country as a provisional country value
    

    invoices["country_source"] = "Customer Master"
    invoices.loc[
        unmatched, "country_source"
    ] = "Assumed from issuing entity"

    # Remove helper columns not needed in the final invoice table
    invoices = invoices.drop(
        columns=["payment_terms", "payment_days"]
    )

    return invoices


def transform_receipts(data, invoices):
    receipts = data["cash_receipts"].copy()

    # Remove completely identical rows
    receipts = receipts.drop_duplicates().copy()

    # Standardize text fields
    for column in ["currency", "receipt_id", "customer_id", "company_code"]:
        receipts[column] = (
            receipts[column].astype("string").str.strip() # converts value to string format and removes leading and trailing whitesapces
        )

    receipts["currency"] = receipts["currency"].str.upper() # converts currency code to uppercase


    # Convert receipt amounts to numeric
    receipts["amount_received"] = pd.to_numeric(
        receipts["amount_received"],
        errors="coerce"
    ) 

    # Standardize applied invoice numbers
    def clean_invoice_number(value):
        if pd.isna(value):
            return pd.NA

        number = pd.to_numeric(value, errors="coerce")

        if pd.isna(number):
            return str(value).strip()

        return str(int(number))

    receipts["applied_invoice_no"] = (
        receipts["applied_invoice_no"].apply(clean_invoice_number)
    )

    # Identify receipts linked to invoices that do not exist
    invoice_numbers = set(invoices["invoice_no"].dropna()) # selects invoice number form invoices 

    unmatched = (
        receipts["applied_invoice_no"].notna() # checks whether recipt has invoice no
        & ~receipts["applied_invoice_no"].isin(invoice_numbers) # unmatcehd is true when the recipt has invoice number but that invoice number does not exist in invoice
    )

    receipts["receipt_status"] = "Applied"
    receipts.loc[
        receipts["applied_invoice_no"].isna(),
        "receipt_status"
    ] = "Unapplied"

    receipts.loc[
        unmatched, "receipt_status"
    ] = "Unmatched invoice reference"

    return receipts

def transform_fx(data):
    fx = data["fx_rates"].copy()

    fx["rate_month"] = fx["rate_month"].astype(str).str.strip()
    fx["from_currency"] = fx["from_currency"].astype(str).str.strip().str.upper()
    fx["to_currency"] = fx["to_currency"].astype(str).str.strip().str.upper()
    fx["avg_rate"] = pd.to_numeric(fx["avg_rate"], errors="coerce")

    fx["rate_source"] = "Original"

    # Average duplicate EUR March 2026 rates
    eur_mask = (
        (fx["from_currency"] == "EUR")
        & (fx["rate_month"] == "2026-03")
    )

    if eur_mask.sum() > 1:
        average_rate = fx.loc[eur_mask, "avg_rate"].mean()

        fx = fx.loc[~eur_mask].copy()

        fx = pd.concat([
            fx,
            pd.DataFrame([{
                "rate_month": "2026-03",
                "from_currency": "EUR",
                "to_currency": "USD",
                "avg_rate": average_rate,
                "rate_source": "Duplicate rates averaged"
            }])
        ], ignore_index=True)

    # Reconstruct missing BRL May 2026 rate
    brl_april = fx.loc[
        (fx["from_currency"] == "BRL")
        & (fx["rate_month"] == "2026-04"),
        "avg_rate"
    ]

    brl_june = fx.loc[
        (fx["from_currency"] == "BRL")
        & (fx["rate_month"] == "2026-06"),
        "avg_rate"
    ]

    brl_may_exists = (
        (fx["from_currency"] == "BRL")
        & (fx["rate_month"] == "2026-05")
    ).any()

    if len(brl_april) and len(brl_june) and not brl_may_exists:
        may_rate = (brl_april.iloc[0] + brl_june.iloc[0]) / 2

        fx = pd.concat([
            fx,
            pd.DataFrame([{
                "rate_month": "2026-05",
                "from_currency": "BRL",
                "to_currency": "USD",
                "avg_rate": may_rate,
                "rate_source": "Interpolated from April and June"
            }])
        ], ignore_index=True)

    # Correct the INR April rate if the original value is 73.828
    inr_mask = (
        (fx["from_currency"] == "INR")
        & (fx["rate_month"] == "2026-04")
        & (fx["avg_rate"] == 73.828)
    )

    fx.loc[inr_mask, "avg_rate"] = 1 / 73.828
    fx.loc[
        inr_mask, "rate_source"
    ] = "Inverted source rate (1 / 73.828)"

    # Remove duplicate currency-month combinations
    fx = fx.drop_duplicates(
        subset=["rate_month", "from_currency", "to_currency"]
    )

    return fx



def transform_data(data):
    invoices = transform_invoices(data)
    receipts = transform_receipts(data, invoices)
    fx = transform_fx(data)

    cleaned_data = {
        "ar_invoices": invoices,
        "cash_receipts": receipts,
        "customer_master": data["customer_master"].copy(),
        "company_codes": data["company_codes"].copy(),
        "fx_rates": fx
    }

    return cleaned_data
