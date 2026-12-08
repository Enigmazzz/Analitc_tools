"""Генераторы синтетического трафика: живые посетители и боты двух типов.
Используются для демо-данных и для первоначального обучения модели аномалий."""
import random

HUMAN_UA = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_5) AppleWebKit/605.1.15 Safari/605.1.15",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36",
]
BOT_UA = ["python-requests/2.31", "curl/8.4.0", "Mozilla/5.0 (compatible; SomeCrawler/1.0; +http://example.org/bot)"]
PAGES = ["/", "/uslugi", "/ceny", "/o-nas", "/kontakty", "/portfolio", "/blog", "/zapis"]
REFERRERS = [None, None, None, "https://yandex.ru/", "https://yandex.ru/", "https://www.google.com/",
             "https://vk.com/", "https://t.me/", "https://partner-site.ru/blog"]


def human(rng):
    if rng.random() < 0.22:                     # зашёл, посмотрел одну страницу и ушёл (отказ)
        return rng.choice(HUMAN_UA), [(0.0, "pageview", rng.choice(PAGES))]
    t, ev, page = 0.0, [], "/"
    for _ in range(rng.choice([1, 1, 2, 2, 3, 4, 5, 6])):
        ev.append((t, "pageview", page))
        for _ in range(rng.choice([0, 0, 1, 2, 3])):
            t += rng.uniform(2, 25); ev.append((t, "click", page))
        for _ in range(rng.choice([0, 1, 2, 3])):
            t += rng.uniform(3, 30); ev.append((t, "scroll", page))
        t += rng.lognormvariate(3.0, 0.8)
        page = rng.choice(PAGES)
    if rng.random() < 0.08:
        ev.append((t, "goal", page))
    return rng.choice(HUMAN_UA), ev


def bot_simple(rng):
    t, ev = 0.0, []
    step = rng.uniform(0.3, 1.5)
    for i in range(rng.randint(10, 50)):
        ev.append((t, "pageview", rng.choice(PAGES))); t += step * rng.uniform(0.95, 1.05)
    return rng.choice(BOT_UA), ev


def bot_stealth(rng):
    t, ev = 0.0, []
    step = rng.uniform(2.5, 4.0)
    for i in range(rng.randint(8, 25)):
        ev.append((t, "pageview", rng.choice(PAGES))); t += step * rng.uniform(0.9, 1.1)
    return rng.choice(HUMAN_UA), ev


def training_set(seed=7, humans=700, bots=90):
    """Возвращает (список событий-сессий, метки: 1 = бот)."""
    rng = random.Random(seed)
    data, labels = [], []
    for _ in range(humans):
        data.append(human(rng)[1]); labels.append(0)
    for i in range(bots):
        data.append((bot_simple if i % 3 else bot_stealth)(rng)[1]); labels.append(1)
    return data, labels
