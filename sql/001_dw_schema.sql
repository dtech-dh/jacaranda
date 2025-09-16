CREATE SCHEMA IF NOT EXISTS dw;

CREATE SCHEMA IF NOT EXISTS ctl;

-- Dimensiones
CREATE TABLE IF NOT EXISTS dw.dim_date (
    date_key int PRIMARY KEY, -- YYYYMMDD
    d date NOT NULL UNIQUE,
    year int not null,
    quarter int not null,
    month int not null,
    day int not null,
    month_name text,
    week_iso int
);

-- Customer (SCD1 simple)
CREATE TABLE IF NOT EXISTS dw.dim_customer (
    customer_id bigint PRIMARY KEY,
    display_name text,
    given_name text,
    family_name text,
    email text,
    phone text,
    active boolean,
    created_at timestamptz,
    updated_at timestamptz,
    load_ts timestamptz default now()
);

-- Item (producto/servicio)
CREATE TABLE IF NOT EXISTS dw.dim_item (
    item_id bigint PRIMARY KEY,
    name text,
    sku text,
    item_type text,
    income_acct_id bigint,
    active boolean,
    created_at timestamptz,
    updated_at timestamptz,
    load_ts timestamptz default now()
);

CREATE TABLE IF NOT EXISTS dw.dim_class (
    class_id bigint PRIMARY KEY,
    name text,
    active boolean,
    load_ts timestamptz default now()
);

CREATE TABLE IF NOT EXISTS dw.dim_location (
    location_id bigint PRIMARY KEY,
    name text,
    active boolean,
    load_ts timestamptz default now()
);

CREATE TABLE IF NOT EXISTS dw.dim_department (
    department_id bigint PRIMARY KEY,
    name text,
    active boolean,
    load_ts timestamptz default now()
);

CREATE TABLE IF NOT EXISTS dw.dim_currency (
    code text PRIMARY KEY,
    name text,
    symbol text
);

-- Hechos: líneas de venta (Invoice, SalesReceipt, CreditMemo)
CREATE TABLE IF NOT EXISTS dw.fact_sales_line (
    sales_txn_id bigint NOT NULL,
    sales_txn_type text NOT NULL, -- invoice|salesreceipt|creditmemo
    line_num int NOT NULL,
    doc_number text,
    txn_date date NOT NULL,
    date_key int NOT NULL,
    customer_id bigint,
    item_id bigint,
    class_id bigint,
    location_id bigint,
    department_id bigint,
    qty numeric(18, 6),
    unit_price numeric(18, 6),
    amount numeric(18, 2), -- línea sin impuestos (según QBO)
    discount_amount numeric(18, 2),
    tax_amount numeric(18, 2),
    total_amount numeric(18, 2), -- amount + tax - discount
    currency_code text,
    exchange_rate numeric(18, 6),
    due_date date,
    balance_at_load numeric(18, 2),
    created_at timestamptz,
    updated_at timestamptz,
    load_ts timestamptz default now(),
    PRIMARY KEY (
        sales_txn_id,
        sales_txn_type,
        line_num
    )
);

CREATE INDEX IF NOT EXISTS idx_fact_sales_date ON dw.fact_sales_line (txn_date);

CREATE INDEX IF NOT EXISTS idx_fact_sales_customer ON dw.fact_sales_line (customer_id);

CREATE INDEX IF NOT EXISTS idx_fact_sales_item ON dw.fact_sales_line (item_id);

-- (Opcional) Aplicaciones de pago a facturas
CREATE TABLE IF NOT EXISTS dw.fact_payment_application (
    payment_id bigint NOT NULL,
    invoice_id bigint NOT NULL,
    applied_amt numeric(18, 2) NOT NULL,
    txn_date date NOT NULL,
    date_key int NOT NULL,
    customer_id bigint,
    created_at timestamptz,
    updated_at timestamptz,
    load_ts timestamptz default now(),
    PRIMARY KEY (payment_id, invoice_id)
);

-- Control de watermarks por entidad
CREATE TABLE IF NOT EXISTS ctl.watermark (
    entity text PRIMARY KEY,
    last_updated timestamptz,
    extra jsonb
);