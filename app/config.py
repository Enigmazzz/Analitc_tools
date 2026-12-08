"""Настройки приложения: переменные окружения и файл data/settings.json (его правит страница «Настройки»)."""
import json
import os
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
MODELS_DIR = DATA_DIR / "models"
MODELS_DIR.mkdir(parents=True, exist_ok=True)
SETTINGS_FILE = DATA_DIR / "settings.json"
_lock = threading.Lock()

DEFAULTS = {
    "provider": "demo",                      # demo | gigachat
    "gigachat_credentials": "",              # «Ключ авторизации» из личного кабинета GigaChat API
    "gigachat_scope": "GIGACHAT_API_PERS",   # PERS – физлица, B2B / CORP – юрлица
    "gigachat_model": "GigaChat-2-Pro",
    "verify_ssl": True,                      # False только для отладки
    "ca_bundle": "",                         # путь к .pem с сертификатами НУЦ Минцифры
}


def load_settings():
    data = dict(DEFAULTS)
    with _lock:
        if SETTINGS_FILE.exists():
            try:
                data.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass
    env_key = os.getenv("GIGACHAT_CREDENTIALS")
    if env_key and not data["gigachat_credentials"]:
        data["gigachat_credentials"] = env_key
    return data


def save_settings(patch):
    data = load_settings()
    allowed = set(DEFAULTS)
    for k, v in patch.items():
        if k in allowed and v is not None:
            if k == "gigachat_credentials" and v == "":      # пустое поле не стирает сохранённый ключ
                continue
            data[k] = v
    with _lock:
        SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def public_settings():
    s = load_settings()
    key = s.get("gigachat_credentials", "")
    s["gigachat_credentials"] = ""
    s["has_credentials"] = bool(key)
    s["credentials_hint"] = ("…" + key[-4:]) if len(key) >= 8 else ""
    return s


def allow_private_urls():
    """По умолчанию аудит не ходит на внутренние адреса (защита от SSRF). Для тестов: ALLOW_PRIVATE_URLS=1."""
    return os.getenv("ALLOW_PRIVATE_URLS", "0") == "1"
