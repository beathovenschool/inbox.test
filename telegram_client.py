"""
Telegram через Bot API (официальный, без вебхуков — long polling).
Бот создаётся у @BotFather; клиенты пишут по ссылке t.me/ваш_бот.
"""
import os
import time
import requests

import storage


class TelegramBotListener:
    def __init__(self, bot_token, on_message, on_error=None, on_status=None):
        self.token = bot_token
        self.on_message = on_message
        self.on_error = on_error
        self.on_status = on_status
        self._stop = False
        self._offset = 0

    def stop(self):
        self._stop = True

    def _url(self, method):
        return f"https://api.telegram.org/bot{self.token}/{method}"

    # ---------------- отправка ----------------

    def send_message(self, chat_id, text):
        resp = requests.post(self._url("sendMessage"), data={"chat_id": chat_id, "text": text}, timeout=20)
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(data.get("description", "Telegram: ошибка отправки сообщения"))
        return data["result"]["message_id"]

    def send_image(self, chat_id, file_path, caption=""):
        with open(file_path, "rb") as f:
            resp = requests.post(
                self._url("sendPhoto"),
                data={"chat_id": chat_id, "caption": caption},
                files={"photo": f},
                timeout=60,
            )
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(data.get("description", "Telegram: ошибка отправки изображения"))
        return data["result"]["message_id"]

    def edit_message(self, chat_id, message_id, text):
        resp = requests.post(
            self._url("editMessageText"),
            data={"chat_id": chat_id, "message_id": message_id, "text": text},
            timeout=20,
        )
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(data.get("description", "Telegram: ошибка редактирования"))
        return data["result"]

    def delete_message(self, chat_id, message_id):
        resp = requests.post(
            self._url("deleteMessage"), data={"chat_id": chat_id, "message_id": message_id}, timeout=20
        )
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(data.get("description", "Telegram: ошибка удаления"))
        return data["result"]

    # ---------------- приём ----------------

    def _download_photo(self, file_id):
        try:
            info = requests.get(self._url("getFile"), params={"file_id": file_id}, timeout=20).json()
            if not info.get("ok"):
                return None
            file_path = info["result"]["file_path"]
            url = f"https://api.telegram.org/file/bot{self.token}/{file_path}"
            data = requests.get(url, timeout=30).content
            ext = os.path.splitext(file_path)[1] or ".jpg"
            local_path = os.path.join(storage.ATTACHMENTS_DIR, f"tg_{file_id}{ext}")
            with open(local_path, "wb") as f:
                f.write(data)
            return local_path
        except Exception:
            return None

    def run(self):
        try:
            me = requests.get(self._url("getMe"), timeout=15).json()
            if not me.get("ok"):
                raise RuntimeError(me.get("description", "неверный токен бота"))
            username = me["result"].get("username", "")
            if self.on_status:
                self.on_status(f"Telegram: подключен бот @{username}")
        except Exception as e:
            if self.on_error:
                self.on_error(f"Telegram: не удалось подключиться — {e}")
            return

        while not self._stop:
            try:
                resp = requests.get(
                    self._url("getUpdates"),
                    params={"offset": self._offset, "timeout": 25},
                    timeout=30,
                ).json()
                if not resp.get("ok"):
                    raise RuntimeError(resp.get("description", "ошибка Telegram API"))

                for update in resp.get("result", []):
                    self._offset = update["update_id"] + 1
                    msg = update.get("message")
                    if not msg:
                        continue
                    chat = msg.get("chat", {})
                    sender = msg.get("from", {})
                    name = " ".join(
                        part for part in [sender.get("first_name"), sender.get("last_name")] if part
                    ) or sender.get("username") or str(chat.get("id"))

                    kind = "text"
                    media_path = None
                    text = msg.get("text", "")

                    photos = msg.get("photo")
                    if photos:
                        largest = photos[-1]
                        media_path = self._download_photo(largest["file_id"])
                        kind = "image" if media_path else "text"
                        text = msg.get("caption", "")
                        if not media_path:
                            text = text or "📷 Изображение (не удалось скачать)"
                    elif msg.get("document"):
                        doc = msg["document"]
                        text = msg.get("caption") or f"📎 Документ: {doc.get('file_name', 'файл')}"
                    elif msg.get("voice"):
                        text = "🎤 Голосовое сообщение"
                    elif msg.get("sticker"):
                        emoji = msg["sticker"].get("emoji", "")
                        text = f"🙂 Стикер {emoji}".strip()
                    elif msg.get("video"):
                        text = msg.get("caption") or "🎬 Видео"
                    elif msg.get("video_note"):
                        text = "🎬 Видеосообщение"

                    if kind == "text" and not text:
                        continue

                    self.on_message(
                        {
                            "id": f"tg_{chat.get('id')}_{msg['message_id']}",
                            "native_id": msg["message_id"],
                            "chat_id": str(chat.get("id")),
                            "author": name,
                            "text": text,
                            "ts": msg.get("date", int(time.time())),
                            "kind": kind,
                            "media_path": media_path,
                        }
                    )
            except requests.RequestException as e:
                if self.on_error:
                    self.on_error(f"Telegram: ошибка сети — {e}")
                time.sleep(5)
            except Exception as e:
                if self.on_error:
                    self.on_error(f"Telegram: ошибка — {e}")
                time.sleep(5)
