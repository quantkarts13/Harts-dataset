"""Deterministic Amazon-level multi-table e-commerce dataset generator for Harts Dataset judge demos.

Generates into demo_data/amazon_showcase/:
- orders_v1_bronze.csv      (2,500+ rows with realistic defects, PII, duplicates, outliers, negative values)
- orders_v2_incremental.csv (v2 snapshot with inserts, updates, deletes, unchanged rows, + schema drift column)
- customers.csv             (600 rows, joinable on customer_id)
- products_catalog.csv      (120 rows, joinable on sku)
- amazon_orders_contract.json
- DEMO_SCRIPT.md
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
rng = random.Random(SEED)
np_rng = np.random.default_rng(SEED)

OUT_DIR = Path(__file__).resolve().parents[1] / "demo_data" / "amazon_showcase"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def main() -> None:
    base_date = datetime(2026, 1, 1, 8, 0, 0)

    # 1. Products Catalog (Dimension table, 120 SKUs)
    categories = {
        "Electronics": ["Headphones", "Smartwatch", "SSD", "Tablet", "Monitor"],
        "Home & Kitchen": ["Air Fryer", "Espresso Maker", "Vacuum", "Blender"],
        "Apparel": ["Running Shoes", "Jacket", "Backpack", "Sunglasses"],
        "Books & Media": ["Technical Book", "E-Reader", "Audiobook Pass"],
        "Cloud & Devices": ["Smart Speaker", "Mesh Router", "Security Cam"],
    }
    brands = ["ApexTech", "AeroHome", "NovaGear", "PrimeCraft", "VertexLab", "CloudNest"]
    products = []
    for i in range(1, 121):
        cat = rng.choice(list(categories.keys()))
        sub = rng.choice(categories[cat])
        price = round(float(np_rng.uniform(14.99, 649.99)), 2)
        products.append(
            {
                "sku": f"AMZ-SKU-{i:04d}",
                "category": cat,
                "subcategory": sub,
                "brand": rng.choice(brands),
                "list_price_usd": price,
                "supplier_id": f"SUP-{rng.randint(1, 18):03d}",
                "weight_kg": round(float(np_rng.uniform(0.2, 8.5)), 2),
            }
        )
    products_df = pd.DataFrame(products)
    products_df.to_csv(OUT_DIR / "products_catalog.csv", index=False)

    # 2. Customers (Dimension table, 600 rows)
    countries = ["US", "IN", "UK", "DE", "JP", "CA"]
    tiers = ["Prime", "Prime", "Standard", "Business"]
    customers = []
    for i in range(1, 601):
        signup = base_date - timedelta(days=rng.randint(30, 1200))
        customers.append(
            {
                "customer_id": f"CUST-{i:05d}",
                "tier": rng.choice(tiers),
                "country": rng.choice(countries),
                "signup_date": signup.strftime("%Y-%m-%d"),
                "lifetime_value_usd": round(float(np_rng.gamma(3.0, 280.0)), 2),
                "is_verified": rng.random() > 0.04,
            }
        )
    customers_df = pd.DataFrame(customers)
    customers_df.to_csv(OUT_DIR / "customers.csv", index=False)

    # 3. Orders v1 (Bronze Fact table, 2,500 rows with realistic defects)
    marketplaces = ["US", "IN", "UK", "DE", "JP"]
    regions = ["north_america", "emea", "apac", "latam"]
    payments = ["credit_card", "debit_card", "upi", "gift_card", "net_banking"]
    statuses = ["DELIVERED", "SHIPPED", "PENDING", "CANCELLED"]
    sku_prices = dict(zip(products_df["sku"], products_df["list_price_usd"]))

    orders = []
    for i in range(1, 2461):
        sku = f"AMZ-SKU-{rng.randint(1, 120):04d}"
        cid_num = rng.randint(1, 600)
        qty = int(rng.choices([1, 2, 3, 4, 5], weights=[55, 22, 12, 7, 4])[0])
        unit_price = sku_prices[sku]
        discount = round(float(unit_price * qty * rng.choice([0.0, 0.0, 0.05, 0.1, 0.15])), 2)
        gross = round(unit_price * qty - discount, 2)
        shipping = round(0.0 if gross > 75 else float(rng.choice([4.99, 7.99, 9.99])), 2)
        o_dt = base_date + timedelta(hours=rng.randint(0, 24 * 330))
        u_dt = o_dt + timedelta(hours=rng.randint(1, 72))

        orders.append(
            {
                "order_id": f"ORD-{i:06d}",
                "customer_id": f"CUST-{cid_num:05d}",
                "sku": sku,
                "order_date": o_dt.strftime("%Y-%m-%d"),
                "updated_at": u_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "marketplace": rng.choice(marketplaces),
                "region": rng.choice(regions),
                "payment_method": rng.choice(payments),
                "order_status": rng.choices(statuses, weights=[62, 20, 12, 6])[0],
                "quantity": qty,
                "unit_price_usd": unit_price,
                "discount_usd": discount,
                "gross_revenue_usd": gross,
                "shipping_cost_usd": shipping,
                "customer_email": f"buyer{cid_num}@shopmail.example.com",
                "customer_phone": f"+1-555-{rng.randint(100,999)}-{rng.randint(1000,9999)}",
                "fraud_risk_score": round(float(np.clip(np_rng.normal(0.12, 0.08), 0.0, 1.0)), 3),
            }
        )

    v1_df = pd.DataFrame(orders)

    # Inject realistic enterprise data quality & security defects into v1
    # a) Missing/null values (60 rows)
    for idx in rng.sample(range(len(v1_df)), 25):
        v1_df.at[idx, "unit_price_usd"] = np.nan
    for idx in rng.sample(range(len(v1_df)), 20):
        v1_df.at[idx, "region"] = None
    for idx in rng.sample(range(len(v1_df)), 15):
        v1_df.at[idx, "customer_email"] = None

    # b) Whitespace & casing inconsistency (80 rows)
    for idx in rng.sample(range(len(v1_df)), 40):
        v1_df.at[idx, "region"] = f"  {str(v1_df.at[idx, 'region'] or 'apac').upper()}  "
    for idx in rng.sample(range(len(v1_df)), 40):
        v1_df.at[idx, "marketplace"] = f" {str(v1_df.at[idx, 'marketplace']).lower()} "

    # c) Business-contract violations (negative revenue, invalid status, zero/neg qty)
    for idx in range(5, 20):
        v1_df.at[idx, "gross_revenue_usd"] = -round(float(rng.uniform(25.0, 480.0)), 2)
    for idx in range(20, 30):
        v1_df.at[idx, "order_status"] = "GHOST_STATUS"
    for idx in range(30, 38):
        v1_df.at[idx, "quantity"] = 0

    # d) Statistical anomalies / extreme B2B spikes (15 rows for IsolationForest)
    for idx in range(40, 55):
        v1_df.at[idx, "quantity"] = rng.randint(45, 120)
        v1_df.at[idx, "gross_revenue_usd"] = round(float(rng.uniform(22000.0, 68000.0)), 2)
        v1_df.at[idx, "fraud_risk_score"] = round(float(rng.uniform(0.82, 0.99)), 3)

    # e) Exact duplicate ingestion retries (40 rows -> total 2,500 rows)
    dup_sample = v1_df.sample(n=40, random_state=SEED)
    v1_df = pd.concat([v1_df, dup_sample], ignore_index=True)
    v1_df.to_csv(OUT_DIR / "orders_v1_bronze.csv", index=False)

    # 4. Orders v2 Incremental Snapshot (for Change Intelligence + Schema Drift demo)
    v2_df = v1_df.drop_duplicates(subset=["order_id"], keep="first").copy()
    # Delete 30 rows
    v2_df = v2_df.iloc[30:].reset_index(drop=True)
    # Update 50 rows (status & timestamp bump)
    for idx in range(min(50, len(v2_df))):
        v2_df.at[idx, "order_status"] = "DELIVERED"
        v2_df.at[idx, "updated_at"] = "2026-12-20T09:00:00Z"
    # Insert 70 brand-new orders
    new_orders = []
    for i in range(2461, 2531):
        sku = f"AMZ-SKU-{rng.randint(1, 120):04d}"
        cid_num = rng.randint(1, 600)
        qty = rng.randint(1, 3)
        unit_price = sku_prices[sku]
        gross = round(unit_price * qty, 2)
        new_orders.append(
            {
                "order_id": f"ORD-{i:06d}",
                "customer_id": f"CUST-{cid_num:05d}",
                "sku": sku,
                "order_date": "2026-12-20",
                "updated_at": "2026-12-20T10:15:00Z",
                "marketplace": rng.choice(marketplaces),
                "region": rng.choice(regions),
                "payment_method": rng.choice(payments),
                "order_status": "PENDING",
                "quantity": qty,
                "unit_price_usd": unit_price,
                "discount_usd": 0.0,
                "gross_revenue_usd": gross,
                "shipping_cost_usd": 0.0 if gross > 75 else 5.99,
                "customer_email": f"buyer{cid_num}@shopmail.example.com",
                "customer_phone": f"+1-555-{rng.randint(100,999)}-{rng.randint(1000,9999)}",
                "fraud_risk_score": round(float(np.clip(np_rng.normal(0.11, 0.07), 0.0, 1.0)), 3),
            }
        )
    v2_df = pd.concat([v2_df, pd.DataFrame(new_orders)], ignore_index=True)
    # Schema drift: add fulfillment_center column
    fcs = ["DFW7", "ORD5", "BOM5", "LHR1", "FRA3", "NRT2"]
    v2_df["fulfillment_center"] = [rng.choice(fcs) for _ in range(len(v2_df))]
    v2_df.to_csv(OUT_DIR / "orders_v2_incremental.csv", index=False)

    # 5. Ready-to-use Business Data Contract JSON
    contract = {
        "name": "amazon_orders_production_contract",
        "primary_key_columns": ["order_id"],
        "rules": [
            {"name": "order_id_required", "type": "required", "column": "order_id"},
            {"name": "gross_revenue_non_negative", "type": "numeric_range", "column": "gross_revenue_usd", "min": 0},
            {"name": "quantity_positive", "type": "numeric_range", "column": "quantity", "min": 1},
            {"name": "valid_order_status", "type": "allowed_values", "column": "order_status", "values": ["DELIVERED", "SHIPPED", "PENDING", "CANCELLED"]},
            {"name": "revenue_variation_guard", "type": "variation_threshold", "column": "gross_revenue_usd", "threshold_pct": 15.0, "baseline": 1200000.0},
        ],
    }
    (OUT_DIR / "amazon_orders_contract.json").write_text(json.dumps(contract, indent=2), encoding="utf-8")

    # 6. 3-Minute Judge Demo Script
    demo_md = f"""# Amazon-Level Showcase — 3-Minute Judge Demo Script

