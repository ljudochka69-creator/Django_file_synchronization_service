"""Класс-коннектор для работы с облачным хранилищем Яндекс.Диск."""
import os
from datetime import datetime

import requests

API_URL = "https://cloud-api.yandex.net/v1/disk/resources"
UPLOAD_URL = "https://cloud-api.yandex.net/v1/disk/resources/upload"
LIMIT = 1000


class CloudStorage:
    """Инкапсулирует всю логику работы с Яндекс.Диском."""

    def __init__(self, token, folder):
        self.folder = folder.strip("/")
        self.headers = {"Authorization": "OAuth " + token}

    def _full_path(self):
        """Собирает путь к папке в облаке."""
        return "disk:/" + self.folder

    def _file_path(self, filename):
        """Собирает путь к файлу в облаке."""
        return self._full_path() + "/" + filename

    def _api_request(self, method, url, **kwargs):
        """Выполняет запрос к API и проверяет статус ответа."""
        response = requests.request(method, url, headers=self.headers, **kwargs)
        response.raise_for_status()
        return response

    def _parse_time(self, value):
        """Преобразует строку времени из API в объект datetime."""
        return datetime.fromisoformat(value)

    def _get_upload_href(self, filename, overwrite):
        """Получает ссылку для загрузки файла в облако."""
        params = {"path": self._file_path(filename), "overwrite": overwrite}
        response = self._api_request("GET", UPLOAD_URL, params=params)
        return response.json()["href"]

    def _upload_by_href(self, href, path):
        """Отправляет содержимое локального файла по полученной ссылке."""
        with open(path, "rb") as file:
            response = requests.put(href, data=file)
        response.raise_for_status()

    def get_info(self):
        """Возвращает словарь «имя файла: время последнего изменения»."""
        params = {"path": self._full_path(), "limit": LIMIT}
        response = self._api_request("GET", API_URL, params=params)
        items = response.json()["_embedded"]["items"]
        files = {}
        for item in items:
            if item["type"] != "file":
                continue
            files[item["name"]] = self._parse_time(item["modified"])
        return files

    def load(self, path):
        """Загружает новый файл в хранилище."""
        href = self._get_upload_href(os.path.basename(path), False)
        self._upload_by_href(href, path)

    def reload(self, path):
        """Перезаписывает существующий файл в хранилище."""
        href = self._get_upload_href(os.path.basename(path), True)
        self._upload_by_href(href, path)

    def delete(self, filename):
        """Удаляет файл из хранилища."""
        params = {"path": self._file_path(filename), "permanently": True}
        self._api_request("DELETE", API_URL, params=params)

    def create_folder(self):
        """Создаёт папку для резервных копий в хранилище."""
        self._api_request("PUT", API_URL, params={"path": self._full_path()})
