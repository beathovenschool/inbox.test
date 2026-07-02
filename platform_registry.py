"""
Единый реестр площадок: какие поля показывать в форме добавления
аккаунта и как создать рабочее подключение с общим интерфейсом
(run/stop/send_message/send_image/edit_message/delete_message).
"""
from vk_client import VKGroupListener
from avito_client import AvitoClient, AvitoPoller
from telegram_client import TelegramBotListener
from stub_clients import StubConnection

PLATFORMS = {
    "vk": {
        "label": "VK",
        "fields": [
            ("token", "Токен сообщества", True),
            ("group_id", "ID группы или короткое имя (vk.com/имя)", False),
        ],
        "implemented": True,
    },
    "avito": {
        "label": "Avito",
        "fields": [
            ("client_id", "Client ID", False),
            ("client_secret", "Client Secret", True),
            ("user_id", "User ID", False),
        ],
        "implemented": True,
    },
    "telegram": {
        "label": "Telegram",
        "fields": [
            ("bot_token", "Токен бота (от @BotFather)", True),
        ],
        "implemented": True,
    },
    "whatsapp": {
        "label": "WhatsApp",
        "fields": [],
        "implemented": False,
        "note": "нужен официальный WhatsApp Business API с верификацией бизнеса в Meta — обсудим отдельно",
    },
    "max": {
        "label": "MAX",
        "fields": [],
        "implemented": False,
        "note": "уточняем, какой API для бизнеса есть у MAX — обсудим отдельно",
    },
    "site": {
        "label": "Сайт",
        "fields": [],
        "implemented": False,
        "note": "нужен виджет на сайте + публичный сервер для приёма сообщений — обсудим отдельно",
    },
}


class AvitoConnectionAdapter:
    """Приводит AvitoClient + AvitoPoller к общему интерфейсу подключения."""

    def __init__(self, credentials, on_message, on_error, on_status):
        self.client = AvitoClient(credentials["client_id"], credentials["client_secret"], credentials["user_id"])
        self.poller = AvitoPoller(self.client, on_message=on_message, on_error=on_error, on_status=on_status)

    def run(self):
        self.poller.run()

    def stop(self):
        self.poller.stop()

    def send_message(self, chat_id, text):
        return self.client.send_message(chat_id, text)

    def send_image(self, chat_id, file_path, caption=""):
        return self.client.send_image(chat_id, file_path, caption)

    def edit_message(self, chat_id, message_id, text):
        return self.client.edit_message(chat_id, message_id, text)

    def delete_message(self, chat_id, message_id):
        return self.client.delete_message(chat_id, message_id)


def create_connection(platform, credentials, on_message, on_error, on_status):
    info = PLATFORMS[platform]
    if not info["implemented"]:
        return StubConnection(info["label"], info.get("note", "пока не подключено"), on_status=on_status)

    if platform == "vk":
        return VKGroupListener(credentials["token"], credentials["group_id"], on_message, on_error, on_status)
    if platform == "avito":
        return AvitoConnectionAdapter(credentials, on_message, on_error, on_status)
    if platform == "telegram":
        return TelegramBotListener(credentials["bot_token"], on_message, on_error, on_status)

    raise ValueError(f"Неизвестная платформа: {platform}")
