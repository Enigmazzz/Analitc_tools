"""ИИ-агент: берёт факты (проверка сайта + статистика + фрагменты текста) и превращает их в понятные рекомендации.
Факты находят обычные проверки, а модель только расставляет приоритеты и объясняет. Ответ проверяется по схеме."""
import json
import re
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from ..db import AiReport, AuditPage, AuditRun, Finding
from .providers import LLMError

SYSTEM_PROMPT = """Ты — аналитик веб-сайтов. Тебе дают факты о сайте: результаты автоматической проверки (с кодами находок), статистику посещений и фрагменты текста страниц. Твоя задача: коротко и простым языком объяснить владельцу сайта, что не так и что делать.
Правила:
1. Опирайся только на данные из запроса. Если данных недостаточно, так и скажи, ничего не выдумывай.
2. Для каждой проблемы указывай коды находок (fact_ids), на которых она основана. Если проблема не подтверждена фактами, оставь fact_ids пустым.
3. Пиши без жаргона, предложениями до 25 слов.
4. Идеи для роста посещаемости и продаж — это гипотезы: объясняй, как их проверить.
5. По законодательству о персональных данных давай только общие ориентиры и не утверждай, что сайт соответствует или не соответствует закону.
6. Ответ — только один JSON-объект по схеме, без пояснений до и после и без блоков кода."""

SCHEMA_HINT = """Схема ответа (JSON):
{"site_type": {"label": "чем занимается сайт", "confidence": 0.0-1.0, "reason": "по каким признакам"},
 "summary": "2-3 предложения: общая картина",
 "problems": [{"title": "...", "why": "почему важно", "fix": "что сделать", "priority": "high|medium|low", "area": "security|privacy|seo|quality|bots|conversion", "fact_ids": ["код находки"]}],
 "grow_traffic": [{"title": "...", "text": "..."}],
 "reduce_bots": [{"title": "...", "text": "..."}],
 "improve_security": [{"title": "...", "text": "..."}],
 "business_ideas": [{"title": "...", "text": "гипотеза и как проверить"}],
 "disclaimer": "короткое предупреждение"}
Количество пунктов в каждом списке: от 3 до 6."""

DISCLAIMER = ("Это автоматический анализ: он находит признаки проблем и предлагает гипотезы. Он не заменяет юридическую оценку "
              "соответствия требованиям о персональных данных и не гарантирует рост продаж. Проверяйте изменения на практике.")


class Item(BaseModel):
    title: str = ""
    text: str = ""


class Problem(BaseModel):
    title: str = ""
    why: str = ""
    fix: str = ""
    priority: Literal["high", "medium", "low"] = "medium"
    area: str = ""
    fact_ids: list[str] = Field(default_factory=list)


class SiteType(BaseModel):
    label: str = ""
    confidence: float = 0.0
    reason: str = ""


class Report(BaseModel):
    site_type: SiteType = Field(default_factory=SiteType)
    summary: str = ""
    problems: list[Problem] = Field(default_factory=list)
    grow_traffic: list[Item] = Field(default_factory=list)
    reduce_bots: list[Item] = Field(default_factory=list)
    improve_security: list[Item] = Field(default_factory=list)
    business_ideas: list[Item] = Field(default_factory=list)
    disclaimer: str = ""


# ---------------------------------------------------------------- контекст
SEV_ORDER = {"high": 0, "medium": 1, "low": 2, "info": 3}


def build_context(db, site, run, overview):
    ctx = {"site": {"url": site.url if site else (run.url if run else ""), "name": site.name if site else ""}}
    if run:
        pages = list(db.scalars(select(AuditPage).where(AuditPage.run_id == run.id).order_by(AuditPage.id)))
        ok = [p for p in pages if p.status and p.status < 400]
        ctx["site"]["pages_checked"] = len(pages)
        ctx["site"]["text_samples"] = [{"url": p.url, "title": p.title or "", "text": (p.excerpt or "")[:700]}
                                       for p in ok[:4] if p.excerpt]
        finds = list(db.scalars(select(Finding).where(Finding.run_id == run.id)))
        finds.sort(key=lambda f: SEV_ORDER.get(f.severity, 9))
        items = []
        for i, f in enumerate(finds[:25]):
            d = {"id": f.code, "severity": f.severity, "category": f.category, "title": f.title,
                 "evidence": (f.evidence or "")[:160]}
            if i < 12:                                   # для самых важных добавляем пояснение и способ исправления
                d["why"], d["fix"] = f.detail[:220], f.fix[:220]
            items.append(d)
        ctx["audit"] = {"scores": run.scores or {}, "findings": items}
    if overview and not overview.get("empty"):
        c = overview["cards"]
        ctx["traffic"] = {
            "days": overview["days"], "sessions": c["all"]["sessions"], "humans": c["clean"]["sessions"],
            "bots_share_percent": c["bots_share"],
            "depth_all": c["all"]["depth"], "depth_humans": c["clean"]["depth"],
            "bounce_all": c["all"]["bounce"], "bounce_humans": c["clean"]["bounce"],
            "conversion_humans": c["clean"]["conversion"],
            "sources": overview["sources"], "devices": overview["devices"], "top_pages": overview["top_pages"],
            "funnel": overview["funnel"]}
    return ctx


