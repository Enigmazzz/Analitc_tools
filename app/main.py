"""SitePulse: коллектор событий, аналитика, аудит сайта, ИИ-рекомендации, выгрузка в Excel."""
import hashlib
import os
import re
import time
from contextlib import asynccontextmanager
from typing import Literal, Optional
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from . import analytics, demo, model
from .ai.agent import run_agent
from .ai.providers import LLMError, get_provider
from .audit.fetch import UnsafeUrl
from .audit.runner import normalize_url, start_audit
from .config import ROOT, load_settings, public_settings, save_settings
from .db import AiReport, AuditRun, Event, Finding, SessionLocal, SessionScore, Site, AuditPage, init_db
from .export import build_xlsx
from .scorer import get_scorer

IP_SALT = os.getenv("IP_SALT", "change-me")
STRICT_ORIGIN = os.getenv("STRICT_ORIGIN", "0") == "1"
scorer = get_scorer()
STATIC = ROOT / "static"


@asynccontextmanager
async def lifespan(app):
    init_db()
    model.ensure_model()
    yield


app = FastAPI(title="SitePulse", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")
app.mount("/tracker", StaticFiles(directory=str(ROOT / "tracker")), name="tracker")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def site_or_404(db, site_id):
    s = db.get(Site, site_id)
    if not s:
        raise HTTPException(404, "Сайт не найден")
    return s


def host_of(url):
    return (urlparse(url).hostname or "").lower().replace("www.", "")


# ------------------------------------------------------------------ сбор событий
class EventIn(BaseModel):
    site_id: str = Field(min_length=1, max_length=64)
    visitor_id: str = Field(min_length=1, max_length=64)
    session_id: str = Field(min_length=1, max_length=64)
    type: Literal["pageview", "click", "scroll", "goal"]
    url: str = Field(max_length=2000)
    referrer: Optional[str] = Field(default=None, max_length=2000)
    ts: Optional[float] = None


@app.post("/collect", status_code=204)
def collect(ev: EventIn, request: Request, db=Depends(get_db)):
    site = db.get(Site, ev.site_id)
    if not site:
        raise HTTPException(404, "Неизвестный site_id: сначала добавьте сайт")
    if STRICT_ORIGIN and site.url:
        origin = host_of(request.headers.get("origin", "") or request.headers.get("referer", ""))
        if origin and origin not in (host_of(site.url), "localhost", "127.0.0.1"):
            raise HTTPException(403, "Источник запроса не совпадает с адресом сайта")
    ip = request.client.host if request.client else ""
    db.add(Event(ts=ev.ts if ev.ts else time.time(), site_id=ev.site_id, visitor_id=ev.visitor_id,
                 session_id=ev.session_id, type=ev.type, url=ev.url, referrer=ev.referrer,
                 ua=request.headers.get("user-agent", "")[:300],
                 ip_hash=hashlib.sha256((IP_SALT + ip).encode()).hexdigest()[:16]))
    db.commit()


# ------------------------------------------------------------------ сайты
class SiteIn(BaseModel):
    name: str = Field(default="", max_length=200)
    url: str = Field(default="", max_length=500)


def _slug(text):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:40] or "site"


@app.get("/api/sites")
def list_sites(db=Depends(get_db)):
    return [{"id": s.id, "name": s.name, "url": s.url} for s in db.scalars(select(Site).order_by(Site.created_at))]


@app.post("/api/sites")
def add_site(data: SiteIn, db=Depends(get_db)):
    if not data.url and not data.name:
        raise HTTPException(400, "Укажите название или адрес сайта")
    url = normalize_url(data.url) if data.url else ""
    name = data.name.strip() or host_of(url)
    base = _slug(host_of(url) or name)
    sid, i = base, 1
    while db.get(Site, sid):
        i += 1; sid = f"{base}-{i}"
    db.add(Site(id=sid, name=name, url=url)); db.commit()
    return {"id": sid, "name": name, "url": url}


@app.delete("/api/sites/{site_id}")
def delete_site(site_id: str, db=Depends(get_db)):
    s = site_or_404(db, site_id)
    sids = [r[0] for r in db.execute(select(Event.session_id).where(Event.site_id == site_id).distinct())]
    if sids:
        db.execute(delete(SessionScore).where(SessionScore.session_id.in_(sids)))
    db.execute(delete(Event).where(Event.site_id == site_id))
    db.delete(s); db.commit()
    return {"deleted": site_id}


