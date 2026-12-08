"""Проверки сайта. Каждая находка: что не так, почему это важно и как исправить, простыми словами.
Проверки пассивные: сайт запрашивается так же, как это делает обычный посетитель или поисковый робот."""
import re
from collections import Counter, defaultdict
from urllib.parse import urlparse

from .known import lookup

POLICY_RE = re.compile(r"политик|конфиденц|персональн|privacy|policy", re.I)
CONSENT_RE = re.compile(r"соглас", re.I)
COOKIE_RE = re.compile(r"cookie|куки|cookies", re.I)
REQUISITES_RE = re.compile(r"\bИНН\b|\bОГРН|\bООО\b|\bИП\b|\bАО\b|\bГБУ|юридическ", re.I)
PD_NAME_RE = re.compile(r"name|fio|phone|tel|mail|имя|фио|телефон|почт|surname|фамил", re.I)
SEV_WEIGHT = {"high": 30, "medium": 12, "low": 5, "info": 0}
CATS = ["security", "privacy", "seo", "quality", "ai"]


def F(code, cat, sev, title, detail, fix, evidence=None):
    return {"code": code, "category": cat, "severity": sev, "title": title, "detail": detail,
            "fix": fix, "evidence": evidence}


def _short(items, n=5):
    items = list(items)
    return "; ".join(items[:n]) + (f" … и ещё {len(items) - n}" if len(items) > n else "")


def _host(u):
    return (urlparse(u).hostname or "").lower()


def _same_site(h, base):
    return h.replace("www.", "") == base.replace("www.", "")


def collects_pd(form):
    for t, name in form.inputs:
        if t in ("email", "tel") or PD_NAME_RE.search(name or ""):
            return True
    return False


