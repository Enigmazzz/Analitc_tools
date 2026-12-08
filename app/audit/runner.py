"""Запуск аудита: обход страниц, проверки, сохранение результата. Работает в фоне, прогресс виден в панели."""
import re
import socket
import ssl
import threading
import time
import uuid
from collections import deque
from urllib import robotparser
from urllib.parse import urldefrag, urljoin, urlparse

import httpx

from ..db import AuditPage, AuditRun, Finding, SessionLocal
from .checks import run_checks, scores
from .fetch import USER_AGENT, UnsafeUrl, assert_public_url, make_client, safe_get
from .parse import PageInfo, parse_html

SKIP = ("mailto:", "tel:", "javascript:", "data:", "#")
ASSET_RE = re.compile(r"\.(jpg|jpeg|png|gif|svg|webp|ico|css|js|pdf|zip|rar|doc|docx|xls|xlsx|mp4|mp3|woff2?|ttf)(\?|$)", re.I)


def normalize_url(url):
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    u = urlparse(urldefrag(url)[0])
    return u._replace(path=u.path or "/").geturl()


def _norm(u):
    p = urlparse(urldefrag(u)[0])
    path = p.path or "/"
    if path != "/":
        path = path.rstrip("/")
    return p._replace(path=path).geturl()


def tls_info(host, port=443):
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((host, port), timeout=6) as s:
            with ctx.wrap_socket(s, server_hostname=host) as ss:
                cert = ss.getpeercert()
        return int((ssl.cert_time_to_seconds(cert["notAfter"]) - time.time()) / 86400), None
    except ssl.SSLCertVerificationError as e:
        return None, "Сертификат не прошёл проверку: " + str(getattr(e, "verify_message", e))
    except Exception:
        return None, None


def crawl_site(start, max_pages, delay, progress=None):
    client = make_client()
    start = normalize_url(start)
    host = urlparse(start).hostname.lower()
    ctx = {"pages": [], "host": host, "base_url": start, "robots_text": None, "sitemap_ok": False,
           "http_redirect": "unknown", "tls_days": None, "tls_error": None, "external_broken": []}
    # robots.txt
    rp = robotparser.RobotFileParser()
    try:
        r, _, _, _ = safe_get(client, urljoin(start, "/robots.txt"))
        if r.status_code == 200 and "html" not in r.headers.get("content-type", ""):
            ctx["robots_text"] = r.text
            rp.parse(r.text.splitlines())
        else:
            rp.parse([])
    except UnsafeUrl:
        raise
    except Exception:
        rp.parse([])
    queue, seen = deque([(start, 0)]), {_norm(start)}
    external = []
    while queue and len(ctx["pages"]) < max_pages:
        url, depth = queue.popleft()
        if not rp.can_fetch(USER_AGENT, url):
            continue
        pg = PageInfo(url=url, depth=depth)
        try:
            r, final, hops, ms = safe_get(client, url)
            pg.status, pg.final_url, pg.redirects, pg.load_ms, pg.size = r.status_code, final, hops, ms, len(r.content)
            pg.headers = dict(r.headers)
            pg.set_cookies = r.headers.get_list("set-cookie")
            if "text/html" in r.headers.get("content-type", "") and r.status_code < 400:
                parsed = parse_html(r.text, final)
                for k in ("title", "description", "lang", "viewport", "canonical", "noindex", "h1", "imgs", "imgs_noalt",
                          "jsonld", "links", "scripts", "inline_scripts", "resources", "iframes", "forms", "text"):
                    setattr(pg, k, getattr(parsed, k))
        except UnsafeUrl:
            if depth == 0:
                raise
            pg.error = "адрес запрещён к проверке"
        except httpx.HTTPError as e:
            pg.error = type(e).__name__
        ctx["pages"].append(pg)
        for href, _ in pg.links:
            if href.startswith(SKIP) or ASSET_RE.search(href):
                continue
            n = _norm(href)
            hh = (urlparse(n).hostname or "").lower()
            if urlparse(n).scheme not in ("http", "https"):
                continue
            if hh.replace("www.", "") == host.replace("www.", ""):
                if n not in seen and depth < 4:
                    seen.add(n); queue.append((n, depth + 1))
            elif n not in external and len(external) < 12:
                external.append(n)
        if progress:
            progress(len(ctx["pages"]), pg)
        time.sleep(delay)
    ctx["home"] = ctx["pages"][0] if ctx["pages"] else PageInfo(url=start)
    ctx["is_https"] = urlparse(ctx["home"].final_url or start).scheme == "https"
    # карта сайта
    try:
        r, _, _, _ = safe_get(client, urljoin(start, "/sitemap.xml"))
        ctx["sitemap_ok"] = r.status_code == 200 and ("<urlset" in r.text or "<sitemapindex" in r.text)
    except Exception:
        pass
    # сертификат и перенаправление с http
    if ctx["is_https"]:
        ctx["tls_days"], ctx["tls_error"] = tls_info(host)
        try:
            assert_public_url("http://" + host + "/")
            r = client.get("http://" + host + "/")
            loc = r.headers.get("location", "")
            ctx["http_redirect"] = "ok" if r.status_code in (301, 302, 307, 308) and loc.startswith("https://") else "no"
        except Exception:
            pass
    # внешние ссылки (лёгкая проверка)
    for u in external:
        try:
            assert_public_url(u)
            r = client.head(u, timeout=5)
            if r.status_code in (404, 410) or r.status_code >= 500:
                ctx["external_broken"].append((u, r.status_code))
        except UnsafeUrl:
            continue
        except httpx.HTTPError:
            ctx["external_broken"].append((u, "нет ответа"))
    client.close()
    return ctx


def execute(run_id, url, max_pages, delay):
    with SessionLocal() as db:
        run = db.get(AuditRun, run_id)
        try:
            def progress(n, pg):
                run.pages_done = n
                db.add(AuditPage(run_id=run_id, url=pg.url, depth=pg.depth, status=pg.status, title=pg.title[:300],
                                 load_ms=pg.load_ms, size=pg.size, text_len=len(pg.text), forms=len(pg.forms),
                                 excerpt=pg.text[:1200]))
                db.commit()
            ctx = crawl_site(url, max_pages, delay, progress)
            findings = run_checks(ctx)
            for f in findings:
                db.add(Finding(run_id=run_id, **f))
            run.scores = scores(findings)
            run.status, run.finished_at = "done", time.time()
        except UnsafeUrl as e:
            run.status, run.error, run.finished_at = "error", str(e), time.time()
        except Exception as e:           # noqa: BLE001
            run.status, run.error, run.finished_at = "error", f"Не удалось выполнить проверку: {type(e).__name__}: {e}", time.time()
        db.commit()


def start_audit(db, url, site_id=None, max_pages=25, delay=0.3):
    url = normalize_url(url)
    assert_public_url(url)                      # быстрый отказ для недопустимых адресов
    max_pages = max(1, min(int(max_pages), 100))
    run = AuditRun(id=uuid.uuid4().hex[:12], site_id=site_id, url=url, pages_max=max_pages)
    db.add(run); db.commit()
    threading.Thread(target=execute, args=(run.id, url, max_pages, delay), daemon=True).start()
    return run
