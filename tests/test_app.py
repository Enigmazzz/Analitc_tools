import io
import time

import pytest
from openpyxl import load_workbook


def test_health(client):
    assert client.get("/health").json()["ok"] is True


def test_demo_overview(client):
    r = client.post("/api/demo/seed").json()
    assert r["sessions"] > 300
    ov = client.get("/api/overview", params={"site_id": "demo", "days": 30}).json()
    assert not ov["empty"]
    c = ov["cards"]
    assert 5 <= c["bots_share"] <= 30
    assert c["clean"]["depth"] < c["all"]["depth"]          # боты завышают глубину просмотра
    assert sum(ov["kinds"].values()) == c["all"]["sessions"]
    assert ov["series"]["labels"] and ov["sources"] and ov["funnel"][0]["count"] > 0


def test_collect_requires_known_site(client):
    ev = {"site_id": "nope", "visitor_id": "v", "session_id": "s", "type": "pageview", "url": "https://x/"}
    assert client.post("/collect", json=ev).status_code == 404
    s = client.post("/api/sites", json={"name": "Моя визитка", "url": "https://example.ru"}).json()
    ev["site_id"] = s["id"]
    assert client.post("/collect", json=ev).status_code == 204
    sn = client.get(f"/api/sites/{s['id']}/snippet").json()
    assert s["id"] in sn["snippet"] and "tracker.js" in sn["snippet"]


def _audit(client, url, site_id=None, pages=20):
    r = client.post("/api/audits", json={"url": url, "site_id": site_id, "max_pages": pages})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    for _ in range(100):
        a = client.get(f"/api/audits/{rid}").json()
        if a["status"] != "running":
            return a
        time.sleep(0.3)
    raise AssertionError("аудит не завершился")


def test_audit_finds_planted_problems(client, testsite):
    s = client.post("/api/sites", json={"name": "Шинный центр", "url": testsite}).json()
    a = _audit(client, testsite, s["id"])
    assert a["status"] == "done", a
    codes = {f["code"] for f in a["findings"]}
    for c in ("priv.policy", "priv.consent", "priv.form_get", "priv.foreign_tracking", "priv.foreign_assets",
              "seo.description", "seo.viewport", "q.broken", "ai.js_only", "sec.https"):
        assert c in codes, c
    assert a["scores"]["total"] < 80 and a["pages_done"] >= 5


def test_ssrf_protection(client, monkeypatch):
    monkeypatch.setenv("ALLOW_PRIVATE_URLS", "0")
    for url in ("http://127.0.0.1:8080", "http://localhost/", "http://169.254.169.254/latest/meta-data"):
        r = client.post("/api/audits", json={"url": url})
        assert r.status_code == 400, url


def test_ai_demo_mode(client):
    site = [s for s in client.get("/api/sites").json() if s["name"] == "Шинный центр"][0]
    r = client.post("/api/ai/analyze", json={"site_id": site["id"], "days": 30}).json()
    assert r["ok"] and r["provider"] == "demo"
    c = r["content"]
    assert "шин" in c["site_type"]["label"].lower()
    assert c["problems"] and all(p["verified"] for p in c["problems"])
    assert c["business_ideas"] and c["disclaimer"]


def test_ai_gigachat_protocol(client, fake_giga):
    site = [s for s in client.get("/api/sites").json() if s["name"] == "Шинный центр"][0]
    client.post("/api/settings", json={"provider": "gigachat", "gigachat_credentials": "KEY123456", "verify_ssl": False})
    assert client.get("/api/settings").json()["has_credentials"] is True
    assert "KEY123456" not in client.get("/api/settings").text            # ключ не отдаётся наружу
    assert client.post("/api/ai/ping").json()["ok"] is True
    # нормальный ответ
    fake_giga.update(mode="ok", calls=0)
    r = client.post("/api/ai/analyze", json={"site_id": site["id"]}).json()
    assert r["ok"] and r["provider"] == "gigachat"
    # модель сначала отвечает мусором, агент делает повторный запрос
    fake_giga.update(mode="garbage", calls=0)
    r = client.post("/api/ai/analyze", json={"site_id": site["id"]}).json()
    assert r["ok"] and fake_giga["calls"] == 2
    # ответ в блоке кода
    fake_giga.update(mode="fenced", calls=0)
    assert client.post("/api/ai/analyze", json={"site_id": site["id"]}).json()["ok"]
    # закончились токены
    fake_giga.update(mode="quota", calls=0)
    r = client.post("/api/ai/analyze", json={"site_id": site["id"]}).json()
    assert r["ok"] is False and "токен" in r["error"]
    # неверный ключ
    client.post("/api/settings", json={"gigachat_credentials": "BADKEY"})
    ping = client.post("/api/ai/ping").json()
    assert ping["ok"] is False and "ключ" in ping["message"].lower()
    client.post("/api/settings", json={"provider": "demo"})


def test_export_xlsx(client):
    site = [s for s in client.get("/api/sites").json() if s["name"] == "Шинный центр"][0]
    client.post("/api/demo/seed")
    r = client.get("/api/export.xlsx", params={"site_id": "demo", "days": 30})
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    wb = load_workbook(io.BytesIO(r.content))
    for name in ("Сводка", "По дням", "Источники", "Визиты"):
        assert name in wb.sheetnames
    r2 = client.get("/api/export.xlsx", params={"site_id": site["id"], "days": 30})
    wb2 = load_workbook(io.BytesIO(r2.content))
    assert "Проверка сайта" in wb2.sheetnames and "Рекомендации ИИ" in wb2.sheetnames
    assert wb2["Проверка сайта"].max_row > 5


def test_retrain(client):
    assert client.post("/api/model/retrain", params={"site_id": "demo"}).status_code == 200
    ov = client.get("/api/overview", params={"site_id": "demo", "days": 30}).json()
    assert not ov["empty"]
    assert client.get("/api/model/info").json()["trained_on"] == "site data"


def test_benchmark_endpoint(client):
    r = client.post("/api/benchmark/score", json={"features": [1, 2, 3, 1.0, 0.0, 1.0]})
    assert r.status_code == 200 and "score" in r.json() and r.json()["scorer"] == "local"
