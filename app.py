import os
import time
import hmac
import hashlib
import secrets
import base64
import json
from typing import Optional

import requests
from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel

BOT_TOKEN = os.environ["BOT_TOKEN"]
APP_SECRET = os.environ["APP_SECRET"]
BASE_URL = os.environ["BASE_URL"].rstrip("/")

PAIR_TTL_SECONDS = 10 * 60

app = FastAPI(title="DotaPing Online", version="0.3.0")

# Short-lived codes only need to survive long enough for pairing.
# Device tokens themselves are stateless/signed and survive restarts.
pair_codes = {}

def tg(method: str, payload: dict):
    r = requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/{method}",
        json=payload,
        timeout=20,
    )
    r.raise_for_status()
    return r.json()

def send_message(chat_id: int, text: str):
    tg("sendMessage", {"chat_id": chat_id, "text": text})

def make_pair_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    while True:
        code = "".join(secrets.choice(alphabet) for _ in range(6))
        if code not in pair_codes:
            return code

def cleanup_codes():
    now = int(time.time())
    dead = [code for code, row in pair_codes.items() if row["expires_at"] < now]
    for code in dead:
        pair_codes.pop(code, None)

def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")

def b64url_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)

def create_device_token(chat_id: int) -> str:
    payload = json.dumps(
        {"chat_id": chat_id, "v": 1},
        separators=(",", ":"),
    ).encode()
    payload_b64 = b64url(payload)
    sig = hmac.new(
        APP_SECRET.encode(),
        payload_b64.encode(),
        hashlib.sha256,
    ).digest()
    return f"{payload_b64}.{b64url(sig)}"

def verify_device_token(token: str) -> int:
    try:
        payload_b64, sig_b64 = token.split(".", 1)
        expected = hmac.new(
            APP_SECRET.encode(),
            payload_b64.encode(),
            hashlib.sha256,
        ).digest()
        actual = b64url_decode(sig_b64)
        if not hmac.compare_digest(expected, actual):
            raise ValueError("bad signature")
        payload = json.loads(b64url_decode(payload_b64))
        return int(payload["chat_id"])
    except Exception:
        raise HTTPException(401, "Invalid device token")

class PairIn(BaseModel):
    code: str

class EventIn(BaseModel):
    event: str

@app.on_event("startup")
def on_startup():
    # Register Telegram webhook on every deploy/restart.
    try:
        tg("setWebhook", {"url": f"{BASE_URL}/telegram/webhook"})
        print("Telegram webhook configured.")
    except Exception as exc:
        print("Webhook setup failed:", exc)

@app.get("/")
def root():
    return {"service": "DotaPing", "ok": True}

@app.get("/health")
def health():
    return {"ok": True, "version": "0.3.0"}

@app.post("/telegram/webhook")
async def telegram_webhook(request: Request):
    update = await request.json()
    msg = update.get("message") or {}
    chat = msg.get("chat") or {}
    chat_id = chat.get("id")
    text = (msg.get("text") or "").strip()

    if not chat_id:
        return {"ok": True}

    if text.startswith("/start") or text.startswith("/pair"):
        cleanup_codes()
        code = make_pair_code()
        pair_codes[code] = {
            "chat_id": int(chat_id),
            "expires_at": int(time.time()) + PAIR_TTL_SECONDS,
        }
        send_message(
            int(chat_id),
            "🎮 DotaPing\n\n"
            f"Код привязки / Pairing code: {code}\n\n"
            "Введи его в DotaPing на ПК.\n"
            "Enter it in DotaPing on your PC.\n\n"
            "Код действует 10 минут."
        )
    elif text.startswith("/help"):
        send_message(
            int(chat_id),
            "Отправь /pair, чтобы получить новый код привязки.\n"
            "Send /pair to get a new pairing code."
        )

    return {"ok": True}

@app.post("/api/pair")
def pair(data: PairIn):
    cleanup_codes()
    code = data.code.strip().upper()
    row = pair_codes.get(code)

    if not row:
        raise HTTPException(400, "Invalid or expired pairing code")

    if row["expires_at"] < int(time.time()):
        pair_codes.pop(code, None)
        raise HTTPException(400, "Invalid or expired pairing code")

    chat_id = row["chat_id"]
    pair_codes.pop(code, None)

    token = create_device_token(chat_id)

    send_message(
        chat_id,
        "✅ DotaPing подключён к этому ПК.\n"
        "DotaPing is connected to this PC."
    )
    return {"device_token": token}

@app.post("/api/event")
def event(data: EventIn, authorization: Optional[str] = Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Missing device token")

    token = authorization.removeprefix("Bearer ").strip()
    chat_id = verify_device_token(token)

    if data.event != "match_found":
        raise HTTPException(400, "Unknown event")

    send_message(
        chat_id,
        "🎮 DOTA 2 — ИГРА НАЙДЕНА!\n\n"
        "MATCH FOUND — go accept!"
    )
    return {"ok": True}
