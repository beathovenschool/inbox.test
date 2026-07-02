"""
Слушатель и отправитель сообщений сообщества ВК через Bots Long Poll API.

Что нужно от пользователя:
  - токен сообщества с правами "Сообщения сообщества" И "Управление
    сообществом" (второе нужно для long poll)
  - включённый Long Poll API в режиме "Bots API"
  - числовой ID группы (без минуса)
"""
import os
import time
import requests

import storage

API_VERSION = "5.199"
API_BASE = "https://api.vk.com/method/"


class VKGroupListener:
    def __init__(self, group_token, group_id, on_message, on_error=None, on_status=None):
        self.token = group_token
        self.group_id = str(group_id)
        self.on_message = on_message
        self.on_error = on_error
        self.on_status = on_status

        self._stop = False
        self._ts = None
        self._server = None
        self._key = None
        self._name_cache = {}

    def stop(self):
        self._stop = True

    def _resolve_group_id(self):
        """Позволяет указывать не только числовой ID, но и короткое имя группы (vk.com/имя)."""
        if self.group_id.lstrip("-").isdigit():
            return
        resp = self._call("groups.getById", group_id=self.group_id)
        groups = resp.get("groups", resp) if isinstance(resp, dict) else resp
        if not groups:
            raise RuntimeError(f"Группа «{self.group_id}» не найдена")
        self.group_id = str(groups[0]["id"])

    def _call(self, method, **params):
        params["access_token"] = self.token
        params["v"] = API_VERSION
        resp = requests.post(API_BASE + method, data=params, timeout=25)
        data = resp.json()
        if "error" in data:
            msg = data["error"].get("error_msg", str(data["error"]))
            if "scope" in msg.lower():
                msg += (
                    ". Пересоздайте токен сообщества (Управление → Работа с API → "
                    "Ключи доступа) и отметьте ОБА права: «Сообщения сообщества» "
                    "и «Управление сообществом»."
                )
            raise RuntimeError(msg)
        return data["response"]

    def _get_long_poll_server(self):
        resp = self._call("groups.getLongPollServer", group_id=self.group_id)
        self._server = resp["server"]
        self._key = resp["key"]
        self._ts = resp["ts"]

    def _resolve_name(self, vk_id):
        if vk_id in self._name_cache:
            return self._name_cache[vk_id]
        name = str(vk_id)
        try:
            if vk_id > 0:
                resp = self._call("users.get", user_ids=vk_id)
                if resp:
                    name = f"{resp[0].get('first_name', '')} {resp[0].get('last_name', '')}".strip()
            elif vk_id < 0:
                resp = self._call("groups.getById", group_id=str(-vk_id))
                groups = resp.get("groups", resp) if isinstance(resp, dict) else resp
                if groups:
                    name = groups[0].get("name", name)
        except Exception:
            pass
        self._name_cache[vk_id] = name
        return name

    # ---------------- отправка ----------------

    def send_message(self, peer_id, text):
        random_id = int(time.time() * 1000) % 2147483647
        result = self._call("messages.send", peer_id=peer_id, message=text, random_id=random_id)
        return result  # VK возвращает целое число — ID отправленного сообщения

    def send_image(self, peer_id, file_path, caption=""):
        upload_info = self._call("photos.getMessagesUploadServer", peer_id=peer_id)
        upload_url = upload_info["upload_url"]
        with open(file_path, "rb") as f:
            upload_resp = requests.post(upload_url, files={"photo": f}, timeout=60).json()
        saved = self._call(
            "photos.saveMessagesPhoto",
            photo=upload_resp["photo"], server=upload_resp["server"], hash=upload_resp["hash"],
        )
        photo = saved[0]
        attachment = f"photo{photo['owner_id']}_{photo['id']}"
        random_id = int(time.time() * 1000) % 2147483647
        return self._call(
            "messages.send", peer_id=peer_id, attachment=attachment, message=caption, random_id=random_id
        )

    def edit_message(self, peer_id, message_id, text):
        return self._call("messages.edit", peer_id=peer_id, message_id=message_id, message=text)

    def delete_message(self, peer_id, message_id):
        return self._call("messages.delete", peer_id=peer_id, message_ids=str(message_id), delete_for_all=1)

    # ---------------- приём ----------------

    ATTACHMENT_LABELS = {
        "sticker": "🙂 Стикер",
        "audio_message": "🎤 Голосовое сообщение",
        "doc": "📎 Документ",
        "video": "🎬 Видео",
        "wall": "📌 Запись со стены",
        "link": "🔗 Ссылка",
        "audio": "🎵 Аудио",
    }

    def _extract_attachment(self, obj):
        """Возвращает (kind, media_path, fallback_text) для вложений сообщения."""
        attachments = obj.get("attachments", [])
        if not attachments:
            return "text", None, None

        for att in attachments:
            if att.get("type") != "photo":
                continue
            sizes = att.get("photo", {}).get("sizes", [])
            if not sizes:
                continue
            url = max(sizes, key=lambda s: s.get("width", 0)).get("url")
            if not url:
                continue
            try:
                img_bytes = requests.get(url, timeout=30).content
                local_path = os.path.join(storage.ATTACHMENTS_DIR, f"vk_{obj['id']}.jpg")
                with open(local_path, "wb") as f:
                    f.write(img_bytes)
                return "image", local_path, None
            except Exception:
                return "text", None, "📷 Изображение (не удалось скачать)"

        first_type = attachments[0].get("type", "")
        label = self.ATTACHMENT_LABELS.get(first_type, f"📎 Вложение ({first_type})")
        return "text", None, label

    def run(self):
        try:
            self._resolve_group_id()
            self._get_long_poll_server()
            if self.on_status:
                self.on_status(f"ВК: подключено к группе {self.group_id}")
        except Exception as e:
            if self.on_error:
                self.on_error(f"ВК: не удалось подключиться — {e}")
            return

        while not self._stop:
            try:
                params = {"act": "a_check", "key": self._key, "ts": self._ts, "wait": 25}
                resp = requests.get(self._server, params=params, timeout=30).json()

                if "failed" in resp:
                    self._get_long_poll_server()
                    continue

                self._ts = resp.get("ts", self._ts)
                for update in resp.get("updates", []):
                    if update.get("type") != "message_new":
                        continue
                    obj = update["object"]["message"]
                    from_id = obj.get("from_id", 0)

                    kind, media_path, fallback_text = self._extract_attachment(obj)
                    text = obj.get("text", "") or (fallback_text or "")

                    self.on_message(
                        {
                            "id": f"vk_{obj['id']}",
                            "native_id": obj["id"],
                            "chat_id": str(obj.get("peer_id", from_id)),
                            "author": self._resolve_name(from_id),
                            "text": text,
                            "ts": obj.get("date", int(time.time())),
                            "kind": kind,
                            "media_path": media_path,
                        }
                    )
            except requests.RequestException as e:
                if self.on_error:
                    self.on_error(f"ВК: ошибка сети — {e}")
                time.sleep(5)
            except Exception as e:
                if self.on_error:
                    self.on_error(f"ВК: ошибка — {e}")
                time.sleep(5)