Generated files in `demo_data/amazon_showcase/`:
- `orders_v1_bronze.csv` ({len(v1_df)} rows — includes duplicates, nulls, whitespace/casing, negative revenue, invalid status `GHOST_STATUS`, B2B outlier spikes, and PII email/phone)
- `orders_v2_incremental.csv` ({len(v2_df)} rows — includes +70 inserts, ~50 status updates, -30 deletes, unchanged baseline, and new column `fulfillment_center` for schema drift)
- `customers.csv` ({len(customers_df)} rows — joinable on `customer_id`)
- `products_catalog.csv` ({len(products_df)} rows — joinable on `sku`)
- `amazon_orders_contract.json` (versioned business contract)

## Live Walkthrough
1. **Ingest Folder in One Click:** Open `/app/harts/overview` → click **+ Add Dataset / DB / Folder** → **Datasets Folder** → pick `demo_data/amazon_showcase`.
2. **Profile & 8-Dim Quality (`/app/harts/explorer` & `/app/harts/quality-security`):** Run EDA Profile & Quality Score on `orders_v1_bronze`. Run **Security Scan** (`IsolationForest` flags the $22k–$68k spikes & negative revenue into Quarantine without silent deletion) and **Scan PII** (flags `customer_email` & `customer_phone`).
3. **Business Contracts & Staging/Merge (`/app/harts/platform`):**
   - Create contract (`primary_key_columns: order_id`, `numeric_range: gross_revenue_usd >= 0`, `allowed_values: DELIVERED/SHIPPED/PENDING/CANCELLED`).
   - Click **Stage & Validate Batch** → see valid rows separated from row-level **Rejected Records** with full provenance & variation warning.
   - Click **Merge & Commit to Silver** → point out honest `acid_guarantees: false` metadata on plain Parquet.
