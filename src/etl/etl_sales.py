import os, sys, datetime as dt
from dotenv import load_dotenv
from qbo_client import query_select_all, cdc_entities
from util_db import (
    get_conn, upsert_dim_customer, upsert_dim_item,
    ensure_dim_date, upsert_fact_sales_line, set_watermark
)

load_dotenv()
ENTITIES = [e.strip() for e in os.getenv("SALES_ENTITIES","invoice,salesreceipt,creditmemo").split(",") if e.strip()]
LOOKBACK = int(os.getenv("CDC_LOOKBACK_DAYS","30"))
PAGE = int(os.getenv("QBO_PAGE_SIZE","500"))

def _iter_pages(entity, where="", order="TxnDate ASC"):
    """
    Itera páginas QBOQL. Si el WHERE provoca QueryParserError,
    reintenta sin WHERE (fallback defensivo).
    """
    start = 1
    while True:
        try:
            data = query_select_all(entity, where=where, order=order, start=start, page=PAGE)
        except RuntimeError as e:
            if "Error parsing query" in str(e) and where:
                # Reintenta sin WHERE si el parser no banca la expresión
                data = query_select_all(entity, where="", order=order, start=start, page=PAGE)
            else:
                raise

        qr = data.get("QueryResponse", {})
        rows = qr.get(entity.capitalize(), [])
        if not rows:
            break
        yield rows
        if len(rows) < PAGE:
            break
        start += PAGE

def _sales_type(entity):
    return {"Invoice":"invoice","Salesreceipt":"salesreceipt","Creditmemo":"creditmemo"}[entity.capitalize()]

def _to_sales_rows(obj, entity_cap):
    typ = _sales_type(entity_cap)
    txn_id = int(obj["Id"])
    doc = obj.get("DocNumber")
    txn_date = obj.get("TxnDate")
    due = obj.get("DueDate")
    cust_id = int(obj["CustomerRef"]["value"]) if obj.get("CustomerRef") else None
    bal = float(obj.get("Balance", 0)) if "Balance" in obj else None
    cur = (obj.get("CurrencyRef") or {}).get("value")
    rate = float(obj.get("ExchangeRate", 1)) if obj.get("ExchangeRate") else 1.0
    created = obj.get("MetaData", {}).get("CreateTime")
    updated = obj.get("MetaData", {}).get("LastUpdatedTime")

    out = []
    for i, line in enumerate(obj.get("Line", []), start=1):
        if line.get("DetailType") != "SalesItemLineDetail":
            continue
        det = line["SalesItemLineDetail"]
        item_id = int(det["ItemRef"]["value"]) if det.get("ItemRef") else None
        qty = float(det.get("Qty", 1))
        unit_price = float(det.get("UnitPrice", 0))
        amount = float(line.get("Amount", qty*unit_price))
        sign = -1.0 if typ == "creditmemo" else 1.0
        out.append({
            "sales_txn_id": txn_id,
            "sales_txn_type": typ,
            "line_num": i,
            "doc_number": doc,
            "txn_date": txn_date,
            "customer_id": cust_id,
            "item_id": item_id,
            "class_id": int(det["ClassRef"]["value"]) if det.get("ClassRef") else None,
            "location_id": int(det["LocationRef"]["value"]) if det.get("LocationRef") else None,
            "department_id": int(det["DepartmentRef"]["value"]) if det.get("DepartmentRef") else None,
            "qty": sign * qty,
            "unit_price": unit_price,
            "amount": sign * amount,
            "discount_amount": 0.0,
            "tax_amount": 0.0,
            "total_amount": sign * amount,
            "currency_code": cur,
            "exchange_rate": rate,
            "due_date": due,
            "balance_at_load": bal,
            "created_at": created,
            "updated_at": updated
        })
    return out

def _upsert_min_dims(cur, objs):
    # Upsert mínimos de dimensiones (completaremos con ETLs de maestros dedicados)
    for o in objs:
        if o.get("CustomerRef"):
            upsert_dim_customer(cur, {
                "Id": o["CustomerRef"]["value"],
                "DisplayName": None, "GivenName": None, "FamilyName": None,
                "PrimaryEmailAddr": None, "PrimaryPhone": None, "Active": True,
                "CreateTime": (o.get("MetaData") or {}).get("CreateTime",""),
                "LastUpdatedTime": (o.get("MetaData") or {}).get("LastUpdatedTime","")
            })
        for ln in o.get("Line", []):
            if ln.get("DetailType")=="SalesItemLineDetail" and ln["SalesItemLineDetail"].get("ItemRef"):
                upsert_dim_item(cur, {
                    "Id": ln["SalesItemLineDetail"]["ItemRef"]["value"],
                    "Name": None, "Sku": None, "Type": None,
                    "IncomeAccountRef": None, "Active": True,
                    "CreateTime": (o.get("MetaData") or {}).get("CreateTime",""),
                    "LastUpdatedTime": (o.get("MetaData") or {}).get("LastUpdatedTime","")
                })

def run_historical():
    with get_conn() as conn:
        with conn.cursor() as cur:
            for ent in ENTITIES:
                entity_cap = ent.capitalize()
                print(f"[HIST] {entity_cap}…", flush=True)
                # CORRECCIÓN: sin WHERE con "IS NOT NULL" (QBOQL no lo soporta)
                for batch in _iter_pages(entity_cap, order="TxnDate ASC"):
                    _upsert_min_dims(cur, batch)
                    for obj in batch:
                        if obj.get("TxnDate"):
                            ensure_dim_date(cur, obj["TxnDate"])
                        for row in _to_sales_rows(obj, entity_cap):
                            upsert_fact_sales_line(cur, row)
                    times = [obj.get("MetaData",{}).get("LastUpdatedTime") for obj in batch if obj.get("MetaData")]
                    if times:
                        set_watermark(cur, ent, max(t for t in times if t))

def run_incremental():
    since = (dt.datetime.utcnow() - dt.timedelta(days=int(os.getenv("CDC_LOOKBACK_DAYS","30")))).strftime("%Y-%m-%dT%H:%M:%SZ")
    ents_cap = [e.capitalize() for e in ENTITIES]
    print(f"[CDC] since {since} entities={ents_cap}", flush=True)
    data = cdc_entities(ents_cap, since)
    with get_conn() as conn:
        with conn.cursor() as cur:
            resp = data.get("CDCResponse", [])
            if not resp:
                return
            group = resp[0]
            for ent in ents_cap:
                lst = group.get(ent, [])
                if not lst:
                    continue
                _upsert_min_dims(cur, lst)
                for obj in lst:
                    if obj.get("TxnDate"):
                        ensure_dim_date(cur, obj["TxnDate"])
                    for row in _to_sales_rows(obj, ent):
                        upsert_fact_sales_line(cur, row)
                times = [o.get("MetaData",{}).get("LastUpdatedTime") for o in lst if o.get("MetaData")]
                if times:
                    set_watermark(cur, ent.lower(), max(t for t in times if t))

if __name__ == "__main__":
    mode = (sys.argv[1] if len(sys.argv)>1 else "historical").lower()
    if mode == "historical":
        run_historical()
    elif mode == "incremental":
        run_incremental()
    else:
        print("Uso: python etl_sales.py [historical|incremental]")
        sys.exit(2)
