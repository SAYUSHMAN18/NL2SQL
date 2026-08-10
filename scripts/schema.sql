-- Core DDL for the liquor-retail analytics schema.
-- Applied by scripts/seed_db.py before seeding rows.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS stores (
  store_id     serial PRIMARY KEY,
  store_name   text NOT NULL,
  city         text NOT NULL,
  state        text NOT NULL,
  license_no   text UNIQUE NOT NULL,
  opened_on    date NOT NULL,
  is_active    boolean NOT NULL DEFAULT true
);

CREATE TABLE IF NOT EXISTS categories (
  category_id  serial PRIMARY KEY,
  category_name text NOT NULL   -- whisky, beer, wine, rum, vodka, gin, brandy
);

CREATE TABLE IF NOT EXISTS brands (
  brand_id     serial PRIMARY KEY,
  brand_name   text NOT NULL,
  category_id  int NOT NULL REFERENCES categories(category_id),
  origin       text NOT NULL,   -- 'IMFL', 'imported', 'country'
  is_premium   boolean NOT NULL DEFAULT false
);

CREATE TABLE IF NOT EXISTS products (
  sku_id       serial PRIMARY KEY,
  brand_id     int NOT NULL REFERENCES brands(brand_id),
  label        text NOT NULL,
  volume_ml    int NOT NULL,    -- 180, 375, 750, 1000
  abv_pct      numeric(4,1) NOT NULL,
  mrp          numeric(10,2) NOT NULL,
  is_listed    boolean NOT NULL DEFAULT true
);

CREATE TABLE IF NOT EXISTS suppliers (
  supplier_id  serial PRIMARY KEY,
  supplier_name text NOT NULL,
  state        text NOT NULL,
  gstin        text
);

CREATE TABLE IF NOT EXISTS staff (
  staff_id     serial PRIMARY KEY,
  store_id     int NOT NULL REFERENCES stores(store_id),
  staff_name   text NOT NULL,
  role         text NOT NULL,   -- 'cashier', 'manager', 'stock'
  joined_on    date NOT NULL
);

CREATE TABLE IF NOT EXISTS inventory (
  store_id     int NOT NULL REFERENCES stores(store_id),
  sku_id       int NOT NULL REFERENCES products(sku_id),
  qty_units    int NOT NULL,
  reorder_level int NOT NULL DEFAULT 12,
  updated_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (store_id, sku_id)
);

CREATE TABLE IF NOT EXISTS purchase_orders (
  po_id        serial PRIMARY KEY,
  store_id     int NOT NULL REFERENCES stores(store_id),
  supplier_id  int NOT NULL REFERENCES suppliers(supplier_id),
  po_date      date NOT NULL,
  po_status    char(1) NOT NULL  -- 'O' open, 'R' received, 'C' cancelled
);

CREATE TABLE IF NOT EXISTS po_line_items (
  po_id        int NOT NULL REFERENCES purchase_orders(po_id),
  sku_id       int NOT NULL REFERENCES products(sku_id),
  qty_units    int NOT NULL,
  unit_cost    numeric(10,2) NOT NULL,
  PRIMARY KEY (po_id, sku_id)
);

CREATE TABLE IF NOT EXISTS invoices (
  invoice_id   bigserial PRIMARY KEY,
  store_id     int NOT NULL REFERENCES stores(store_id),
  staff_id     int NOT NULL REFERENCES staff(staff_id),
  invoice_ts   timestamptz NOT NULL,
  payment_mode text NOT NULL,     -- 'cash', 'upi', 'card'
  inv_status   char(1) NOT NULL   -- 'P' posted, 'V' void, 'H' held
);

CREATE TABLE IF NOT EXISTS sale_line_items (
  invoice_id   bigint NOT NULL REFERENCES invoices(invoice_id),
  sku_id       int NOT NULL REFERENCES products(sku_id),
  qty_units    int NOT NULL,
  unit_price   numeric(10,2) NOT NULL,  -- actual sold price, may differ from mrp
  discount_amt numeric(10,2) NOT NULL DEFAULT 0,
  PRIMARY KEY (invoice_id, sku_id)
);

CREATE TABLE IF NOT EXISTS excise_rates (
  state        text NOT NULL,
  category_id  int NOT NULL REFERENCES categories(category_id),
  effective_from date NOT NULL,
  rate_pct     numeric(5,2) NOT NULL,
  PRIMARY KEY (state, category_id, effective_from)
);

-- Retrieval store for schema-linking (weekend 3+).
CREATE TABLE IF NOT EXISTS schema_chunks (
  chunk_id   serial PRIMARY KEY,
  table_name text NOT NULL,
  content    text NOT NULL,
  embedding  vector(384) NOT NULL
);
CREATE INDEX IF NOT EXISTS schema_chunks_embedding_idx
  ON schema_chunks USING ivfflat (embedding vector_cosine_ops) WITH (lists = 10);

-- Golden question -> SQL pairs used for few-shot retrieval (weekend 4+).
CREATE TABLE IF NOT EXISTS golden_queries (
  golden_id  serial PRIMARY KEY,
  question   text NOT NULL,
  sql_text   text NOT NULL,
  embedding  vector(384) NOT NULL
);

-- Semantic cache of question -> validated SQL (weekend 6+).
CREATE TABLE IF NOT EXISTS query_cache (
  cache_id   serial PRIMARY KEY,
  question   text NOT NULL,
  sql_text   text NOT NULL,
  embedding  vector(384) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