4. **AI Recommendations & Stale-Approval Governance (`/app/harts/platform` → AI & Approval Center):**
   - Click **Generate Grounded AI Recommendations** → show `LOW` / `MEDIUM` / `HIGH` risk badges.
   - Submit a `HIGH`-risk action (`pii_masking` or `drop_missing_rows`) → show immutable SHA-256 `plan_hash`.
   - Try executing before approval (blocked!). Approve → optionally modify dataset → show `invalidated_stale` protection.
5. **Star Schema Join & DuckDB SQL Warehouse (`/app/harts/workbench` & `/app/harts/lakehouse`):**
   - Join `orders_v1_bronze` + `customers` on `customer_id`, publish to DuckDB Warehouse as `fact_amazon_orders`, and run:
   ```sql
   SELECT marketplace, order_status, COUNT(*) AS orders, ROUND(SUM(gross_revenue_usd), 2) AS revenue
   FROM fact_amazon_orders
   GROUP BY marketplace, order_status
   ORDER BY revenue DESC
   LIMIT 15;
   ```
   - Try running `DROP TABLE fact_amazon_orders` → show read-only SQL guard blocks destructive DDL immediately.
6. **21-Agent Orchestrator (`/app/harts/ai-workspace`):** Launch a natural-language instruction and show the coordinated execution plan, approval gate, and AI Governance audit.
"""
    (OUT_DIR / "DEMO_SCRIPT.md").write_text(demo_md, encoding="utf-8")

    print(f"Generated Amazon-level showcase dataset in {OUT_DIR}:")
    print(f"  orders_v1_bronze.csv      : {len(v1_df)} rows x {len(v1_df.columns)} cols")
    print(f"  orders_v2_incremental.csv : {len(v2_df)} rows x {len(v2_df.columns)} cols")
    print(f"  customers.csv             : {len(customers_df)} rows x {len(customers_df.columns)} cols")
    print(f"  products_catalog.csv      : {len(products_df)} rows x {len(products_df.columns)} cols")


if __name__ == "__main__":
    main()
