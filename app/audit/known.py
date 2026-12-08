"""Известные сторонние сервисы: что это и где обычно обрабатываются данные посетителей.
Список ориентировочный: это подсказка для проверки, а не юридический вывод."""
# домен (суффикс) -> (название, тип, юрисдикция)
KNOWN = {
    "mc.yandex.ru": ("Яндекс.Метрика", "аналитика", "РФ"),
    "mc.yandex.com": ("Яндекс.Метрика", "аналитика", "РФ"),
    "yandex.ru": ("Сервисы Яндекса", "сервис", "РФ"),
    "ya.ru": ("Сервисы Яндекса", "сервис", "РФ"),
    "vk.com": ("ВКонтакте", "соцсеть/виджет", "РФ"),
    "top-fwz1.mail.ru": ("Рейтинг Mail.ru", "аналитика", "РФ"),
    "mail.ru": ("Mail.ru / VK", "сервис", "РФ"),
    "google-analytics.com": ("Google Analytics", "аналитика", "за рубежом"),
    "googletagmanager.com": ("Google Tag Manager", "аналитика", "за рубежом"),
    "doubleclick.net": ("Google Реклама", "реклама", "за рубежом"),
    "fonts.googleapis.com": ("Google Fonts", "шрифты", "за рубежом"),
    "fonts.gstatic.com": ("Google Fonts", "шрифты", "за рубежом"),
    "google.com": ("Сервисы Google (карты, reCAPTCHA)", "сервис", "за рубежом"),
    "gstatic.com": ("Google (статика)", "сервис", "за рубежом"),
    "youtube.com": ("YouTube", "видео", "за рубежом"),
    "youtube-nocookie.com": ("YouTube", "видео", "за рубежом"),
    "facebook.net": ("Meta (Facebook Pixel)", "реклама", "за рубежом"),
    "facebook.com": ("Meta (Facebook)", "соцсеть/виджет", "за рубежом"),
    "cdnjs.cloudflare.com": ("Cloudflare CDN", "CDN", "за рубежом"),
    "cdn.jsdelivr.net": ("jsDelivr CDN", "CDN", "за рубежом"),
    "unpkg.com": ("unpkg CDN", "CDN", "за рубежом"),
    "code.jquery.com": ("jQuery CDN", "CDN", "за рубежом"),
    "maxcdn.bootstrapcdn.com": ("Bootstrap CDN", "CDN", "за рубежом"),
    "stackpath.bootstrapcdn.com": ("Bootstrap CDN", "CDN", "за рубежом"),
    "use.fontawesome.com": ("Font Awesome CDN", "шрифты", "за рубежом"),
    "cdn.tailwindcss.com": ("Tailwind CDN", "CDN", "за рубежом"),
}


def lookup(host):
    host = host.lower()
    for dom, info in KNOWN.items():
        if host == dom or host.endswith("." + dom):
            return info
    return None
