"""
Заглушка для платформ, которые пока нельзя честно подключить без
дополнительных решений на вашей стороне (WhatsApp, MAX, Сайт).
"""


class StubConnection:
    def __init__(self, platform_label, note, on_message=None, on_error=None, on_status=None):
        self.platform_label = platform_label
        self.note = note
        self.on_status = on_status
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        if self.on_status:
            self.on_status(f"{self.platform_label}: {self.note}")

    def _unavailable(self, action):
        raise NotImplementedError(f"{self.platform_label}: {action} пока не подключено — {self.note}")

    def send_message(self, chat_id, text):
        self._unavailable("отправка сообщений")

    def send_image(self, chat_id, file_path, caption=""):
        self._unavailable("отправка изображений")

    def edit_message(self, chat_id, message_id, text):
        self._unavailable("редактирование сообщений")

    def delete_message(self, chat_id, message_id):
        self._unavailable("удаление сообщений")
