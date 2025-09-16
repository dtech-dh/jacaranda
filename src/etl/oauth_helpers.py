import os, json, time
from flask import Flask, redirect, request
from dotenv import load_dotenv
from intuitlib.client import AuthClient
from intuitlib.enums import Scopes

load_dotenv()

CLIENT_ID = os.getenv("QBO_CLIENT_ID")
CLIENT_SECRET = os.getenv("QBO_CLIENT_SECRET")
REDIRECT_URI = os.getenv("QBO_REDIRECT_URI", "http://localhost:5000/callback")
ENVIRONMENT = os.getenv("QBO_ENVIRONMENT", "sandbox")
TOKEN_PATH = os.getenv("QBO_TOKENS_PATH", "/data/tokens.json")

app = Flask(__name__)

def _save_tokens(d: dict):
    os.makedirs(os.path.dirname(TOKEN_PATH), exist_ok=True)
    with open(TOKEN_PATH, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)

def _auth_client(access_token=None, refresh_token=None):
    return AuthClient(
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        redirect_uri=REDIRECT_URI,
        environment=ENVIRONMENT,
        access_token=access_token,
        refresh_token=refresh_token,
    )

@app.get("/")
def home():
    return "OK. Abrí /start para autorizar."

@app.get("/start")
def start():
    ac = _auth_client()
    url = ac.get_authorization_url([Scopes.ACCOUNTING])  # scope de contabilidad
    print(f"[QBO] Authorization URL: {url}", flush=True)
    return redirect(url)

@app.get("/callback")
def callback():
    code = request.args.get("code")
    realm_id = request.args.get("realmId")
    if not code or not realm_id:
        return "Faltan 'code' o 'realmId'", 400
    ac = _auth_client()
    ac.get_bearer_token(code, realm_id=realm_id)
    data = {
        "access_token": ac.access_token,
        "refresh_token": ac.refresh_token,  # rota en cada refresh
        "realm_id": ac.realm_id,
        "expires_at": time.time() + 55*60
    }
    _save_tokens(data)
    return "Tokens guardados en /data/tokens.json. Ya podés cerrar esta ventana."

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