def make_prompt(ctx):
    data = json.dumps(ctx, ensure_ascii=False)
    return f"{SCHEMA_HINT}\n\nДанные о сайте:\n<<<DATA\n{data}\nDATA>>>\n\nСформируй ответ."


# ---------------------------------------------------------------- разбор ответа
def _extract_json(text):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("в ответе нет JSON")
    return json.loads(text[a:b + 1])


def parse_report(text, known_ids):
    rep = Report.model_validate(_extract_json(text))
    out = rep.model_dump()
    for key in ("problems", "grow_traffic", "reduce_bots", "improve_security", "business_ideas"):
        out[key] = out[key][:8]
    for p in out["problems"]:
        ids = [i for i in p["fact_ids"] if i in known_ids]
        p["fact_ids"] = ids
        p["verified"] = bool(ids)              # без подтверждения фактами в панели помечается как предположение
    out["disclaimer"] = out["disclaimer"] or DISCLAIMER
    return out


def run_agent(db, provider, site, run, overview):
    ctx = build_context(db, site, run, overview)
    known = {f["id"] for f in ctx.get("audit", {}).get("findings", [])}
    prompt = make_prompt(ctx)
    try:
        text = provider.complete(SYSTEM_PROMPT, prompt)
        try:
            content = parse_report(text, known)
        except (ValueError, KeyError) as first:
            text2 = provider.complete(SYSTEM_PROMPT, prompt + "\n\nПредыдущий ответ нельзя разобрать. Верни только корректный JSON по схеме.")
            try:
                content = parse_report(text2, known)
            except (ValueError, KeyError):
                raise LLMError("Модель ответила не в том формате. Попробуйте запустить анализ ещё раз.")
        ok, err = True, None
    except LLMError as e:
        content, ok, err = None, False, str(e)
    row = AiReport(site_id=site.id if site else None, run_id=run.id if run else None, provider=provider.name,
                   model=getattr(provider, "model", ""), ok=ok, content=content, error=err)
    db.add(row); db.commit()
    return row


# ---------------------------------------------------------------- демо-режим (правила вместо модели)
TYPES = [
    ("Продажа шин и шиномонтаж", r"шин|шиномонтаж|колёс|колес|диск"),
    ("Автосервис", r"автосервис|ремонт авто|сто\b|техобслуживан"),
    ("Медицинские услуги", r"клиник|врач|стоматолог|медицин|приём"),
    ("Кафе, рестораны и доставка еды", r"пицц|суши|ресторан|кафе|доставк[аи] еды|меню"),
    ("Интернет-магазин", r"корзин|каталог|интернет-магазин|в корзину"),
    ("Юридические услуги", r"юрист|адвокат|юридическ"),
    ("Обучение и курсы", r"курс|обучени|школ|репетитор"),
    ("Красота и услуги", r"салон|маникюр|парикмахер|барбер"),
]
IDEAS = {
    "Продажа шин и шиномонтаж": [
        ("Покажите цену «под ключ»", "Гипотеза: клиенты чаще звонят, если сразу видят итог: шины + монтаж + балансировка. Проверка: сравните число заявок до и после изменения за 2–4 недели."),
        ("Подбор шин по автомобилю", "Гипотеза: простой подбор по марке и размеру убирает главный страх выбора. Проверка: доля посетителей, дошедших до заявки."),
        ("Онлайн-запись на шиномонтаж", "Гипотеза: запись в два клика даёт больше заявок, чем звонок. Проверка: число записей с сайта в неделю."),
        ("Напоминания о смене резины", "Гипотеза: напоминание в начале сезона возвращает старых клиентов. Проверка: доля повторных обращений."),
        ("Фото работ и отзывы", "Гипотеза: реальные фото и отзывы повышают доверие к незнакомой мастерской. Проверка: конверсия на страницах с отзывами."),
    ],
    "default": [
        ("Кнопка связи на каждой странице", "Гипотеза: постоянно видимая кнопка звонка или записи увеличивает число заявок. Проверка: доля сессий с целью."),
        ("Цены и примеры работ", "Гипотеза: открытые цены уменьшают число пустых звонков и ускоряют решение. Проверка: время до заявки."),
        ("Отзывы клиентов", "Гипотеза: отзывы повышают доверие. Проверка: конверсия до и после добавления."),
        ("Короткая форма заявки", "Гипотеза: чем меньше полей, тем чаще её заполняют. Проверка: доля отправленных форм."),
    ],
}


