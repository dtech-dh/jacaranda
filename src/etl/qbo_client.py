import os, time, json, math, random, datetime as dt
import requests
from dotenv import load_dotenv
from intuitlib.client import AuthClient

load_dotenv()

ENV = os.getenv("QBO_ENVIRONMENT", "sandbox").lower()
TOKENS_PATH = os.getenv("QBO_TOKENS_PATH", "/data/tokens.json")
MINOR = int(os.getenv("QBO_MINOR_VERSION", "75"))
PAGE_SIZE = int(os.getenv("QBO_PAGE_SIZE", "500"))

BASE = "https://quickbooks.api.intuit.com/v3/company" if ENV=="production" \
       else "https://sandbox-quickbooks.api.intuit.com/v3/company"

def _load_tokens():
    with open(TOKENS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def _save_tokens(tok):
    with open(TOKENS_PATH, "w", encoding="utf-8") as f:
        json.dump(tok, f, ensure_ascii=False, indent=2)

def _auth_client(access_token=None, refresh_token=None) -> AuthClient:
    # Las credenciales de cliente (client_id/secret) están implícitas en tokens? No.
    # Reutilizamos el patrón de tu app OAuth: lee client_id/secret y redirect si lo necesitás.
    cid = os.getenv("QBO_CLIENT_ID")
    csec = os.getenv("QBO_CLIENT_SECRET")
    redir = os.getenv("QBO_REDIRECT_URI", "http://localhost:5000/callback")
    return AuthClient(client_id=cid, client_secret=csec, redirect_uri=redir,
                      environment=ENV, access_token=access_token, refresh_token=refresh_token)

def _headers(token:str, accept="application/json"):
    h = {"Authorization": f"Bearer {token}", "Accept": accept}
    if accept=="application/json": h["Content-Type"]="application/json"
    return h

def _refresh_if_needed():
    t = _load_tokens()
    if time.time() < t.get("expires_at", 0) - 120:
        return t
    ac = _auth_client(access_token=t.get("access_token"), refresh_token=t.get("refresh_token"))
    ac.refresh()
    t["access_token"] = ac.access_token
    t["refresh_token"] = ac.refresh_token
    t["expires_at"] = time.time() + 55*60
    _save_tokens(t)
    return t

def _request(method, path, params=None, json_body=None, accept="application/json"):
    t = _refresh_if_needed()
    realm = t["realm_id"]
    url = f"{BASE}/{realm}{path}"
    params = params or {}
    params.setdefault("minorversion", MINOR)

    backoff = 1.0
    for attempt in range(6):
        r = requests.request(method, url, headers=_headers(t["access_token"], accept),
                             params=params, json=json_body, timeout=60)
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(backoff + random.random())
            backoff = min(backoff*2, 16)
            continue
        if r.status_code >= 400:
            try:
                raise RuntimeError(f"QBO {r.status_code}: {r.json()}")
            except Exception:
                raise RuntimeError(f"QBO {r.status_code}: {r.text}")
        return r
    raise RuntimeError("QBO backoff agotado")

# ---- QBOQL (histórico/paginado) ----
def query_select_all(entity: str, where: str = "", order: str = "TxnDate ASC",
                     start: int = 1, page: int = PAGE_SIZE):
    where_sql = f" WHERE {where}" if where else ""
    sql = f"SELECT * FROM {entity}{where_sql} ORDERBY {order} STARTPOSITION {start} MAXRESULTS {page}"
    r = _request("GET", "/query", params={"query": sql})
    return r.json()

# ---- CDC (incremental) ----
def cdc_entities(entities: list[str], changed_since_iso: str):
    r = _request("GET", "/cdc", params={"entities": ",".join(entities), "changedSince": changed_since_iso})
    return r.json()