def run_checks(ctx):
    pages = [p for p in ctx["pages"] if p.status and p.status < 400]
    home = ctx["home"]
    base = ctx["host"]
    https = ctx["is_https"]
    out = []

    # ---------- безопасность ----------
    if not https:
        out.append(F("sec.https", "security", "high", "Сайт открывается без шифрования (HTTP)",
                     "Данные между посетителем и сайтом передаются открыто: их можно перехватить, а браузеры помечают такой сайт как «небезопасный».",
                     "Подключите бесплатный сертификат (например, Let's Encrypt) и включите HTTPS на хостинге."))
    elif ctx.get("http_redirect") == "no":
        out.append(F("sec.http_redirect", "security", "medium", "Адрес с http не перенаправляет на https",
                     "Часть посетителей может попасть на незащищённую версию сайта.",
                     "Настройте постоянное перенаправление (301) с http на https."))
    if ctx.get("tls_error"):
        out.append(F("sec.tls", "security", "high", "Проблема с сертификатом HTTPS", ctx["tls_error"],
                     "Перевыпустите сертификат и проверьте цепочку сертификатов на сервере."))
    elif ctx.get("tls_days") is not None and ctx["tls_days"] < 30:
        sev = "high" if ctx["tls_days"] < 14 else "medium"
        out.append(F("sec.tls_expiry", "security", sev, f"Сертификат HTTPS скоро закончится (осталось дней: {ctx['tls_days']})",
                     "После окончания срока браузеры начнут показывать посетителям предупреждение.",
                     "Продлите сертификат и включите автоматическое продление."))
    h = {k.lower(): v for k, v in (home.headers or {}).items()}
    if https and "strict-transport-security" not in h:
        out.append(F("sec.hsts", "security", "medium", "Не включён HSTS",
                     "Браузер не запоминает, что сайт нужно открывать только по HTTPS.",
                     "Добавьте заголовок Strict-Transport-Security с max-age не меньше полугода."))
    if "content-security-policy" not in h:
        out.append(F("sec.csp", "security", "low", "Нет политики безопасности содержимого (CSP)",
                     "Она ограничивает, какие скрипты может запускать страница, и сильно затрудняет внедрение вредоносного кода.",
                     "Добавьте заголовок Content-Security-Policy, начав с режима отчётов."))
    if "x-frame-options" not in h and "frame-ancestors" not in h.get("content-security-policy", ""):
        out.append(F("sec.frame", "security", "low", "Сайт можно встроить в чужую страницу",
                     "Это позволяет мошенникам подсунуть посетителю поддельную обёртку вашего сайта (кликджекинг).",
                     "Добавьте заголовок X-Frame-Options: SAMEORIGIN."))
    if h.get("x-content-type-options", "").lower() != "nosniff":
        out.append(F("sec.nosniff", "security", "low", "Не запрещено «угадывание» типа файлов",
                     "Браузер может принять загруженный файл не за тот тип и выполнить его.",
                     "Добавьте заголовок X-Content-Type-Options: nosniff."))
    if "referrer-policy" not in h:
        out.append(F("sec.referrer", "security", "low", "Не задана политика передачи адреса-источника",
                     "Адреса ваших страниц могут уходить сторонним сайтам вместе с параметрами.",
                     "Добавьте заголовок Referrer-Policy: strict-origin-when-cross-origin."))
    leak = [v for k, v in h.items() if k in ("server", "x-powered-by") and re.search(r"\d", v)]
    if leak:
        out.append(F("sec.version_leak", "security", "low", "Сервер сообщает версии программ", f"Видно: {_short(leak)}. Так проще подобрать известную уязвимость.",
                     "Скройте версии в настройках веб-сервера (server_tokens off, expose_php off и т. п.).", _short(leak)))
    bad_cookies = []
    for p in ctx["pages"]:
        for c in p.set_cookies:
            name = c.split("=", 1)[0].strip()
            low = c.lower()
            miss = [f for f, ok in (("Secure", "secure" in low or not https), ("HttpOnly", "httponly" in low),
                                    ("SameSite", "samesite" in low)) if not ok]
            if miss:
                bad_cookies.append(f"{name} (нет {', '.join(miss)})")
    if bad_cookies:
        out.append(F("sec.cookies", "security", "medium", "У cookie нет защитных флагов",
                     "Без флагов Secure, HttpOnly и SameSite cookie проще украсть или подделать запрос от имени посетителя.",
                     "Задайте флаги Secure, HttpOnly и SameSite=Lax при установке cookie.", _short(dict.fromkeys(bad_cookies))))
    if https:
        mixed = []
        for p in pages:
            for r in p.resources + p.scripts + p.iframes:
                if r.startswith("http://"):
                    mixed.append(f"{p.url} → {r}")
        if mixed:
            out.append(F("sec.mixed", "security", "high", "На защищённой странице есть незащищённые ресурсы",
                         "Браузер блокирует такие файлы или показывает предупреждение, а их можно подменить по дороге.",
                         "Замените в коде адреса http:// на https:// или загрузите файлы на свой сервер.", _short(mixed, 3)))

    # ---------- персональные данные (152-ФЗ, общий уровень) ----------
    pd_forms = [(p, f) for p in pages for f in p.forms if collects_pd(f)]
    all_links = [(href, text) for p in pages for href, text in p.links]
    has_policy = any(POLICY_RE.search(href + " " + text) for href, text in all_links)
    hosts = Counter()
    for p in pages:
        for u in p.scripts + p.resources + p.iframes:
            hh = _host(u)
            if hh and not _same_site(hh, base):
                hosts[hh] += 1
    services = {}
    for hh in hosts:
        info = lookup(hh)
        if info:
            services[info[0]] = info
    foreign_tr = [n for n, (_, kind, jur) in services.items() if jur == "за рубежом" and kind in ("аналитика", "реклама")]
    foreign_other = [n for n, (_, kind, jur) in services.items() if jur == "за рубежом" and kind not in ("аналитика", "реклама")]
    analytics_any = [n for n, (_, kind, jur) in services.items() if kind in ("аналитика", "реклама")]

    if pd_forms:
        if not has_policy:
            out.append(F("priv.policy", "privacy", "high", "Не найдена политика обработки персональных данных",
                         "Сайт собирает имя, телефон или почту, но ссылки на политику обработки персональных данных не видно. Это один из первых пунктов, на который смотрят при проверке.",
                         "Опубликуйте политику и поставьте ссылку на неё в подвале сайта и рядом с каждой формой."))
        no_consent = [f"{p.url} (форма: {_short(sorted({n for _, n in f.inputs if n}), 3)})" for p, f in pd_forms
                      if not (CONSENT_RE.search(f.text) and (f.has_checkbox or POLICY_RE.search(f.text)))]
        if no_consent:
            out.append(F("priv.consent", "privacy", "high", "Форма собирает данные без явного согласия",
                         "Рядом с формой нет понятной фразы о согласии на обработку данных (лучше с галочкой и ссылкой на политику).",
                         "Добавьте у кнопки отправки текст «Отправляя форму, я соглашаюсь с обработкой персональных данных» со ссылкой на политику и отдельную галочку.",
                         _short(no_consent, 3)))
        get_forms = [p.url for p, f in pd_forms if f.method == "get"]
        if get_forms:
            out.append(F("priv.form_get", "privacy", "medium", "Данные формы передаются в адресе страницы",
                         "При отправке методом GET имя и телефон попадают в адрес, а значит, в историю браузера, журналы сервера и счётчики.",
                         "Переведите отправку формы на метод POST.", _short(get_forms)))
        http_forms = [f"{p.url} → {f.action}" for p, f in pd_forms if f.action.startswith("http://")]
        if http_forms and https:
            out.append(F("priv.form_http", "privacy", "high", "Форма отправляет данные по незащищённому каналу",
                         "Данные посетителя уходят открытым текстом.", "Укажите в action адрес с https://.", _short(http_forms)))
        if not any(REQUISITES_RE.search(p.text) for p in pages):
            out.append(F("priv.operator", "privacy", "low", "Не видно сведений об операторе данных",
                         "Посетитель должен понимать, кто именно собирает его данные (название, ИНН/ОГРН, контакты).",
                         "Добавьте в подвал или на страницу контактов реквизиты организации или ИП."))
    elif not has_policy and (analytics_any or any(p.set_cookies for p in pages)):
        out.append(F("priv.policy_light", "privacy", "medium", "Нет страницы о конфиденциальности",
                     "Сайт использует счётчики или cookie, но объяснения для посетителей нет.",
                     "Добавьте короткую страницу «Политика конфиденциальности» и ссылку на неё в подвале."))
    if foreign_tr:
        out.append(F("priv.foreign_tracking", "privacy", "medium", "Данные посетителей уходят иностранным сервисам аналитики",
                     "Данные о посетителях передаются за рубеж, а для российских посетителей это требует отдельных оснований и осторожности.",
                     "Рассмотрите российские решения для аналитики или собственный сервер аналитики. Сервисы: " + ", ".join(foreign_tr) + ".",
                     ", ".join(foreign_tr)))
    if foreign_other:
        out.append(F("priv.foreign_assets", "privacy", "low", "Часть файлов подгружается с иностранных серверов",
                     "При каждом заходе IP-адрес посетителя получают сторонние сервисы (шрифты, CDN, видео).",
                     "Загрузите шрифты и библиотеки на свой сервер. Сервисы: " + ", ".join(foreign_other) + ".", ", ".join(foreign_other)))
    if (analytics_any or any(p.set_cookies for p in pages)) and not COOKIE_RE.search(home.text):
        out.append(F("priv.cookie_notice", "privacy", "medium", "Нет уведомления об использовании cookie и счётчиков",
                     "Сайт устанавливает cookie или подключает счётчики, но посетителя об этом не предупреждают.",
                     "Добавьте компактный баннер с описанием и ссылкой на политику."))

    # ---------- поиск и содержание ----------
    if home.noindex:
        out.append(F("seo.noindex", "seo", "high", "Главная страница закрыта от поисковиков",
                     "В коде страницы стоит запрет индексации, поэтому сайт не попадёт в поиск.", "Уберите noindex из мета-тега robots."))
    no_title = [p.url for p in pages if not p.title]
    bad_len = [p.url for p in pages if p.title and (len(p.title) < 10 or len(p.title) > 70)]
    if no_title:
        out.append(F("seo.title", "seo", "high", "У страниц нет заголовка (title)", "Заголовок виден в поиске и во вкладке браузера, без него страницу сложно найти.",
                     "Добавьте уникальный заголовок длиной 30–65 символов на каждую страницу.", _short(no_title)))
    if bad_len:
        out.append(F("seo.title_len", "seo", "low", "Заголовки слишком короткие или длинные", "Поисковики обрезают длинные заголовки, а короткие не объясняют, о чём страница.",
                     "Держите заголовки в пределах 30–65 символов.", _short(bad_len)))
    titles = Counter(p.title for p in pages if p.title)
    dup = [t for t, c in titles.items() if c > 1]
    if dup:
        out.append(F("seo.dup_title", "seo", "medium", "Одинаковые заголовки у разных страниц", "Поисковики плохо различают такие страницы.",
                     "Сделайте заголовок у каждой страницы уникальным.", _short(dup, 3)))
    no_desc = [p.url for p in pages if not p.description]
    if no_desc:
        out.append(F("seo.description", "seo", "medium", "Нет описания страниц (meta description)", "Описание показывается под ссылкой в поиске и влияет на то, нажмут ли на неё.",
                     "Добавьте на каждую страницу описание в 1–2 предложения (70–160 символов).", _short(no_desc)))
    no_h1 = [p.url for p in pages if p.h1 == 0]
    if no_h1:
        out.append(F("seo.h1", "seo", "low", "На страницах нет главного заголовка (h1)", "Он помогает посетителям и поисковикам быстро понять тему страницы.",
                     "Добавьте один заголовок h1 на каждую страницу.", _short(no_h1)))
    noalt = sum(p.imgs_noalt for p in pages)
    if noalt:
        out.append(F("seo.alt", "seo", "low", f"У изображений нет описания (картинок: {noalt})", "Без него изображения не видят поисковики, незрячие пользователи и ИИ-помощники.",
                     "Добавьте атрибут alt с короткой подписью к каждой значимой картинке.", f"{noalt} изображений без alt"))
    if not home.viewport:
        out.append(F("seo.viewport", "seo", "medium", "Сайт не настроен под телефоны", "Без тега viewport страница на телефоне показывается мелко, а поисковики понижают такие сайты.",
                     'Добавьте в head: <meta name="viewport" content="width=device-width, initial-scale=1">.'))
    if not home.lang:
        out.append(F("seo.lang", "seo", "low", "Не указан язык страницы", "Браузеры и ИИ хуже определяют язык, а программы чтения экрана читают текст с неправильным произношением.",
                     'Добавьте в тег html атрибут lang="ru".'))
    if ctx.get("robots_text") is None:
        out.append(F("seo.robots", "seo", "low", "Нет файла robots.txt", "Это файл с правилами для поисковых роботов.", "Создайте robots.txt и укажите в нём адрес карты сайта."))
    if not ctx.get("sitemap_ok"):
        out.append(F("seo.sitemap", "seo", "low", "Нет карты сайта (sitemap.xml)", "Она помогает поисковикам быстрее находить все страницы.", "Создайте sitemap.xml и сообщите о нём в Яндекс.Вебмастере."))
    if not home.jsonld:
        out.append(F("seo.jsonld", "seo", "low", "Нет микроразметки (schema.org)", "Она помогает поисковикам и ИИ-ассистентам правильно понять, что за организация и какие у неё услуги.",
                     "Добавьте разметку JSON-LD (Organization или LocalBusiness) с названием, адресом и телефоном."))

    # ---------- качество ----------
    broken = [f"{p.url} ({p.status})" for p in ctx["pages"] if p.status and p.status >= 400]
    if broken:
        sev = "high" if any(p.status and p.status >= 500 for p in ctx["pages"]) else "medium"
        out.append(F("q.broken", "quality", sev, "Есть страницы с ошибками или битые ссылки", "Посетители упираются в страницу «не найдено», а поисковики снижают оценку сайта.",
                     "Исправьте ссылки или настройте перенаправление на актуальные страницы.", _short(broken)))
    errs = [f"{p.url} ({p.error})" for p in ctx["pages"] if p.error]
    if errs:
        out.append(F("q.errors", "quality", "medium", "Часть страниц не удалось загрузить", "Сайт не ответил вовремя или оборвал соединение.",
                     "Проверьте нагрузку на сервер и настройки хостинга.", _short(errs)))
    ext = ctx.get("external_broken") or []
    if ext:
        out.append(F("q.broken_external", "quality", "low", "Есть ссылки на внешние сайты, которые не открываются", "Такие ссылки портят впечатление и снижают доверие.",
                     "Удалите их или замените актуальными.", _short([f"{u} ({s})" for u, s in ext])))
    slow = [f"{p.url} ({p.load_ms / 1000:.1f} с)" for p in pages if p.load_ms > 2500]
    if slow:
        out.append(F("q.slow", "quality", "medium", "Некоторые страницы загружаются медленно", "Посетители уходят, если страница грузится дольше нескольких секунд.",
                     "Сожмите изображения, включите кэширование и сжатие (gzip или br), проверьте скорость ответа сервера.", _short(slow)))
    heavy = [f"{p.url} ({p.size // 1024} КБ)" for p in pages if p.size > 1_500_000]
    if heavy:
        out.append(F("q.heavy", "quality", "low", "Очень тяжёлые страницы", "Тяжёлые страницы медленно открываются на мобильном интернете.", "Уменьшите размер изображений и скриптов.", _short(heavy)))

    # ---------- видимость для ИИ ----------
    js_only = [p.url for p in pages if (p.scripts or p.inline_scripts) and len(p.text) < 250]
    if js_only:
        out.append(F("ai.js_only", "ai", "medium", "Содержимое страниц, вероятно, подгружается скриптами", "ИИ-краулеры обычно не выполняют JavaScript, поэтому такой текст для них не существует.",
                     "Выводите важный текст прямо в HTML-коде страницы (серверный рендеринг).", _short(js_only)))
    thin = [p.url for p in pages if not (p.scripts or p.inline_scripts) and 0 < len(p.text) < 200 and p.url != home.url]
    if thin:
        out.append(F("ai.thin", "ai", "low", "На некоторых страницах очень мало текста", "ИИ и поисковикам нечего процитировать.", "Добавьте описание услуг, цены, ответы на частые вопросы.", _short(thin)))
    return out


def scores(findings):
    res = {}
    for c in CATS:
        penalty = sum(SEV_WEIGHT[f["severity"]] for f in findings if f["category"] == c)
        res[c] = max(0, 100 - penalty)
    res["total"] = round(sum(res[c] for c in CATS) / len(CATS))
    return res
