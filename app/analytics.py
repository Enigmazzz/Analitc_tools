"""Аналитика посещений: сессии, оценка ботов, сводка для панели."""
import re
import time
from collections import Counter, defaultdict
from datetime import datetime
from urllib.parse import urlparse

from sqlalchemy import select

from .db import Event, SessionScore
from .features import session_features

BOT_UA_RE = re.compile(r"bot|crawler|spider|slurp|curl|wget|python-requests|httpx|scrapy|headless|phantom|"
                       r"selenium|playwright|go-http-client|libwww|okhttp/\d|axios", re.I)
MOBILE_RE = re.compile(r"Mobile|Android|iPhone|iPad", re.I)
SEARCH = ("yandex.", "google.", "bing.", "duckduckgo.", "mail.ru", "rambler.")
SOCIAL = ("vk.com", "t.me", "telegram", "facebook.", "instagram.", "ok.ru", "youtube.", "dzen.")


def classify_source(ref, own_host=""):
    if not ref:
        return "Прямые заходы"
    host = urlparse(ref).netloc.lower().replace("www.", "")
    if not host or (own_host and host == own_host):
        return "Прямые заходы"
    if any(s in host for s in SEARCH):
        return "Поиск"
    if any(s in host for s in SOCIAL):
        return "Соцсети"
    return "Другие сайты"


def device_of(ua):
    ua = ua or ""
    if BOT_UA_RE.search(ua):
        return "Боты по User-Agent"
    return "Телефон" if MOBILE_RE.search(ua) else "Компьютер"


def path_of(url):
    p = urlparse(url)
    return (p.path or "/") + (("?" + p.query[:40]) if p.query and False else "")


def load_sessions(db, site_id, since_ts):
    q = (select(Event.session_id, Event.visitor_id, Event.ts, Event.type, Event.url, Event.referrer, Event.ua)
         .where(Event.site_id == site_id, Event.ts >= since_ts).order_by(Event.session_id, Event.ts))
    groups = defaultdict(list)
    for sid, vid, ts, typ, url, ref, ua in db.execute(q):
        groups[sid].append((ts, typ, url, ref, ua, vid))
    out = {}
    for sid, rows in groups.items():
        f = session_features([(r[0], r[1], r[2]) for r in rows])
        first = rows[0]
        pv_ref = next((r[3] for r in rows if r[1] == "pageview"), first[3])
        f.update({"session_id": sid, "visitor_id": first[5], "start": first[0], "end": rows[-1][0],
                  "ua": first[4] or "", "referrer": pv_ref, "entry": path_of(first[2]),
                  "pages": [path_of(r[2]) for r in rows if r[1] == "pageview"]})
        out[sid] = f
    return out


def ensure_scored(db, sessions, scorer):
    """Оценивает сессии, у которых ещё нет оценки (автоматически, без кнопок)."""
    if not sessions:
        return {}
    have = {r.session_id: r for r in db.scalars(select(SessionScore).where(SessionScore.session_id.in_(list(sessions))))} \
        if len(sessions) < 900 else {r.session_id: r for r in db.scalars(select(SessionScore))}
    todo = [sid for sid in sessions if sid not in have]
    if todo:
        t0 = time.perf_counter()
        res = scorer.score_many([sessions[s]["vector"] for s in todo])
        ms = (time.perf_counter() - t0) * 1000 / max(len(todo), 1)
        for sid, r in zip(todo, res):
            row = SessionScore(session_id=sid, score=r["score"], is_anomaly=r["is_anomaly"],
                               scorer=scorer.name, latency_ms=ms, scored_at=time.time())
            db.merge(row); have[sid] = row
        db.commit()
    return have


def classify(sessions, scores):
    """У каждой сессии: kind = human | bot_ua | anomaly."""
    for sid, s in sessions.items():
        sc = scores.get(sid)
        s["score"] = round(sc.score, 3) if sc else None
        if BOT_UA_RE.search(s["ua"]):
            s["kind"] = "bot_ua"
        elif sc and sc.is_anomaly:
            s["kind"] = "anomaly"
        else:
            s["kind"] = "human"
    return sessions


def _avg(xs):
    return round(sum(xs) / len(xs), 2) if xs else 0


def metrics(sess):
    S = len(sess)
    if not S:
        return {"sessions": 0, "pageviews": 0, "depth": 0, "duration": 0, "bounce": 0, "conversion": 0, "visitors": 0}
    bounces = sum(1 for s in sess if s["pv"] == 1 and s["interactions"] == 0)
    conv = sum(1 for s in sess if s["goals"] > 0)
    return {"sessions": S, "visitors": len({s["visitor_id"] for s in sess}),
            "pageviews": sum(s["pv"] for s in sess),
            "depth": _avg([s["pv"] for s in sess]), "duration": round(_avg([s["duration"] for s in sess]), 1),
            "bounce": round(bounces / S * 100, 1), "conversion": round(conv / S * 100, 1)}


def overview(db, site_id, days, scorer, own_host=""):
    since = time.time() - days * 86400
    sessions = load_sessions(db, site_id, since)
    scores = ensure_scored(db, sessions, scorer)
    classify(sessions, scores)
    allv = list(sessions.values())
    humans = [s for s in allv if s["kind"] == "human"]
    kinds = Counter(s["kind"] for s in allv)

    daily = defaultdict(lambda: {"human": 0, "bot": 0, "pv": 0})
    for s in allv:
        d = datetime.fromtimestamp(s["start"]).strftime("%Y-%m-%d")
        daily[d]["human" if s["kind"] == "human" else "bot"] += 1
        daily[d]["pv"] += s["pv"]
    day_keys = sorted(daily)
    series = {"labels": day_keys, "human": [daily[d]["human"] for d in day_keys],
              "bot": [daily[d]["bot"] for d in day_keys], "pageviews": [daily[d]["pv"] for d in day_keys]}

    sources = Counter(classify_source(s["referrer"], own_host) for s in humans)
    devices = Counter(device_of(s["ua"]) for s in allv)
    top_pages = Counter(p for s in humans for p in set(s["pages"]))
    entries = Counter(s["entry"] for s in humans)

    n = len(humans)
    engaged = sum(1 for s in humans if s["pv"] >= 2)
    goals = sum(1 for s in humans if s["goals"] > 0)
    funnel = [{"step": "Зашли на сайт", "count": n}, {"step": "Посмотрели 2+ страницы", "count": engaged},
              {"step": "Выполнили цель", "count": goals}]

    a, h = metrics(allv), metrics(humans)
    bots_total = kinds["bot_ua"] + kinds["anomaly"]
    return {
        "days": days, "scorer": scorer.name, "empty": not allv,
        "cards": {"all": a, "clean": h, "bots_share": round(bots_total / len(allv) * 100, 1) if allv else 0,
                  "bots_total": bots_total},
        "kinds": {"Люди": kinds["human"], "Боты по User-Agent": kinds["bot_ua"], "Аномальное поведение": kinds["anomaly"]},
        "series": series,
        "sources": [{"name": k, "count": v} for k, v in sources.most_common()],
        "devices": [{"name": k, "count": v} for k, v in devices.most_common()],
        "top_pages": [{"page": k, "count": v} for k, v in top_pages.most_common(8)],
        "entries": [{"page": k, "count": v} for k, v in entries.most_common(5)],
        "funnel": funnel,
    }, sessions
