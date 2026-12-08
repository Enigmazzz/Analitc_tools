"""Выгрузка отчёта в Excel."""
import io
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

SEV = {"high": "Высокая", "medium": "Средняя", "low": "Низкая", "info": "Информация"}
CAT = {"security": "Безопасность", "privacy": "Персональные данные", "seo": "Поиск и содержание",
       "quality": "Качество", "ai": "Видимость для ИИ"}
KIND = {"human": "Человек", "bot_ua": "Бот по User-Agent", "anomaly": "Аномальное поведение"}
HEAD_FILL = PatternFill("solid", fgColor="4F46E5")


def _sheet(wb, title, header, rows, widths=None):
    ws = wb.create_sheet(title)
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEAD_FILL
        c.alignment = Alignment(vertical="center", wrap_text=True)
    for r in rows:
        ws.append(r)
    ws.freeze_panes = "A2"
    for i in range(1, len(header) + 1):
        w = (widths or {}).get(i)
        if not w:
            longest = max([len(str(header[i - 1]))] + [len(str(r[i - 1])) for r in rows[:200] if i - 1 < len(r)] or [10])
            w = min(60, max(12, longest + 2))
        ws.column_dimensions[get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(vertical="top", wrap_text=True)
    return ws


def build_xlsx(site_name, days, ov, sessions, findings, scores, ai):
    wb = Workbook()
    ws = wb.active
    ws.title = "Сводка"
    c = ov["cards"]
    rows = [["Сайт", site_name], ["Период, дней", days], ["Сформировано", datetime.now().strftime("%d.%m.%Y %H:%M")],
            ["Модуль выявления ботов", "встроенный (вариант А)" if ov.get("scorer") == "local" else "отдельный сервис (вариант Б)"], [],
            ["Показатель", "Все визиты", "Без ботов"],
            ["Визиты", c["all"]["sessions"], c["clean"]["sessions"]],
            ["Посетители", c["all"]["visitors"], c["clean"]["visitors"]],
            ["Просмотры страниц", c["all"]["pageviews"], c["clean"]["pageviews"]],
            ["Глубина просмотра (страниц за визит)", c["all"]["depth"], c["clean"]["depth"]],
            ["Среднее время визита, сек", c["all"]["duration"], c["clean"]["duration"]],
            ["Показатель отказов, %", c["all"]["bounce"], c["clean"]["bounce"]],
            ["Конверсия, %", c["all"]["conversion"], c["clean"]["conversion"]],
            [], ["Доля ботов, %", c["bots_share"]]]
    if scores:
        rows += [[], ["Оценки проверки сайта (из 100)", ""],
                 ["Безопасность", scores.get("security")], ["Персональные данные", scores.get("privacy")],
                 ["Поиск и содержание", scores.get("seo")], ["Качество", scores.get("quality")],
                 ["Видимость для ИИ", scores.get("ai")], ["Итого", scores.get("total")]]
    for r in rows:
        ws.append(r)
    ws.column_dimensions["A"].width = 44
    ws.column_dimensions["B"].width = 22
    ws.column_dimensions["C"].width = 16
    for r in (1, 6):
        for cell in ws[r]:
            cell.font = Font(bold=True)
    for cell in ws[6]:
        cell.font = Font(bold=True, color="FFFFFF"); cell.fill = HEAD_FILL

    s = ov["series"]
    _sheet(wb, "По дням", ["Дата", "Люди (визитов)", "Боты (визитов)", "Просмотры страниц"],
           [[d, h, b, p] for d, h, b, p in zip(s["labels"], s["human"], s["bot"], s["pageviews"])])
    _sheet(wb, "Источники", ["Источник", "Визитов (без ботов)"], [[x["name"], x["count"]] for x in ov["sources"]])
    _sheet(wb, "Устройства", ["Устройство", "Визитов"], [[x["name"], x["count"]] for x in ov["devices"]])
    _sheet(wb, "Страницы", ["Страница", "Визитов (без ботов)"], [[x["page"], x["count"]] for x in ov["top_pages"]])
    _sheet(wb, "Воронка", ["Шаг", "Визитов"], [[x["step"], x["count"]] for x in ov["funnel"]])
    srows = []
    for sid, x in sorted(sessions.items(), key=lambda kv: -kv[1]["start"])[:5000]:
        srows.append([sid[:10], datetime.fromtimestamp(x["start"]).strftime("%d.%m.%Y %H:%M"), x["pv"], x["events"],
                      round(x["duration"], 1), KIND.get(x.get("kind"), ""), x.get("score"), x["entry"]])
    _sheet(wb, "Визиты", ["Визит", "Начало", "Просмотров", "Событий", "Длительность, с", "Тип", "Оценка аномальности", "Страница входа"], srows)
    if findings:
        _sheet(wb, "Проверка сайта", ["Важность", "Раздел", "Что не так", "Почему это важно", "Подробности", "Как исправить"],
               [[SEV.get(f.severity, f.severity), CAT.get(f.category, f.category), f.title, f.detail, f.evidence or "", f.fix] for f in findings],
               widths={1: 12, 2: 22, 3: 42, 4: 55, 5: 45, 6: 60})
    if ai and ai.get("content"):
        a = ai["content"]
        rows = [["Тип сайта", a["site_type"]["label"], f"уверенность {a['site_type']['confidence']}"], ["Кратко", a["summary"], ""]]
        for p in a["problems"]:
            rows.append(["Проблема", p["title"], f"{p['why']} → {p['fix']} ({'подтверждено' if p.get('verified') else 'предположение ИИ'})"])
        for key, name in (("grow_traffic", "Как привлечь посетителей"), ("reduce_bots", "Как сократить ботов"),
                          ("improve_security", "Безопасность"), ("business_ideas", "Идеи для бизнеса (гипотезы)")):
            for it in a[key]:
                rows.append([name, it["title"], it["text"]])
        rows.append(["Важно", a["disclaimer"], ""])
        _sheet(wb, "Рекомендации ИИ", ["Раздел", "Пункт", "Пояснение"], rows, widths={1: 30, 2: 50, 3: 90})
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
