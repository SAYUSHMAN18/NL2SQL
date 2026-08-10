"""Apply schema.sql and seed the retail DB with 15 months of synthetic data.

Deterministic: random.seed(42). Re-running against a fresh DB reproduces the
exact same rows, which matters because eval/questions.yaml ground truth is
computed against this data.

Usage:
    python scripts/seed_db.py
"""
from __future__ import annotations

import os
import random
from datetime import date, datetime, timedelta
from pathlib import Path

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv

random.seed(42)

# Load the project .env when this standalone script is run directly.
# Use 127.0.0.1 instead of localhost so Windows does not resolve to ::1
# and accidentally connect to a different/local PostgreSQL instance.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

DATABASE_URL = os.getenv(
    "DATABASE_URL_APP",
    "postgresql://postgres:postgres@127.0.0.1:5432/retail",
).replace("@localhost:", "@127.0.0.1:")
SCHEMA_PATH = Path(__file__).parent / "schema.sql"

# Fixed window so re-seeds are reproducible regardless of "today".
END_DATE = date(2026, 7, 31)          # last month-end
START_DATE = date(2025, 5, 1)         # 15 months of history

STATES = ["Delhi", "Haryana", "Karnataka", "Maharashtra"]
CATEGORIES = ["whisky", "beer", "wine", "rum", "vodka", "gin", "brandy"]
ORIGINS = ["IMFL", "imported", "country"]
PAYMENT_MODES = ["cash", "upi", "card"]
VOLUMES = [180, 375, 750, 1000]
STAFF_ROLES = ["cashier", "manager", "stock"]

# Diwali / New Year / Holi-ish spike windows (month, day) ranges per year.
SPIKE_WINDOWS = [
    (date(2025, 10, 15), date(2025, 11, 5)),   # Diwali 2025
    (date(2025, 12, 26), date(2026, 1, 3)),    # New Year
    (date(2026, 3, 1), date(2026, 3, 10)),     # Holi 2026
]


def month_range(start: date, end: date):
    cur = date(start.year, start.month, 1)
    while cur <= end:
        yield cur
        if cur.month == 12:
            cur = date(cur.year + 1, 1, 1)
        else:
            cur = date(cur.year, cur.month + 1, 1)


def is_spike_day(d: date) -> bool:
    return any(lo <= d <= hi for lo, hi in SPIKE_WINDOWS)


def run_schema(cur):
    cur.execute(SCHEMA_PATH.read_text())


def seed_categories(cur) -> dict[str, int]:
    ids = {}
    for name in CATEGORIES:
        cur.execute(
            "INSERT INTO categories (category_name) VALUES (%s) RETURNING category_id",
            (name,),
        )
        ids[name] = cur.fetchone()[0]
    return ids


def seed_brands(cur, category_ids: dict[str, int]) -> list[dict]:
    brands = []
    for i in range(40):
        category = random.choice(CATEGORIES)
        rows = (
            f"Brand {i+1:02d}",
            category_ids[category],
            random.choice(ORIGINS),
            random.random() < 0.25,
        )
        cur.execute(
            """INSERT INTO brands (brand_name, category_id, origin, is_premium)
               VALUES (%s, %s, %s, %s) RETURNING brand_id""",
            rows,
        )
        brands.append({"brand_id": cur.fetchone()[0], "category": category})
    return brands


def seed_products(cur, brands: list[dict]) -> list[dict]:
    products = []
    for i in range(180):
        brand = random.choice(brands)
        volume = random.choice(VOLUMES)
        base_price = {
            "whisky": 900, "beer": 150, "wine": 700, "rum": 600,
            "vodka": 650, "gin": 800, "brandy": 550,
        }[brand["category"]]
        mrp = round(base_price * (volume / 750) * random.uniform(0.85, 1.6), 2)
        abv = round(random.uniform(4.5, 42.8), 1)
        cur.execute(
            """INSERT INTO products (brand_id, label, volume_ml, abv_pct, mrp, is_listed)
               VALUES (%s, %s, %s, %s, %s, %s) RETURNING sku_id""",
            (brand["brand_id"], f"{brand['category'].title()} {volume}ml #{i+1}",
             volume, abv, mrp, random.random() > 0.03),
        )
        products.append({
            "sku_id": cur.fetchone()[0], "brand_id": brand["brand_id"],
            "category": brand["category"], "volume_ml": volume, "mrp": mrp,
        })
    return products


