"""Разбор HTML: заголовок, описание, ссылки, формы, скрипты, текст."""
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin


@dataclass
class FormInfo:
    action: str = ""
    method: str = "get"
    inputs: list = field(default_factory=list)       # (type, name)
    has_checkbox: bool = False
    text: str = ""


@dataclass
class PageInfo:
    url: str = ""
    final_url: str = ""
    status: int | None = None
    error: str = ""
    load_ms: int = 0
    size: int = 0
    redirects: int = 0
    headers: dict = field(default_factory=dict)
    set_cookies: list = field(default_factory=list)
    depth: int = 0
    title: str = ""
    description: str = ""
    lang: str = ""
    viewport: bool = False
    canonical: str = ""
    noindex: bool = False
    h1: int = 0
    imgs: int = 0
    imgs_noalt: int = 0
    jsonld: bool = False
    links: list = field(default_factory=list)        # (href, text)
    scripts: list = field(default_factory=list)      # src
    inline_scripts: int = 0
    resources: list = field(default_factory=list)    # src/href подгружаемых файлов
    iframes: list = field(default_factory=list)
    forms: list = field(default_factory=list)
    text: str = ""


class _P(HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.pg = base, PageInfo()
        self._title = False
        self._skip = 0
        self._form = None
        self._a = None
        self._text = []
        self._ld = False

    def _abs(self, u):
        return urljoin(self.base, u) if u else ""

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        pg = self.pg
        if tag == "html":
            pg.lang = a.get("lang", "")
        elif tag == "title":
            self._title = True
        elif tag == "meta":
            n = a.get("name", "").lower()
            if n == "description":
                pg.description = a.get("content", "").strip()
            elif n == "viewport":
                pg.viewport = True
            elif n == "robots" and "noindex" in a.get("content", "").lower():
                pg.noindex = True
        elif tag == "link":
            rel = a.get("rel", "").lower()
            if "canonical" in rel:
                pg.canonical = a.get("href", "")
            if "stylesheet" in rel and a.get("href"):
                pg.resources.append(self._abs(a["href"]))
        elif tag == "h1":
            pg.h1 += 1
        elif tag == "img":
            pg.imgs += 1
            if not a.get("alt", "").strip():
                pg.imgs_noalt += 1
            if a.get("src"):
                pg.resources.append(self._abs(a["src"]))
        elif tag == "script":
            self._skip += 1
            if a.get("src"):
                pg.scripts.append(self._abs(a["src"]))
            else:
                pg.inline_scripts += 1
                self._ld = "ld+json" in a.get("type", "").lower()
                if self._ld:
                    pg.jsonld = True
        elif tag == "style":
            self._skip += 1
        elif tag == "iframe" and a.get("src"):
            pg.iframes.append(self._abs(a["src"]))
        elif tag == "a" and a.get("href"):
            self._a = [self._abs(a["href"]), ""]
        elif tag == "form":
            self._form = FormInfo(action=self._abs(a.get("action", "")) if a.get("action") else self.base,
                                  method=a.get("method", "get").lower())
        elif tag in ("input", "textarea", "select") and self._form is not None:
            t = a.get("type", "text" if tag == "input" else tag).lower()
            self._form.inputs.append((t, (a.get("name", "") or a.get("id", "") or a.get("placeholder", "")).lower()))
            if t == "checkbox":
                self._form.has_checkbox = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._title = False
        elif tag in ("script", "style") and self._skip:
            self._skip -= 1
            self._ld = False
        elif tag == "a" and self._a:
            self.pg.links.append((self._a[0], self._a[1].strip()))
            self._a = None
        elif tag == "form" and self._form is not None:
            self.pg.forms.append(self._form)
            self._form = None

    def handle_data(self, data):
        if self._title:
            self.pg.title += data
        elif not self._skip:
            d = data.strip()
            if d:
                self._text.append(d)
                if self._a:
                    self._a[1] += " " + d
                if self._form is not None:
                    self._form.text += " " + d


def parse_html(html, base):
    p = _P(base)
    try:
        p.feed(html)
        p.close()
    except Exception:
        pass
    pg = p.pg
    pg.title = pg.title.strip()
    pg.text = re.sub(r"\s+", " ", " ".join(p._text)).strip()
    return pg
