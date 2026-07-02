"""
Локальное хранилище: аккаунты, сообщения (текст/картинки), статус
прочитанности диалогов. Файл messages.db и папка attachments лежат
рядом со скриптом — ничего не уходит на сторону.

ВАЖНО: структура снова изменилась (добавились картинки, правки,
статус прочитанности). Если обновляетесь с предыдущей версии —
удалите старый messages.db, он будет создан заново автоматически.
"""
import sqlite3
import os
import json
import time
import uuid
import threading

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "messages.db")
ATTACHMENTS_DIR = os.path.join(BASE_DIR, "attachments")

_lock = threading.Lock()


def _connect():
    return sqlite3.connect(DB_PATH)


def init_db():
    os.makedirs(ATTACHMENTS_DIR, exist_ok=True)
    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS accounts (
            id TEXT PRIMARY KEY,
            platform TEXT NOT NULL,
            name TEXT NOT NULL,
            credentials TEXT NOT NULL,
            created_ts INTEGER
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS messages (
            id TEXT PRIMARY KEY,
            account_id TEXT NOT NULL,
            chat_id TEXT,
            author TEXT,
            text TEXT,
            ts INTEGER,
            direction TEXT DEFAULT 'in',
            kind TEXT DEFAULT 'text',
            media_path TEXT,
            native_id TEXT,
            edited INTEGER DEFAULT 0
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS dialog_reads (
            account_id TEXT,
            chat_id TEXT,
            read_ts INTEGER,
            PRIMARY KEY (account_id, chat_id)
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
        """
    )
    conn.commit()
    conn.close()


# ---------------- аккаунты ----------------

def add_account(platform, name, credentials):
    account_id = uuid.uuid4().hex[:12]
    with _lock:
        conn = _connect()
        conn.execute(
            "INSERT INTO accounts (id, platform, name, credentials, created_ts) VALUES (?, ?, ?, ?, ?)",
            (account_id, platform, name, json.dumps(credentials), int(time.time())),
        )
        conn.commit()
        conn.close()
    return account_id


def update_account(account_id, name, credentials):
    with _lock:
        conn = _connect()
        conn.execute(
            "UPDATE accounts SET name=?, credentials=? WHERE id=?",
            (name, json.dumps(credentials), account_id),
        )
        conn.commit()
        conn.close()


def remove_account(account_id):
    with _lock:
        conn = _connect()
        conn.execute("DELETE FROM accounts WHERE id=?", (account_id,))
        conn.execute("DELETE FROM messages WHERE account_id=?", (account_id,))
        conn.execute("DELETE FROM dialog_reads WHERE account_id=?", (account_id,))
        conn.commit()
        conn.close()


def list_accounts():
    with _lock:
        conn = _connect()
        cur = conn.execute("SELECT id, platform, name, credentials FROM accounts ORDER BY created_ts ASC")
        rows = cur.fetchall()
        conn.close()
    return [{"id": r[0], "platform": r[1], "name": r[2], "credentials": json.loads(r[3])} for r in rows]


# ---------------- сообщения ----------------

def save_message(msg_id, account_id, chat_id, author, text, ts, direction="in",
                  kind="text", media_path=None, native_id=None):
    """Возвращает True, если сообщение реально новое (не дубликат)."""
    with _lock:
        conn = _connect()
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO messages
                (id, account_id, chat_id, author, text, ts, direction, kind, media_path, native_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (msg_id, account_id, chat_id, author, text, ts, direction, kind, media_path,
             str(native_id) if native_id is not None else None),
        )
        conn.commit()
        inserted = cur.rowcount > 0
        conn.close()
        return inserted


def update_message_text(msg_id, new_text):
    with _lock:
        conn = _connect()
        conn.execute("UPDATE messages SET text=?, edited=1 WHERE id=?", (new_text, msg_id))
        conn.commit()
        conn.close()


def delete_message_row(msg_id):
    with _lock:
        conn = _connect()
        cur = conn.execute("SELECT media_path FROM messages WHERE id=?", (msg_id,))
        row = cur.fetchone()
        conn.execute("DELETE FROM messages WHERE id=?", (msg_id,))
        conn.commit()
        conn.close()
    if row and row[0] and os.path.exists(row[0]):
        try:
            os.remove(row[0])
        except OSError:
            pass


def get_dialogs():
    """
    Один диалог = одна пара (account_id, chat_id). Сортировка — самые
    новые сверху. peer_name берётся из последнего ВХОДЯЩЕГО сообщения.
    unread = есть входящее сообщение новее последней отметки "прочитано".
    """
    with _lock:
        conn = _connect()
        cur = conn.execute(
            """
            SELECT
                m.account_id,
                m.chat_id,
                a.name AS account_name,
                a.platform AS platform,
                (
                    SELECT author FROM messages m_in
                    WHERE m_in.account_id = m.account_id AND m_in.chat_id = m.chat_id
                      AND m_in.direction = 'in'
                    ORDER BY m_in.ts DESC LIMIT 1
                ) AS peer_name,
                m.text AS last_text,
                m.ts AS last_ts,
                m.direction AS last_direction,
                m.kind AS last_kind,
                (
                    SELECT MAX(ts) FROM messages m_in2
                    WHERE m_in2.account_id = m.account_id AND m_in2.chat_id = m.chat_id
                      AND m_in2.direction = 'in'
                ) AS last_in_ts,
                (
                    SELECT read_ts FROM dialog_reads dr
                    WHERE dr.account_id = m.account_id AND dr.chat_id = m.chat_id
                ) AS read_ts
            FROM messages m
            JOIN accounts a ON a.id = m.account_id
            WHERE m.ts = (
                SELECT MAX(ts) FROM messages m2
                WHERE m2.account_id = m.account_id AND m2.chat_id = m.chat_id
            )
            GROUP BY m.account_id, m.chat_id
            ORDER BY m.ts DESC
            """
        )
        rows = cur.fetchall()
        conn.close()

    dialogs = []
    for row in rows:
        (account_id, chat_id, account_name, platform, peer_name, last_text, last_ts,
         last_direction, last_kind, last_in_ts, read_ts) = row
        unread = bool(last_in_ts) and (read_ts is None or last_in_ts > read_ts)
        dialogs.append({
            "account_id": account_id, "chat_id": chat_id, "account_name": account_name,
            "platform": platform, "peer_name": peer_name, "last_text": last_text,
            "last_ts": last_ts, "last_direction": last_direction, "last_kind": last_kind,
            "unread": unread,
        })
    return dialogs


def get_dialog_messages(account_id, chat_id, limit=1000):
    with _lock:
        conn = _connect()
        cur = conn.execute(
            """
            SELECT id, author, text, ts, direction, kind, media_path, native_id, edited
            FROM messages WHERE account_id=? AND chat_id=?
            ORDER BY ts ASC LIMIT ?
            """,
            (account_id, chat_id, limit),
        )
        rows = cur.fetchall()
        conn.close()
    return rows


def mark_dialog_read(account_id, chat_id, ts=None):
    ts = ts if ts is not None else int(time.time())
    with _lock:
        conn = _connect()
        conn.execute(
            """
            INSERT INTO dialog_reads (account_id, chat_id, read_ts) VALUES (?, ?, ?)
            ON CONFLICT(account_id, chat_id) DO UPDATE SET read_ts=excluded.read_ts
            """,
            (account_id, chat_id, ts),
        )
        conn.commit()
        conn.close()


def mark_all_dialogs_read(ts=None):
    """Отмечает прочитанными все диалоги (кнопка 'Прочитать всё')."""
    ts = ts if ts is not None else int(time.time())
    with _lock:
        conn = _connect()
        pairs = conn.execute("SELECT DISTINCT account_id, chat_id FROM messages").fetchall()
        for account_id, chat_id in pairs:
            conn.execute(
                """
                INSERT INTO dialog_reads (account_id, chat_id, read_ts) VALUES (?, ?, ?)
                ON CONFLICT(account_id, chat_id) DO UPDATE SET read_ts=excluded.read_ts
                """,
                (account_id, chat_id, ts),
            )
        conn.commit()
        conn.close()


def delete_dialog(account_id, chat_id):
    """Удаляет диалог (чат) целиком — только локально, в этом приложении."""
    with _lock:
        conn = _connect()
        cur = conn.execute(
            "SELECT media_path FROM messages WHERE account_id=? AND chat_id=? AND media_path IS NOT NULL",
            (account_id, chat_id),
        )
        media_paths = [r[0] for r in cur.fetchall()]
        conn.execute("DELETE FROM messages WHERE account_id=? AND chat_id=?", (account_id, chat_id))
        conn.execute("DELETE FROM dialog_reads WHERE account_id=? AND chat_id=?", (account_id, chat_id))
        conn.commit()
        conn.close()
    for path in media_paths:
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass


# ---------------- произвольные настройки приложения ----------------

def set_setting(key, value):
    with _lock:
        conn = _connect()
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        conn.commit()
        conn.close()


def get_setting(key, default=""):
    with _lock:
        conn = _connect()
        cur = conn.execute("SELECT value FROM settings WHERE key=?", (key,))
        row = cur.fetchone()
        conn.close()
        return row[0] if row else default