def seed_stores(cur) -> list[dict]:
    stores = []
    for i in range(8):
        state = STATES[i % len(STATES)]
        city = f"{state} City {i // len(STATES) + 1}"
        opened = START_DATE - timedelta(days=random.randint(180, 1500))
        cur.execute(
            """INSERT INTO stores (store_name, city, state, license_no, opened_on, is_active)
               VALUES (%s, %s, %s, %s, %s, %s) RETURNING store_id""",
            (f"Store {i+1:02d}", city, state, f"LIC-{1000+i}", opened, True),
        )
        stores.append({"store_id": cur.fetchone()[0], "state": state})
    return stores


def seed_suppliers(cur) -> list[int]:
    ids = []
    for i in range(12):
        cur.execute(
            """INSERT INTO suppliers (supplier_name, state, gstin)
               VALUES (%s, %s, %s) RETURNING supplier_id""",
            (f"Supplier {i+1:02d}", random.choice(STATES), f"GST{100000+i}"),
        )
        ids.append(cur.fetchone()[0])
    return ids


def seed_staff(cur, stores: list[dict]) -> list[dict]:
    staff = []
    for store in stores:
        for _ in range(random.randint(4, 7)):
            role = random.choices(STAFF_ROLES, weights=[0.6, 0.15, 0.25])[0]
            joined = START_DATE - timedelta(days=random.randint(0, 900))
            cur.execute(
                """INSERT INTO staff (store_id, staff_name, role, joined_on)
                   VALUES (%s, %s, %s, %s) RETURNING staff_id""",
                (store["store_id"], f"Staff {random.randint(1000,9999)}", role, joined),
            )
            staff.append({"staff_id": cur.fetchone()[0], "store_id": store["store_id"]})
    return staff


def seed_inventory(cur, stores: list[dict], products: list[dict]):
    rows = []
    for store in stores:
        for product in products:
            if random.random() < 0.08:
                continue  # not every SKU stocked at every store
            rows.append((
                store["store_id"], product["sku_id"],
                random.randint(0, 200), 12, datetime.utcnow(),
            ))
    psycopg2.extras.execute_values(
        cur,
        """INSERT INTO inventory (store_id, sku_id, qty_units, reorder_level, updated_at)
           VALUES %s""",
        rows,
    )
    return rows


def seed_purchase_orders(cur, stores: list[dict], suppliers: list[int], products: list[dict]):
    for store in stores:
        for _ in range(random.randint(20, 35)):
            po_date = START_DATE + timedelta(days=random.randint(0, (END_DATE - START_DATE).days))
            status = random.choices(["R", "O", "C"], weights=[0.8, 0.12, 0.08])[0]
            cur.execute(
                """INSERT INTO purchase_orders (store_id, supplier_id, po_date, po_status)
                   VALUES (%s, %s, %s, %s) RETURNING po_id""",
                (store["store_id"], random.choice(suppliers), po_date, status),
            )
            po_id = cur.fetchone()[0]
            lines = random.sample(products, k=random.randint(3, 10))
            values = [
                (po_id, p["sku_id"], random.randint(6, 60), round(p["mrp"] * 0.6, 2))
                for p in lines
            ]
            psycopg2.extras.execute_values(
                cur,
                "INSERT INTO po_line_items (po_id, sku_id, qty_units, unit_cost) VALUES %s",
                values,
            )


