# etl/apply_schema.py
import os
from util_db import get_conn

DDL_PATH = "/app/sql/001_dw_schema.sql"

def main():
    if not os.path.exists(DDL_PATH):
        raise FileNotFoundError(f"No se encuentra {DDL_PATH}")
    with open(DDL_PATH, "r", encoding="utf-8") as f:
        ddl = f.read()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl)
    print("[SCHEMA] aplicado OK")

if __name__ == "__main__":
    main()