@app.get("/api/sites/{site_id}/snippet")
def snippet(site_id: str, request: Request, db=Depends(get_db)):
    site_or_404(db, site_id)
    base = os.getenv("PUBLIC_URL", str(request.base_url)).rstrip("/")
    code = (f'<script src="{base}/tracker/tracker.js" data-site="{site_id}" '
            f'data-endpoint="{base}/collect" defer></script>')
    return {"snippet": code, "base": base,
            "local_only": host_of(base) in ("localhost", "127.0.0.1")}


@app.post("/api/demo/seed")
def seed(db=Depends(get_db)):
    return demo.seed_demo(db)


# ------------------------------------------------------------------ аналитика
def _own_host(site):
    return host_of(site.url) if site.url else ""


@app.get("/api/overview")
def api_overview(site_id: str, days: int = 30, db=Depends(get_db)):
    site = site_or_404(db, site_id)
    ov, _ = analytics.overview(db, site_id, max(1, min(days, 365)), scorer, _own_host(site))
    return ov


@app.get("/api/sessions")
def api_sessions(site_id: str, days: int = 30, kind: str = "all", limit: int = 100, db=Depends(get_db)):
    site = site_or_404(db, site_id)
    _, sessions = analytics.overview(db, site_id, max(1, min(days, 365)), scorer, _own_host(site))
    rows = []
    for sid, s in sessions.items():
        if kind != "all" and s["kind"] != kind:
            continue
        rows.append({"session_id": sid, "start": s["start"], "pageviews": s["pv"], "events": s["events"],
                     "duration_s": round(s["duration"], 1), "kind": s["kind"], "score": s["score"],
                     "entry": s["entry"], "source": analytics.classify_source(s["referrer"], _own_host(site)),
                     "device": analytics.device_of(s["ua"])})
    rows.sort(key=lambda r: (-(r["score"] or 0)) if kind != "all" else -r["start"])
    return rows[:max(1, min(limit, 1000))]


@app.get("/api/model/info")
def model_info():
    return {**model.info(), "scorer": scorer.name}


@app.post("/api/model/retrain")
def model_retrain(site_id: str, db=Depends(get_db)):
    site_or_404(db, site_id)
    sessions = analytics.load_sessions(db, site_id, time.time() - 90 * 86400)
    if len(sessions) < 50:
        raise HTTPException(400, "Для дообучения нужно не меньше 50 визитов этого сайта")
    res = model.retrain([s["vector"] for s in sessions.values()])
    db.execute(delete(SessionScore)); db.commit()
    return res


# ------------------------------------------------------------------ аудит сайта
class AuditIn(BaseModel):
    url: str
    site_id: Optional[str] = None
    max_pages: int = 25


def _run_json(db, run):
    finds = list(db.scalars(select(Finding).where(Finding.run_id == run.id)))
    order = {"high": 0, "medium": 1, "low": 2, "info": 3}
    finds.sort(key=lambda f: (order.get(f.severity, 9), f.category))
    pages = list(db.scalars(select(AuditPage).where(AuditPage.run_id == run.id).order_by(AuditPage.id)))
    return {"id": run.id, "url": run.url, "site_id": run.site_id, "status": run.status, "error": run.error,
            "pages_done": run.pages_done, "pages_max": run.pages_max, "scores": run.scores,
            "started_at": run.started_at, "finished_at": run.finished_at,
            "findings": [{"code": f.code, "category": f.category, "severity": f.severity, "title": f.title,
                          "detail": f.detail, "evidence": f.evidence, "fix": f.fix} for f in finds],
            "pages": [{"url": p.url, "status": p.status, "title": p.title, "load_ms": p.load_ms, "text_len": p.text_len,
                       "forms": p.forms} for p in pages]}


@app.post("/api/audits")
def create_audit(data: AuditIn, db=Depends(get_db)):
    try:
        run = start_audit(db, data.url, data.site_id, data.max_pages)
    except UnsafeUrl as e:
        raise HTTPException(400, str(e))
    return {"id": run.id}


@app.get("/api/audits/{run_id}")
def get_audit(run_id: str, db=Depends(get_db)):
    run = db.get(AuditRun, run_id)
    if not run:
        raise HTTPException(404, "Проверка не найдена")
    return _run_json(db, run)