def mock_report(ctx):
    audit = ctx.get("audit", {})
    finds = audit.get("findings", [])
    tr = ctx.get("traffic")
    text = " ".join([ctx.get("site", {}).get("name", "")] + [s["title"] + " " + s["text"] for s in ctx.get("site", {}).get("text_samples", [])]).lower()
    label, hits = "Сайт-визитка компании", []
    for name, rx in TYPES:
        found = re.findall(rx, text)
        if len(found) > len(hits):
            label, hits = name, found
    conf = round(min(0.9, 0.35 + 0.1 * len(hits)), 2) if hits else 0.3
    reason = ("Встречаются слова: " + ", ".join(sorted(set(hits))[:5])) if hits else "Недостаточно текста для уверенного вывода."
    total = (audit.get("scores") or {}).get("total")
    parts = []
    if total is not None:
        parts.append(f"Сайт проверен: оценка {total} из 100, найдено замечаний: {len(finds)}.")
    if tr:
        parts.append(f"За {tr['days']} дн. зафиксировано {tr['sessions']} визитов, из них {tr['bots_share_percent']}% похожи на ботов.")
    if not parts:
        parts.append("Данных пока мало: запустите проверку сайта и подключите счётчик посещений.")
    problems = []
    for f in finds:
        if f["severity"] in ("high", "medium") and len(problems) < 6:
            problems.append({"title": f["title"], "why": f.get("why") or "Влияет на безопасность, доверие посетителей или позиции в поиске.",
                             "fix": f.get("fix") or "Подробная рекомендация есть в карточке находки на странице «Проверка сайта».",
                             "priority": f["severity"], "area": f["category"], "fact_ids": [f["id"]]})
    grow = [{"title": "Описания страниц для поиска", "text": "Добавьте уникальные заголовки и описания на каждую страницу: это первое, что видит человек в выдаче."},
            {"title": "Отдельная страница под каждую услугу", "text": "Люди ищут конкретное («замена шин R16»), а не общее. Одна услуга на страницу."},
            {"title": "Яндекс.Вебмастер и карточка организации", "text": "Подтвердите сайт в Яндекс.Вебмастере и заполните карточку компании в картах: для местного бизнеса это основной источник звонков."}]
    if tr and tr["sources"]:
        top = tr["sources"][0]
        grow.append({"title": "Основной источник посетителей", "text": f"Сейчас больше всего людей приходит из источника «{top['name']}». Усиливайте его и проверьте остальные."})
    n = tr["bots_share_percent"] if tr else None
    bots = [{"title": "Скрытое поле-ловушка в форме", "text": "Добавьте в форму поле, невидимое для людей. Если оно заполнено, это робот, заявку можно отбросить."},
            {"title": "Ограничение частоты запросов", "text": "Настройте на сервере лимит запросов с одного адреса в минуту."},
            {"title": "Проверка для людей на форме заявки", "text": "Подключите российскую капчу или простой тест на подтверждение, не раздражая обычных посетителей."},
            {"title": "Не считайте ботов в отчётах", "text": ("Сейчас около %s%% визитов выглядят как боты, поэтому смотрите на показатели «без ботов»." % n) if n is not None else "Смотрите на показатели «без ботов»: так цифры честнее."}]
    sec = [{"title": f["title"], "text": f.get("fix") or "См. рекомендацию в карточке находки."} for f in finds if f["category"] == "security"][:4]
    if not sec:
        sec = [{"title": "Обновляйте программы и пароли", "text": "Регулярно обновляйте систему сайта и используйте уникальные пароли с двухфакторной защитой."}]
    return {"site_type": {"label": label, "confidence": conf, "reason": reason}, "summary": " ".join(parts),
            "problems": problems, "grow_traffic": grow[:6], "reduce_bots": bots, "improve_security": sec,
            "business_ideas": [{"title": t, "text": x} for t, x in IDEAS.get(label, IDEAS["default"])],
            "disclaimer": DISCLAIMER}
