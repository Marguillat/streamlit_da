# Olist Commerce Overview

An interactive Streamlit dashboard for exploring Olist marketplace sales,
product categories, customer reviews, and delivery performance.

The dashboard is organized into Overview, Review insights, Customer segments,
Sales outlook, Delivery, and Product quality tabs. The sidebar date and state
filters apply across all tabs.

## Run locally

```bash
uv venv --python 3.12
source .venv/bin/activate
uv pip install -r requirements.txt
streamlit run app.py
```

Python 3.12 is used because the pinned `pyarrow` version does not support
Python 3.13.
The app expects the Olist CSV files in the repository's `data/` directory.
Choose an order purchase-date range and customer state in the sidebar to filter
the dashboard.

## Metric definitions

- **Delivered sales:** sum of product item prices for orders marked delivered;
  excludes freight and does not represent total payment value.
- **Average order value:** delivered sales divided by delivered order count.
- **Customer satisfaction:** mean 1–5-star review score and 5-star share.
  NPS is not reported because the dataset does not contain 0–10
  recommendation scores.
- **Delivery performance:** delivered orders arriving after the estimated date
  and average elapsed time from purchase to customer delivery.
- **Review insights:** exploratory Portuguese comment-term counts grouped by
  1–2-star and 4–5-star ratings; this is not an automated sentiment model.
- **Customer segments:** rules-based RFM-style segments; these are not
  machine-learning clusters. Missing reviews are compared with delivery and
  sales measures but do not reveal customer sentiment or the reason for silence.
- **Sales outlook:** a simple three-month moving-average baseline, not a
  seasonality-aware forecasting model.
- **Product quality:** category-level low-rating shares are a satisfaction
  proxy, not evidence of product defects; delivery and service can also affect
  reviews.

The app uses order-level joins for order metrics and item-level data for
category sales, avoiding duplicated order totals when an order contains
multiple items.
