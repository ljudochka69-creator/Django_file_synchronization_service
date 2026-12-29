"""Сервис синхронизации локальной папки с облачным хранилищем."""
import configparser
import logging
import os
import sys
import time
from datetime import datetime, timezone

import requests

from cloud_storage import CloudStorage

CONFIG_PATH = "config.ini"
SECTION = "settings"


class ConfigError(Exception):
    """Ошибка в параметрах запуска программы."""


def read_settings(path):
    """Читает config.ini и возвращает словарь настроек."""
    if not os.path.isfile(path):
        raise ConfigError(f"Не найден файл настроек: {path}. Запустите программу из папки проекта.")
    parser = configparser.ConfigParser()
    parser.read(path, encoding="utf-8")
    if SECTION not in parser:
        raise ConfigError(f"В файле {path} нет раздела [{SECTION}]")
    return dict(parser[SECTION])


def get_required_setting(settings, key):
    """Возвращает значение параметра или сообщает о его отсутствии."""
    value = settings.get(key, "").strip()
    if not value:
        raise ConfigError(f"В config.ini не задан параметр '{key}'")
    return value


def parse_period(settings):
    """Проверяет и возвращает период синхронизации в секундах."""
    period_text = get_required_setting(settings, "period")
    try:
        period = int(period_text)
    except ValueError:
        raise ConfigError("Параметр 'period' должен быть целым числом секунд")
    if period <= 0:
        raise ConfigError("Параметр 'period' должен быть больше нуля")
    return period


def setup_logger(log_path):
    """Настраивает запись лога в файл и возвращает логгер."""
    logging.basicConfig(
        filename=log_path,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        encoding="utf-8",
    )
    return logging.getLogger("sync")


def check_local_folder(local_path):
    """Завершает программу, если локальная папка не найдена."""
    if os.path.isdir(local_path):
        return
    print(f"Папка '{local_path}' не найдена. Проверьте параметр 'path' в config.ini.")
    sys.exit(1)


def is_folder_missing(error):
    """Определяет, что хранилище вернуло ошибку «папка не найдена»."""
    response = getattr(error, "response", None)
    return response is not None and response.status_code == 404


def ensure_remote_folder(storage):
    """Создаёт папку в облаке, если её ещё нет."""
    try:
        storage.get_info()
    except requests.HTTPError as error:
        if not is_folder_missing(error):
            raise
        storage.create_folder()


def get_local_files(local_path, logger):
    """Возвращает словарь «имя файла: время изменения» для локальной папки."""
    files = {}
    for name in os.listdir(local_path):
        file_path = os.path.join(local_path, name)
        try:
            if not os.path.isfile(file_path):
                continue
            files[name] = datetime.fromtimestamp(os.path.getmtime(file_path), tz=timezone.utc)
        except OSError as error:
            logger.error("Не удалось прочитать файл %s: %s", name, error)
    return files


def select_new_files(local_files, remote_files):
    """Возвращает имена файлов, которых ещё нет в облаке."""
    new_files = []
    for name in local_files:
        if name in remote_files:
            continue
        new_files.append(name)
    return new_files


def select_changed_files(local_files, remote_files):
    """Возвращает имена файлов, локальная версия которых новее облачной."""
    changed_files = []
    for name, local_time in local_files.items():
        if name in remote_files and remote_files[name] < local_time:
            changed_files.append(name)
    return changed_files


def select_extra_files(local_files, remote_files):
    """Возвращает имена файлов, удалённых локально, но оставшихся в облаке."""
    extra_files = []
    for name in remote_files:
        if name in local_files:
            continue
        extra_files.append(name)
    return extra_files


def upload_file(name, local_path, storage, logger, overwrite):
    """Загружает или перезаписывает один файл, логируя результат."""
    file_path = os.path.join(local_path, name)
    try:
        if overwrite:
            storage.reload(file_path)
        else:
            storage.load(file_path)
    except (requests.RequestException, OSError) as error:
        logger.error("Ошибка при загрузке файла %s: %s", name, error)
        return
    logger.info("Файл %s загружен в облако", name)


def delete_file(name, storage, logger):
    """Удаляет один файл из облака, логируя результат."""
    try:
        storage.delete(name)
    except (requests.RequestException, OSError) as error:
        logger.error("Ошибка при удалении файла %s: %s", name, error)
        return
    logger.info("Файл %s удалён из облака", name)


def sync(local_path, storage, logger):
    """Синхронизирует локальную папку с облачным хранилищем."""
    try:
        local_files = get_local_files(local_path, logger)
        remote_files = storage.get_info()
    except (requests.RequestException, OSError) as error:
        logger.error("Ошибка синхронизации: %s", error)
        return
    for name in select_extra_files(local_files, remote_files):
        delete_file(name, storage, logger)
    for name in select_new_files(local_files, remote_files):
        upload_file(name, local_path, storage, logger, overwrite=False)
    for name in select_changed_files(local_files, remote_files):
        upload_file(name, local_path, storage, logger, overwrite=True)
    logger.info("Синхронизация завершена. Локальных файлов: %s", len(local_files))


def configure_program():
    """Читает настройки и создаёт объекты программы, либо завершает работу."""
    try:
        settings = read_settings(CONFIG_PATH)
        local_path = get_required_setting(settings, "path")
        folder = get_required_setting(settings, "remote_folder")
        token = get_required_setting(settings, "token")
        log_path = get_required_setting(settings, "log_path")
        period = parse_period(settings)
        check_local_folder(local_path)
        logger = setup_logger(log_path)
        storage = CloudStorage(token, folder)
        ensure_remote_folder(storage)
    except ConfigError as error:
        print(error)
        sys.exit(1)
    except requests.RequestException:
        print("Не удалось подключиться к Яндекс.Диску. Проверьте токен доступа и интернет.")
        sys.exit(1)
    return local_path, storage, logger, period, log_path


def main():
    """Настраивает программу и запускает бесконечный цикл синхронизации."""
    local_path, storage, logger, period, log_path = configure_program()
    logger.info("Программа запущена. Синхронизируемая папка: %s", local_path)
    print(f"Синхронизация папки {local_path} запущена. Лог: {log_path}")
    while True:
        sync(local_path, storage, logger)
        time.sleep(period)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Работа программы прервана пользователем.")
