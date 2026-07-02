"""
Держит фоновые подключения ко всем аккаунтам (VK/Avito/Telegram) живыми
постоянно, независимо от того, открыт ли у кого-то браузер. Это
ключевое отличие от десктоп-версии: раньше слушатели запускались в
момент открытия приложения на компьютере, теперь — один раз при
старте сервера, и работают всё время, пока сервер включён.
"""
import threading
import time

import storage
from platform_registry import create_connection

_connections = {}
_status = {}
_lock = threading.Lock()


def _on_message(account_id, m):
    ts = m.get("ts", int(time.time()))
    storage.save_message(
        m["id"], account_id, m.get("chat_id", ""), m.get("author", ""), m.get("text", ""),
        ts, direction="in", kind=m.get("kind", "text"), media_path=m.get("media_path"),
        native_id=m.get("native_id"),
    )


def _on_status(account_id, kind, text):
    with _lock:
        _status[account_id] = ("error" if kind == "error" else "ok", text)


def start_account(account):
    account_id = account["id"]
    stop_account(account_id)
    conn = create_connection(
        account["platform"], account["credentials"],
        on_message=lambda m, aid=account_id: _on_message(aid, m),
        on_error=lambda s, aid=account_id: _on_status(aid, "error", s),
        on_status=lambda s, aid=account_id: _on_status(aid, "status", s),
    )
    with _lock:
        _connections[account_id] = conn
    threading.Thread(target=conn.run, daemon=True).start()


def stop_account(account_id):
    with _lock:
        conn = _connections.pop(account_id, None)
    if conn is not None:
        conn.stop()


def get_connection(account_id):
    with _lock:
        return _connections.get(account_id)


def get_status(account_id):
    with _lock:
        kind, text = _status.get(account_id, ("idle", "ещё не подключался"))
        return text


def start_all():
    for account in storage.list_accounts():
        start_account(account)
