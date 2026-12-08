"""Безопасная загрузка страниц: защита от обращения к внутренним адресам (SSRF), лимиты, ручные редиректы."""
import ipaddress
import socket
import time
from urllib.parse import urljoin, urlparse

import httpx

from ..config import allow_private_urls

USER_AGENT = "SitePulseAudit/1.0 (site audit by owner)"
MAX_BYTES = 2_000_000


class UnsafeUrl(Exception):
    pass


def assert_public_url(url):
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise UnsafeUrl("Адрес должен начинаться с http:// или https://")
    if allow_private_urls():
        return
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise UnsafeUrl("Не удалось найти сайт по этому адресу")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            raise UnsafeUrl("Адрес ведёт во внутреннюю сеть: проверка таких адресов запрещена")


def make_client():
    return httpx.Client(headers={"User-Agent": USER_AGENT, "Accept-Language": "ru,en;q=0.8"},
                        timeout=10.0, follow_redirects=False)


def safe_get(client, url, max_redirects=5):
    """Возвращает (ответ, итоговый_адрес, число_редиректов, миллисекунды). Каждый редирект проверяется."""
    t0 = time.perf_counter()
    cur, hops = url, 0
    while True:
        assert_public_url(cur)
        with client.stream("GET", cur) as r:
            if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location") and hops < max_redirects:
                cur = urljoin(cur, r.headers["location"]); hops += 1
                continue
            body = b""
            for chunk in r.iter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    break
            ms = int((time.perf_counter() - t0) * 1000)
            r._content = body
            return r, cur, hops, ms
