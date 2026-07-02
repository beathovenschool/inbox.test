"""
Клиент Avito Messenger API.

Нужны (после подключения платного тарифа с доступом к API):
  - Client ID / Client Secret приложения на api.avito.ru
  - User ID — номер аккаунта в личном кабинете Avito

ВАЖНО про картинки: точная структура полей с изображениями в ответах
Avito Messenger API не была проверена на реальном аккаунте (нет
доступа к тестовому тарифу на момент написания). Код разбирает самые
вероятные варианты структуры и не падает, если она отличается — в
этом случае картинка просто не подгрузится, а текст сообщения
останется пустым с пометкой "📷 Изображение". Если так и произойдёт у
вас — пришлите мне реальный ответ API (можно с замазанными личными
данными), поправим разбор за один проход.

Редактирование/удаление сообщений в публичном API Avito не
поддерживается — соответствующие методы поднимают NotImplementedError.
"""
import os
import time
import requests

import storage

TOKEN_URL = "https://api.avito.ru/token"
API_BASE = "https://api.avito.ru"


class AvitoClient:
    def __init__(self, client_id, client_secret, user_id):
        self.client_id = client_id
        self.client_secret = client_secret
        self.user_id = str(user_id)
        self._access_token = None
        self._expires_at = 0

    def _ensure_token(self):
        if self._access_token and time.time() < self._expires_at - 30:
            return
        resp = requests.post(
            TOKEN_URL,
            data={
                "grant_type": "client_credentials",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
            },
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json()
        self._access_token = data["access_token"]
        self._expires_at = time.time() + data.get("expires_in", 86400)

    def _headers(self):
        self._ensure_token()
        return {"Authorization": f"Bearer {self._access_token}"}

    def get_chats(self):
        resp = requests.get(
            f"{API_BASE}/messenger/v2/accounts/{self.user_id}/chats",
            headers=self._headers(), params={"limit": 100}, timeout=20,
        )
        resp.raise_for_status()
        return resp.json().get("chats", [])

    def send_message(self, chat_id, text):
        resp = requests.post(
            f"{API_BASE}/messenger/v1/accounts/{self.user_id}/chats/{chat_id}/messages",
            headers=self._headers(), json={"message": {"text": text}, "type": "text"}, timeout=20,
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("id", "")

    def send_image(self, chat_id, file_path, caption=""):
        with open(file_path, "rb") as f:
            upload_resp = requests.post(
                f"{API_BASE}/messenger/v1/accounts/{self.user_id}/uploadImages",
                headers=self._headers(), files={"uploadfile[]": f}, timeout=60,
            )
        upload_resp.raise_for_status()
        data = upload_resp.json()
        image_id = None
        if isinstance(data, dict) and data:
            first = next(iter(data.values()))
            image_id = first.get("id") if isinstance(first, dict) else first
        if not image_id:
            raise RuntimeError("Avito: не удалось получить ID загруженного изображения (структура ответа не распознана)")

        resp = requests.post(
            f"{API_BASE}/messenger/v1/accounts/{self.user_id}/chats/{chat_id}/messages/image",
            headers=self._headers(), json={"image_id": image_id}, timeout=20,
        )
        resp.raise_for_status()
        return resp.json().get("id", "")

    def edit_message(self, chat_id, message_id, text):
        raise NotImplementedError("Avito: редактирование сообщений не поддерживается публичным API Avito")

    def delete_message(self, chat_id, message_id):
        raise NotImplementedError("Avito: удаление сообщений не поддерживается публичным API Avito")


def _extract_image_url(content):
    """Best-effort разбор структуры изображения в ответе Avito (см. docstring модуля)."""
    image_block = content.get("image") if isinstance(content, dict) else None
    if not image_block:
        return None
    try:
        if isinstance(image_block, dict):
            sizes = image_block.get("sizes", image_block)
            if isinstance(sizes, dict) and sizes:
                # Берём последний по ключу (часто это самый большой размер)
                return list(sizes.values())[-1]
    except Exception:
        return None
    return None


class AvitoPoller:
    def __init__(self, client, on_message, on_error=None, on_status=None, interval=15):
        self.client = client
        self.on_message = on_message
        self.on_error = on_error
        self.on_status = on_status
        self.interval = interval
        self._stop = False
        self._seen = set()

    def stop(self):
        self._stop = True

    def run(self):
        if self.on_status:
            self.on_status("Avito: запущен опрос чатов")
        while not self._stop:
            try:
                chats = self.client.get_chats()
                for chat in chats:
                    last = chat.get("last_message") or {}
                    msg_id = last.get("id")
                    if not msg_id or msg_id in self._seen:
                        continue
                    self._seen.add(msg_id)

                    users = chat.get("users") or [{}]
                    author_name = users[0].get("name", "Avito")
                    content = last.get("content") or {}
                    text = content.get("text", "")

                    kind = "text"
                    media_path = None
                    image_url = _extract_image_url(content)
                    if image_url:
                        try:
                            img_bytes = requests.get(image_url, timeout=30).content
                            media_path = os.path.join(storage.ATTACHMENTS_DIR, f"avito_{msg_id}.jpg")
                            with open(media_path, "wb") as f:
                                f.write(img_bytes)
                            kind = "image"
                        except Exception:
                            media_path = None
                    elif "image" in content and not text:
                        text = "📷 Изображение"

                    self.on_message(
                        {
                            "id": f"avito_{msg_id}",
                            "native_id": msg_id,
                            "chat_id": chat.get("id", ""),
                            "author": author_name,
                            "text": text,
                            "ts": last.get("created", int(time.time())),
                            "kind": kind,
                            "media_path": media_path,
                        }
                    )
                if self.on_status:
                    self.on_status("Avito: подключено, чаты обновляются")
            except Exception as e:
                if self.on_error:
                    self.on_error(f"Avito: ошибка — {e}")

            for _ in range(self.interval):
                if self._stop:
                    break
                time.sleep(1)