@app.get("/api/sites/{site_id}/audit/latest")
def latest_audit(site_id: str, db=Depends(get_db)):
    site_or_404(db, site_id)
    run = db.scalars(select(AuditRun).where(AuditRun.site_id == site_id).order_by(AuditRun.started_at.desc())).first()
    return _run_json(db, run) if run else None


# ------------------------------------------------------------------ замер вариантов встраивания
class VectorIn(BaseModel):
    features: list[float]


@app.post("/api/benchmark/score")
def benchmark_score(v: VectorIn):
    """Оценка готового вектора признаков без базы данных: нужна для чистого замера вариантов А и Б (tools/loadtest.py)."""
    try:
        return {**scorer.score_many([v.features])[0], "scorer": scorer.name}
    except Exception:
        raise HTTPException(503, "Модуль обнаружения аномалий недоступен")


# ------------------------------------------------------------------ ИИ-агент
class AnalyzeIn(BaseModel):
    site_id: str
    days: int = 30


def _report_json(r):
    return None if not r else {"id": r.id, "created_at": r.created_at, "provider": r.provider, "model": r.model,
                               "ok": r.ok, "content": r.content, "error": r.error, "run_id": r.run_id}


@app.post("/api/ai/analyze")
def ai_analyze(data: AnalyzeIn, db=Depends(get_db)):
    site = site_or_404(db, data.site_id)
    run = db.scalars(select(AuditRun).where(AuditRun.site_id == site.id, AuditRun.status == "done")
                     .order_by(AuditRun.started_at.desc())).first()
    ov, _ = analytics.overview(db, site.id, max(1, min(data.days, 365)), scorer, _own_host(site))
    if not run and ov.get("empty"):
        raise HTTPException(400, "Нет данных: сначала запустите проверку сайта или подключите счётчик посещений")
    row = run_agent(db, get_provider(load_settings()), site, run, ov)
    return _report_json(row)


@app.get("/api/ai/latest")
def ai_latest(site_id: str, db=Depends(get_db)):
    r = db.scalars(select(AiReport).where(AiReport.site_id == site_id).order_by(AiReport.created_at.desc())).first()
    return _report_json(r)


@app.post("/api/ai/ping")
def ai_ping():
    prov = get_provider(load_settings())
    if prov.name == "demo":
        return {"ok": True, "message": "Включён демо-режим: ИИ не используется, рекомендации строятся по правилам."}
    try:
        text = prov.complete("Отвечай одним словом.", "Ответь одним словом: ОК", max_tokens=20)
    except LLMError as e:
        return {"ok": False, "message": str(e)}
    return {"ok": True, "message": f"GigaChat отвечает ({prov.model}): {text.strip()[:40]}"}


# ------------------------------------------------------------------ настройки
class SettingsIn(BaseModel):
    provider: Optional[Literal["demo", "gigachat"]] = None
    gigachat_credentials: Optional[str] = None
    gigachat_scope: Optional[str] = None
    gigachat_model: Optional[str] = None
    verify_ssl: Optional[bool] = None
    ca_bundle: Optional[str] = None


@app.get("/api/settings")
def get_settings():
    return public_settings()


@app.post("/api/settings")
def set_settings(data: SettingsIn):
    save_settings(data.model_dump(exclude_none=True))
    return public_settings()


# ------------------------------------------------------------------ выгрузка
@app.get("/api/export.xlsx")
def export_xlsx(site_id: str, days: int = 30, db=Depends(get_db)):
    site = site_or_404(db, site_id)
    ov, sessions = analytics.overview(db, site_id, max(1, min(days, 365)), scorer, _own_host(site))
    run = db.scalars(select(AuditRun).where(AuditRun.site_id == site_id, AuditRun.status == "done")
                     .order_by(AuditRun.started_at.desc())).first()
    finds = list(db.scalars(select(Finding).where(Finding.run_id == run.id))) if run else []
    ai = db.scalars(select(AiReport).where(AiReport.site_id == site_id, AiReport.ok == True)  # noqa: E712
                    .order_by(AiReport.created_at.desc())).first()
    buf = build_xlsx(site.name, days, ov, sessions, finds, run.scores if run else None, _report_json(ai))
    fname = f"sitepulse-{site_id}-{time.strftime('%Y%m%d')}.xlsx"
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{fname}"'})


# ------------------------------------------------------------------ страницы
@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/demo")
def demo_page():
    return FileResponse(STATIC / "demo.html")


@app.get("/health")
def health():
    return {"ok": True, "scorer": scorer.name}
