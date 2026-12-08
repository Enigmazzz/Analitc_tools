"""Поставщики языковых моделей. Рабочий: GigaChat (российский API). Демо-режим работает без ключа и без интернета."""
import json
import os
import re
import time
import uuid

import httpx


class LLMError(Exception):
    """Ошибка обращения к модели, текст понятен пользователю."""


class GigaChatProvider:
    name = "gigachat"

    def __init__(self, settings):
        self.cred = settings.get("gigachat_credentials", "")
        self.scope = settings.get("gigachat_scope", "GIGACHAT_API_PERS")
        self.model = settings.get("gigachat_model", "GigaChat-2-Pro")
        self.auth_url = os.getenv("GIGACHAT_AUTH_URL", "https://ngw.devices.sberbank.ru:9443/api/v2/oauth")
        self.api_url = os.getenv("GIGACHAT_API_URL", "https://gigachat.devices.sberbank.ru/api/v1").rstrip("/")
        if not settings.get("verify_ssl", True):
            self.verify = False
        elif settings.get("ca_bundle"):
            self.verify = settings["ca_bundle"]
        else:
            self.verify = True
        self._token, self._exp = None, 0.0

    def _explain(self, e):
        text = str(e)
        if "CERTIFICATE_VERIFY_FAILED" in text or "certificate" in text.lower():
            return ("Не удалось проверить сертификат сервера GigaChat. Установите корневые сертификаты НУЦ Минцифры "
                    "и укажите путь к файлу .pem в настройках (поле «Файл сертификатов»). Для быстрой проверки можно "
                    "временно отключить проверку сертификата, но так делать небезопасно.")
        if isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout)):
            return "Нет соединения с GigaChat. Проверьте интернет и доступность сервиса."
        if isinstance(e, httpx.ReadTimeout):
            return "GigaChat слишком долго отвечает. Попробуйте ещё раз."
        return f"Ошибка обращения к GigaChat: {type(e).__name__}"

    def _get_token(self):
        if not self.cred:
            raise LLMError("Не указан ключ авторизации GigaChat. Вставьте его на странице «Настройки».")
        if self._token and time.time() < self._exp - 60:
            return self._token
        try:
            r = httpx.post(self.auth_url, data={"scope": self.scope}, timeout=20, verify=self.verify, headers={
                "Authorization": "Basic " + self.cred, "RqUID": str(uuid.uuid4()),
                "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
        except httpx.HTTPError as e:
            raise LLMError(self._explain(e))
        if r.status_code in (400, 401, 403):
            raise LLMError("GigaChat не принял ключ авторизации. Проверьте ключ и тип доступа (для физлиц GIGACHAT_API_PERS).")
        if r.status_code >= 400:
            raise LLMError(f"GigaChat вернул ошибку авторизации ({r.status_code}).")
        data = r.json()
        self._token = data["access_token"]
        self._exp = data.get("expires_at", 0) / 1000.0 if data.get("expires_at", 0) > 1e11 else time.time() + 1500
        return self._token

    def complete(self, system, user, temperature=0.1, max_tokens=3500):
        token = self._get_token()
        body = {"model": self.model, "temperature": temperature, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        try:
            r = httpx.post(self.api_url + "/chat/completions", json=body, timeout=120, verify=self.verify,
                           headers={"Authorization": "Bearer " + token, "Accept": "application/json"})
        except httpx.HTTPError as e:
            raise LLMError(self._explain(e))
        if r.status_code == 402:
            raise LLMError("На счёте GigaChat закончились токены.")
        if r.status_code == 429:
            raise LLMError("Слишком много запросов к GigaChat. Подождите минуту: на бесплатном тарифе запросы идут в один поток.")
        if r.status_code >= 400:
            raise LLMError(f"GigaChat вернул ошибку ({r.status_code}): {r.text[:200]}")
        try:
            return r.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError):
            raise LLMError("GigaChat вернул ответ в неожиданном формате.")


class MockProvider:
    """Демо-режим: правила вместо модели. Нужен, чтобы продукт работал без ключа и чтобы тесты не ходили в сеть."""
    name = "demo"
    model = "rules"

    def complete(self, system, user, **kw):
        from .agent import mock_report            # локальный импорт, чтобы избежать цикла
        m = re.search(r"<<<DATA\n(.*?)\nDATA>>>", user, re.S)
        ctx = json.loads(m.group(1)) if m else {}
        return json.dumps(mock_report(ctx), ensure_ascii=False)


def get_provider(settings):
    if settings.get("provider") == "gigachat":
        return GigaChatProvider(settings)
    return MockProvider()
