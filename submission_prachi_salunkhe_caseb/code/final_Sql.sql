-- Case B: Credit Hold Decision Analysis
-- MySQL 8+
-- Assumes the five cleaned source tables already exist in caseb_credit_hold.
-- FX corrections (EUR duplicate average, BRL May interpolation, INR inversion)
-- are performed in the Python ETL transformation step.

USE caseb_credit_hold;

-- 1. Invoice-level outstanding AR as of 30-Jun-2026.
-- Credit notes retain their negative source amounts.
-- Only receipts linked to an invoice and received by the cut-off are deducted.
SELECT * FROM invoice_outstanding LIMIT 5;
CREATE OR REPLACE VIEW invoice_outstanding AS
SELECT
    i.invoice_no,
    i.company_code,
    i.customer_id,
    i.customer_country,
    i.country_source,
    i.invoice_date,
    i.due_date,
    i.currency,
    i.invoice_amount,
    i.doc_type,
    COALESCE(r.applied_cash, 0) AS total_applied_cash,
    i.invoice_amount - COALESCE(r.applied_cash, 0) AS outstanding_local

FROM ar_invoices AS i

LEFT JOIN (
    SELECT
        applied_invoice_no,
        SUM(amount_received) AS applied_cash
    FROM cash_receipts
    WHERE receipt_date <= '2026-06-30'
      AND applied_invoice_no IS NOT NULL
    GROUP BY applied_invoice_no
) AS r
    ON r.applied_invoice_no = i.invoice_no

WHERE i.invoice_date <= '2026-06-30';


-- 2. Convert invoice outstanding balances to USD using invoice-month FX.
CREATE OR REPLACE VIEW invoice_outstanding_usd AS
SELECT
    io.*,
    fx.avg_rate AS invoice_month_fx_rate,
    io.outstanding_local * fx.avg_rate AS outstanding_usd
FROM invoice_outstanding AS io
LEFT JOIN fx_rates AS fx
    ON fx.rate_month = DATE_FORMAT(io.invoice_date, '%Y-%m')
   AND fx.from_currency = io.currency
   AND fx.to_currency = 'USD';


-- 3. Monthly DSO: Jan-Jun 2026.
-- Open AR is valued at invoice-month FX.
-- Net sales include invoices and credit notes, using a rolling 3-month window.
CREATE OR REPLACE VIEW monthly_dso AS
WITH months AS (
    SELECT DATE('2026-01-01') AS month_start
    UNION ALL SELECT DATE('2026-02-01')
    UNION ALL SELECT DATE('2026-03-01')
    UNION ALL SELECT DATE('2026-04-01')
    UNION ALL SELECT DATE('2026-05-01')
    UNION ALL SELECT DATE('2026-06-01')
),
invoice_monthly_balances AS (
    SELECT
        m.month_start,
        i.invoice_no,
        (
            i.invoice_amount - COALESCE(SUM(r.amount_received), 0)
        ) * fx.avg_rate AS outstanding_usd
    FROM months AS m
    JOIN ar_invoices AS i
        ON i.invoice_date <= LAST_DAY(m.month_start)
    JOIN fx_rates AS fx
        ON fx.rate_month = DATE_FORMAT(i.invoice_date, '%Y-%m')
       AND fx.from_currency = i.currency
       AND fx.to_currency = 'USD'
    LEFT JOIN cash_receipts AS r
        ON r.applied_invoice_no = i.invoice_no
       AND r.receipt_date <= LAST_DAY(m.month_start)
    GROUP BY
        m.month_start, i.invoice_no, i.invoice_amount, fx.avg_rate
),
monthly_open_ar AS (
    SELECT
        month_start,
        SUM(outstanding_usd) AS open_ar_usd
    FROM invoice_monthly_balances
    GROUP BY month_start
),
monthly_sales AS (
    SELECT
        STR_TO_DATE(DATE_FORMAT(i.invoice_date, '%Y-%m-01'), '%Y-%m-%d')
            AS sales_month,
        SUM(i.invoice_amount * fx.avg_rate) AS net_sales_usd
    FROM ar_invoices AS i
    JOIN fx_rates AS fx
        ON fx.rate_month = DATE_FORMAT(i.invoice_date, '%Y-%m')
       AND fx.from_currency = i.currency
       AND fx.to_currency = 'USD'
    WHERE i.invoice_date BETWEEN '2025-11-01' AND '2026-06-30'
    GROUP BY sales_month
),
rolling_sales AS (
    SELECT
        m.month_start,
        SUM(s.net_sales_usd) AS rolling_3_month_net_sales_usd,
        DATEDIFF(
            LAST_DAY(m.month_start),
            DATE_SUB(m.month_start, INTERVAL 2 MONTH)
        ) + 1 AS days_in_period
    FROM months AS m
    LEFT JOIN monthly_sales AS s
        ON s.sales_month BETWEEN
           DATE_SUB(m.month_start, INTERVAL 2 MONTH) AND m.month_start
    GROUP BY m.month_start
)
SELECT
    o.month_start,
    LAST_DAY(o.month_start) AS month_end,
    ROUND(o.open_ar_usd, 2) AS open_ar_usd,
    ROUND(s.rolling_3_month_net_sales_usd, 2)
        AS rolling_3_month_net_sales_usd,
    s.days_in_period,
    ROUND(
        o.open_ar_usd / NULLIF(s.rolling_3_month_net_sales_usd, 0)
        * s.days_in_period,
        2
    ) AS dso_days