def seed_excise_rates(cur, category_ids: dict[str, int]):
    for state in STATES:
        for category, cid in category_ids.items():
            rate = round(random.uniform(15, 45), 2)
            cur.execute(
                """INSERT INTO excise_rates (state, category_id, effective_from, rate_pct)
                   VALUES (%s, %s, %s, %s)""",
                (state, cid, START_DATE, rate),
            )
            # one mid-window rate change to exercise the temporal trap
            if random.random() < 0.4:
                bump_date = START_DATE + timedelta(days=random.randint(180, 400))
                cur.execute(
                    """INSERT INTO excise_rates (state, category_id, effective_from, rate_pct)
                       VALUES (%s, %s, %s, %s)""",
                    (state, cid, bump_date, round(rate + random.uniform(-3, 5), 2)),
                )


def seed_invoices_and_sales(cur, stores: list[dict], staff: list[dict], products: list[dict]):
    staff_by_store: dict[int, list[dict]] = {}
    for s in staff:
        staff_by_store.setdefault(s["store_id"], []).append(s)

    invoice_rows = []
    line_rows = []
    invoice_id = 1
    total_days = (END_DATE - START_DATE).days + 1

    for offset in range(total_days):
        day = START_DATE + timedelta(days=offset)
        spike = is_spike_day(day)
        for store in stores:
            base_count = random.randint(25, 45)
            count = int(base_count * random.uniform(2.0, 3.2)) if spike else base_count
            store_staff = staff_by_store.get(store["store_id"], [])
            if not store_staff:
                continue
            for _ in range(count):
                hour = random.randint(9, 21)
                ts = datetime(day.year, day.month, day.day, hour, random.randint(0, 59))
                status = random.choices(["P", "V", "H"], weights=[0.95, 0.04, 0.01])[0]
                invoice_rows.append((
                    invoice_id, store["store_id"],
                    random.choice(store_staff)["staff_id"], ts,
                    random.choice(PAYMENT_MODES), status,
                ))
                for product in random.sample(products, k=random.randint(1, 4)):
                    discount = round(product["mrp"] * random.choice([0, 0, 0, 0.05, 0.1]), 2)
                    unit_price = round(product["mrp"] * random.uniform(0.97, 1.0), 2)
                    line_rows.append((
                        invoice_id, product["sku_id"],
                        random.randint(1, 3), unit_price, discount,
                    ))
                invoice_id += 1

        if len(invoice_rows) > 20000:
            _flush(cur, invoice_rows, line_rows)
            invoice_rows, line_rows = [], []

    _flush(cur, invoice_rows, line_rows)


def _flush(cur, invoice_rows, line_rows):
    if invoice_rows:
        psycopg2.extras.execute_values(
            cur,
            """INSERT INTO invoices (invoice_id, store_id, staff_id, invoice_ts, payment_mode, inv_status)
               VALUES %s""",
            invoice_rows,
        )
    if line_rows:
        psycopg2.extras.execute_values(
            cur,
            """INSERT INTO sale_line_items (invoice_id, sku_id, qty_units, unit_price, discount_amt)
               VALUES %s""",
            line_rows,
        )
    print(f"  flushed {len(invoice_rows)} invoices / {len(line_rows)} line items")


def main():
    conn = psycopg2.connect(DATABASE_URL)
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            print("Applying schema...")
            run_schema(cur)

            print("Seeding categories/brands/products...")
            category_ids = seed_categories(cur)
            brands = seed_brands(cur, category_ids)
            products = seed_products(cur, brands)

            print("Seeding stores/suppliers/staff...")
            stores = seed_stores(cur)
            suppliers = seed_suppliers(cur)
            staff = seed_staff(cur, stores)

            print("Seeding inventory...")
            seed_inventory(cur, stores, products)

            print("Seeding purchase orders...")
            seed_purchase_orders(cur, stores, suppliers, products)

            print("Seeding excise rates...")
            seed_excise_rates(cur, category_ids)

            print("Seeding invoices + sale line items (this takes a while)...")
            seed_invoices_and_sales(cur, stores, staff, products)

        conn.commit()
        print("Done.")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
