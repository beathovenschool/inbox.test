"""
Backend веб-версии единого инбокса.

Запуск (для разработки):
    pip install -r requirements.txt
    uvicorn server:app --host 0.0.0.0 --port 8000

Для реального использования с телефона и тем более как Telegram Mini
App нужен публичный HTTPS-адрес — см. README.md, раздел "Деплой".
"""
import os
import shutil
import time
import uuid
from typing import Optional

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import storage
import connections
from platform_registry import PLATFORMS

app = FastAPI(title="Единый инбокс — API")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


@app.on_event("startup")
def on_startup():
    storage.init_db()
    connections.start_all()


# ---------------- схемы запросов ----------------

class AccountIn(BaseModel):
    platform: str
    name: str
    credentials: dict


class TextMessageIn(BaseModel):
    text: str


class EditMessageIn(BaseModel):
    text: str


# ---------------- площадки ----------------

@app.get("/api/platforms")
def list_platforms():
    """Какие платформы доступны и какие поля нужны для каждой — фронтенд строит форму по этому ответу."""
    return PLATFORMS


# ---------------- аккаунты ----------------

@app.get("/api/accounts")
def list_accounts():
    accounts = storage.list_accounts()
    for a in accounts:
        a["status"] = connections.get_status(a["id"])
    return accounts


@app.post("/api/accounts")
def add_account(payload: AccountIn):
    if payload.platform not in PLATFORMS:
        raise HTTPException(400, f"Неизвестная платформа: {payload.platform}")
    account_id = storage.add_account(payload.platform, payload.name, payload.credentials)
    account = {"id": account_id, "platform": payload.platform, "name": payload.name, "credentials": payload.credentials}
    connections.start_account(account)
    return {"id": account_id}


@app.put("/api/accounts/{account_id}")
def update_account(account_id: str, payload: AccountIn):
    storage.update_account(account_id, payload.name, payload.credentials)
    account = {"id": account_id, "platform": payload.platform, "name": payload.name, "credentials": payload.credentials}
    connections.start_account(account)  # перезапуск с новыми данными
    return {"ok": True}


@app.delete("/api/accounts/{account_id}")
def remove_account(account_id: str):
    connections.stop_account(account_id)
    storage.remove_account(account_id)
    return {"ok": True}


# ---------------- диалоги ----------------

@app.get("/api/dialogs")
def list_dialogs():
    dialogs = storage.get_dialogs()
    for d in dialogs:
        d["platform_label"] = PLATFORMS.get(d["platform"], {}).get("label", d["platform"])
    return dialogs


@app.post("/api/dialogs/mark_all_read")
def mark_all_read():
    storage.mark_all_dialogs_read()
    return {"ok": True}


@app.post("/api/dialogs/{account_id}/{chat_id}/mark_read")
def mark_read(account_id: str, chat_id: str):
    storage.mark_dialog_read(account_id, chat_id)
    return {"ok": True}


@app.delete("/api/dialogs/{account_id}/{chat_id}")
def delete_dialog(account_id: str, chat_id: str):
    storage.delete_dialog(account_id, chat_id)
    return {"ok": True}


@app.get("/api/dialogs/{account_id}/{chat_id}/messages")
def get_messages(account_id: str, chat_id: str):
    rows = storage.get_dialog_messages(account_id, chat_id)
    result = []
    for msg_id, author, text, ts, direction, kind, media_path, native_id, edited in rows:
        result.append({
            "id": msg_id, "author": author, "text": text, "ts": ts, "direction": direction,
            "kind": kind, "media_url": f"/api/media/{os.path.basename(media_path)}" if media_path else None,
            "native_id": native_id, "edited": bool(edited),
        })
    return result


# ---------------- отправка / правка / удаление сообщений ----------------

@app.post("/api/dialogs/{account_id}/{chat_id}/send_text")
def send_text(account_id: str, chat_id: str, payload: TextMessageIn):
    conn = connections.get_connection(account_id)
    if conn is None:
        raise HTTPException(409, "Аккаунт сейчас не подключён")
    native_id = conn.send_message(chat_id, payload.text)
    msg_id = f"out_{uuid.uuid4().hex[:10]}"
    storage.save_message(msg_id, account_id, chat_id, "Вы", payload.text, int(time.time()), direction="out", native_id=native_id)
    return {"ok": True, "id": msg_id}


@app.post("/api/dialogs/{account_id}/{chat_id}/send_image")
def send_image(account_id: str, chat_id: str, caption: str = Form(""), file: UploadFile = File(...)):
    conn = connections.get_connection(account_id)
    if conn is None:
        raise HTTPException(409, "Аккаунт сейчас не подключён")
    ext = os.path.splitext(file.filename or "")[1] or ".jpg"
    local_path = os.path.join(storage.ATTACHMENTS_DIR, f"out_{uuid.uuid4().hex[:10]}{ext}")
    os.makedirs(storage.ATTACHMENTS_DIR, exist_ok=True)
    with open(local_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    native_id = conn.send_image(chat_id, local_path, caption)
    msg_id = f"out_{uuid.uuid4().hex[:10]}"
    storage.save_message(
        msg_id, account_id, chat_id, "Вы", caption, int(time.time()),
        direction="out", kind="image", media_path=local_path, native_id=native_id,
    )
    return {"ok": True, "id": msg_id}


@app.put("/api/messages/{account_id}/{chat_id}/{native_id}")
def edit_message(account_id: str, chat_id: str, native_id: str, payload: EditMessageIn, msg_id: Optional[str] = None):
    conn = connections.get_connection(account_id)
    if conn is None:
        raise HTTPException(409, "Аккаунт сейчас не подключён")
    try:
        conn.edit_message(chat_id, native_id, payload.text)
    except NotImplementedError as e:
        raise HTTPException(501, str(e))
    if msg_id:
        storage.update_message_text(msg_id, payload.text)
    return {"ok": True}


@app.delete("/api/messages/{account_id}/{chat_id}/{native_id}")
def delete_message(account_id: str, chat_id: str, native_id: str, msg_id: Optional[str] = None, local_only: bool = False):
    if not local_only:
        conn = connections.get_connection(account_id)
        if conn is None:
            raise HTTPException(409, "Аккаунт сейчас не подключён")
        try:
            conn.delete_message(chat_id, native_id)
        except NotImplementedError as e:
            raise HTTPException(501, str(e))
    if msg_id:
        storage.delete_message_row(msg_id)
    return {"ok": True}


# ---------------- вложения ----------------

@app.get("/api/media/{filename}")
def get_media(filename: str):
    path = os.path.join(storage.ATTACHMENTS_DIR, filename)
    if not os.path.exists(path):
        raise HTTPException(404, "Файл не найден")
    return FileResponse(path)


# ---------------- статика фронтенда ----------------
app.mount("/", StaticFiles(directory=os.path.join(BASE_DIR, "static"), html=True), name="static")