FROM monthly_open_ar AS o
JOIN rolling_sales AS s
    ON s.month_start = o.month_start;


select * from monthly_dso limit 10;

-- Country-level AR aging as of 30-Jun-2026.
-- Unknown due dates remain a separate bucket.
CREATE OR REPLACE VIEW ar_aging_by_country AS

SELECT
    customer_country,

    ROUND(SUM(CASE
        WHEN due_date IS NOT NULL
         AND DATEDIFF('2026-06-30', due_date) <= 0
        THEN outstanding_usd ELSE 0
    END), 2) AS current_ar,

    ROUND(SUM(CASE
        WHEN DATEDIFF('2026-06-30', due_date) BETWEEN 1 AND 30
        THEN outstanding_usd ELSE 0
    END), 2) AS overdue_1_30,

    ROUND(SUM(CASE
        WHEN DATEDIFF('2026-06-30', due_date) BETWEEN 31 AND 60
        THEN outstanding_usd ELSE 0
    END), 2) AS overdue_31_60,

    ROUND(SUM(CASE
        WHEN DATEDIFF('2026-06-30', due_date) BETWEEN 61 AND 90
        THEN outstanding_usd ELSE 0
    END), 2) AS overdue_61_90,

    ROUND(SUM(CASE
        WHEN DATEDIFF('2026-06-30', due_date) > 90
        THEN outstanding_usd ELSE 0
    END), 2) AS overdue_90_plus,

    ROUND(SUM(CASE
        WHEN due_date IS NULL
        THEN outstanding_usd ELSE 0
    END), 2) AS unknown_due_date

FROM invoice_outstanding_usd

GROUP BY customer_country;


-- Country summary: total AR, overdue AR and percentage past due.
SELECT
    customer_country,
    ROUND(SUM(outstanding_usd), 2) AS total_ar_usd,
    ROUND(SUM(
        CASE
            WHEN due_date IS NOT NULL
             AND DATEDIFF('2026-06-30', due_date) > 0
            THEN outstanding_usd ELSE 0
        END
    ), 2) AS overdue_ar_usd,
    ROUND(
        100 * SUM(
            CASE
                WHEN due_date IS NOT NULL
                 AND DATEDIFF('2026-06-30', due_date) > 0
                THEN outstanding_usd ELSE 0
            END
        ) / NULLIF(SUM(outstanding_usd), 0),
        2
    ) AS past_due_percentage
FROM invoice_outstanding_usd
GROUP BY customer_country
ORDER BY past_due_percentage DESC;


-- 6. Customer-level risk for India and UK.
SELECT
    customer_country,
    customer_id,
    ROUND(SUM(outstanding_usd), 2) AS total_ar_usd,
    ROUND(SUM(
        CASE
            WHEN due_date < '2026-06-30' AND outstanding_usd > 0
            THEN outstanding_usd ELSE 0
        END
    ), 2) AS overdue_ar_usd,
    ROUND(SUM(
        CASE
            WHEN DATEDIFF('2026-06-30', due_date) > 90
             AND outstanding_usd > 0
            THEN outstanding_usd ELSE 0
        END
    ), 2) AS overdue_90_plus_usd
FROM invoice_outstanding_usd
WHERE customer_country IN ('IN', 'GB')
GROUP BY customer_country, customer_id
HAVING overdue_ar_usd > 0
ORDER BY customer_country, overdue_ar_usd DESC;

