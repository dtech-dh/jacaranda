import os, psycopg
from psycopg.rows import dict_row

def get_conn():
    dsn = f"postgresql://{os.getenv('PG_USER')}:{os.getenv('PG_PASSWORD')}@{os.getenv('PG_HOST')}:{os.getenv('PG_PORT')}/{os.getenv('PG_DATABASE')}"
    return psycopg.connect(dsn, autocommit=True)

def upsert_dim_customer(cur, c):
    cur.execute("""
        INSERT INTO dw.dim_customer (customer_id, display_name, given_name, family_name, email, phone, active, created_at, updated_at)
        VALUES (%(Id)s, %(DisplayName)s, %(GivenName)s, %(FamilyName)s,
                COALESCE(%(PrimaryEmailAddr)s->>'Address', NULL),
                COALESCE(%(PrimaryPhone)s->>'FreeFormNumber', NULL),
                COALESCE(%(Active)s, TRUE),
                (%(MetaData)s->>'CreateTime')::timestamptz,
                (%(MetaData)s->>'LastUpdatedTime')::timestamptz)
        ON CONFLICT (customer_id) DO UPDATE
          SET display_name = EXCLUDED.display_name,
              given_name = EXCLUDED.given_name,
              family_name = EXCLUDED.family_name,
              email = EXCLUDED.email,
              phone = EXCLUDED.phone,
              active = EXCLUDED.active,
              updated_at = EXCLUDED.updated_at
    """, c)

def upsert_dim_item(cur, it):
    cur.execute("""
        INSERT INTO dw.dim_item (item_id, name, sku, item_type, income_acct_id, active, created_at, updated_at)
        VALUES (%(Id)s, %(Name)s, %(Sku)s, %(Type)s,
                COALESCE((%(IncomeAccountRef)s->>'value')::bigint, NULL),
                COALESCE(%(Active)s, TRUE),
                (%(MetaData)s->>'CreateTime')::timestamptz,
                (%(MetaData)s->>'LastUpdatedTime')::timestamptz)
        ON CONFLICT (item_id) DO UPDATE
          SET name=EXCLUDED.name, sku=EXCLUDED.sku, item_type=EXCLUDED.item_type,
              income_acct_id=EXCLUDED.income_acct_id, active=EXCLUDED.active,
              updated_at=EXCLUDED.updated_at
    """, it)

def ensure_dim_date(cur, d):  # d = 'YYYY-MM-DD'
    cur.execute("""
        INSERT INTO dw.dim_date (date_key, d, year, quarter, month, day, month_name, week_iso)
        VALUES (to_char(%s::date,'YYYYMMDD')::int, %s::date,
                EXTRACT(YEAR FROM %s::date)::int,
                EXTRACT(QUARTER FROM %s::date)::int,
                EXTRACT(MONTH FROM %s::date)::int,
                EXTRACT(DAY FROM %s::date)::int,
                to_char(%s::date, 'Mon'),
                EXTRACT(WEEK FROM %s::date)::int)
        ON CONFLICT (date_key) DO NOTHING
    """, (d,d,d,d,d,d,d,d))

def upsert_fact_sales_line(cur, row):
    cur.execute("""
        INSERT INTO dw.fact_sales_line
        (sales_txn_id, sales_txn_type, line_num, doc_number, txn_date, date_key, customer_id,
         item_id, class_id, location_id, department_id, qty, unit_price, amount, discount_amount,
         tax_amount, total_amount, currency_code, exchange_rate, due_date, balance_at_load,
         created_at, updated_at)
        VALUES
        (%(sales_txn_id)s, %(sales_txn_type)s, %(line_num)s, %(doc_number)s, %(txn_date)s,
         to_char(%(txn_date)s::date,'YYYYMMDD')::int, %(customer_id)s, %(item_id)s, %(class_id)s,
         %(location_id)s, %(department_id)s, %(qty)s, %(unit_price)s, %(amount)s, %(discount_amount)s,
         %(tax_amount)s, %(total_amount)s, %(currency_code)s, %(exchange_rate)s, %(due_date)s,
         %(balance_at_load)s, %(created_at)s, %(updated_at)s)
        ON CONFLICT (sales_txn_id, sales_txn_type, line_num) DO UPDATE
          SET doc_number=EXCLUDED.doc_number,
              txn_date=EXCLUDED.txn_date,
              customer_id=EXCLUDED.customer_id,
              item_id=EXCLUDED.item_id,
              qty=EXCLUDED.qty,
              amount=EXCLUDED.amount,
              tax_amount=EXCLUDED.tax_amount,
              total_amount=EXCLUDED.total_amount,
              updated_at=EXCLUDED.updated_at
    """, row)

def get_watermark(cur, entity:str):
    cur.execute("SELECT last_updated FROM ctl.watermark WHERE entity=%s", (entity,))
    r = cur.fetchone()
    return r[0] if r else None

def set_watermark(cur, entity:str, ts):
    cur.execute("""
        INSERT INTO ctl.watermark(entity, last_updated) VALUES (%s, %s)
        ON CONFLICT (entity) DO UPDATE SET last_updated=EXCLUDED.last_updated
    """, (entity, ts))
