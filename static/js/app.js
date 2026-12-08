/* SitePulse: интерфейс без сборки, чистый JavaScript. */
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[
        c
      ])
  );
const fmt = (n) => new Intl.NumberFormat("ru-RU").format(n);
const ICONS = {
  overview: '<path d="M3 3v18h18"/><path d="M7 15l4-5 3 3 5-7"/>',
  audit:
    '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
  ai: '<path d="M12 3l1.8 4.7L18.5 9.5l-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/>',
  sites:
    '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3.5 3 14.5 0 18M12 3c-3 3.5-3 14.5 0 18"/>',
  settings:
    '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 00.3 1.8l.1.1a2 2 0 11-2.8 2.8l-.1-.1a1.7 1.7 0 00-1.8-.3 1.7 1.7 0 00-1 1.5V21a2 2 0 11-4 0v-.1a1.7 1.7 0 00-1.1-1.5 1.7 1.7 0 00-1.8.3l-.1.1a2 2 0 11-2.8-2.8l.1-.1a1.7 1.7 0 00.3-1.8 1.7 1.7 0 00-1.5-1H3a2 2 0 110-4h.1a1.7 1.7 0 001.5-1.1 1.7 1.7 0 00-.3-1.8l-.1-.1a2 2 0 112.8-2.8l.1.1a1.7 1.7 0 001.8.3H9a1.7 1.7 0 001-1.5V3a2 2 0 114 0v.1a1.7 1.7 0 001 1.5 1.7 1.7 0 001.8-.3l.1-.1a2 2 0 112.8 2.8l-.1.1a1.7 1.7 0 00-.3 1.8V9a1.7 1.7 0 001.5 1H21a2 2 0 110 4h-.1a1.7 1.7 0 00-1.5 1z"/>',
};
const VIEWS = [
  ["overview", "Обзор"],
  ["audit", "Проверка сайта"],
  ["ai", "Советы ИИ"],
  ["sites", "Сайты и счётчик"],
  ["settings", "Настройки"],
];
const state = {
  view: localStorage.getItem("view") || "overview",
  sites: [],
  siteId: localStorage.getItem("siteId") || "",
  days: 30,
  charts: {},
  poll: null,
};
const CAT = {
  security: "Безопасность",
  privacy: "Персональные данные",
  seo: "Поиск и содержание",
  quality: "Качество",
  ai: "Видимость для ИИ",
};
const SEV = {
  high: "Высокая",
  medium: "Средняя",
  low: "Низкая",
  info: "Информация",
};

async function api(url, opts = {}) {
  const r = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!r.ok) {
    let m = r.statusText;
    try {
      const j = await r.json();
      m = typeof j.detail === "string" ? j.detail : m;
    } catch (e) {
      /* ignore */
    }
    throw new Error(m);
  }
  return r.status === 204 ? null : r.json();
}
function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  setTimeout(() => t.classList.remove("show"), 3500);
}
const css = (n) =>
  getComputedStyle(document.documentElement).getPropertyValue(n).trim();
function killCharts() {
  Object.values(state.charts).forEach((c) => c.destroy());
  state.charts = {};
}
function chart(id, cfg) {
  const el = document.getElementById(id);
  if (!el) return;
  Chart.defaults.font.family = css("--font");
  Chart.defaults.color = css("--muted");
  state.charts[id] = new Chart(el, cfg);
}
const dur = (s) =>
  s >= 60
    ? `${Math.floor(s / 60)} мин ${String(Math.round(s % 60)).padStart(
        2,
        "0"
      )} с`
    : `${Math.round(s)} с`;
const site = () => state.sites.find((s) => s.id === state.siteId);

/* ---------- каркас ---------- */
function drawNav() {
  $("#nav").innerHTML = VIEWS.map(
    ([id, name]) =>
      `<button type="button" data-v="${id}" class="${
        state.view === id ? "active" : ""
      }"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${
        ICONS[id]
      }</svg>${name}</button>`
  ).join("");
  $("#title").textContent = VIEWS.find((v) => v[0] === state.view)[1];
  $("#xlsx").style.display = ["overview", "audit", "ai"].includes(state.view)
    ? ""
    : "none";
  $("#days").style.display =
    state.view === "overview" || state.view === "ai" ? "" : "none";
}
async function loadSites() {
  state.sites = await api("/api/sites");
  if (!state.sites.find((s) => s.id === state.siteId))
    state.siteId = state.sites[0]?.id || "";
  localStorage.setItem("siteId", state.siteId);
  $("#site").innerHTML = state.sites.length
    ? state.sites
        .map(
          (s) =>
            `<option value="${esc(s.id)}" ${
              s.id === state.siteId ? "selected" : ""
            }>${esc(s.name)}</option>`
        )
        .join("")
    : '<option value="">Нет сайтов</option>';
  const m = await api("/api/model/info").catch(() => null);
  $("#mode-note").textContent = m
    ? m.scorer === "local"
      ? "Модуль ботов: встроенный (вариант А)"
      : "Модуль ботов: отдельный сервис (вариант Б)"
    : "";
}
async function go(v) {
  state.view = v;
  localStorage.setItem("view", v);
  drawNav();
  killCharts();
  clearInterval(state.poll);
  const view = $("#view");
  view.innerHTML = '<div class="empty"><span class="spin"></span></div>';
  try {
    await {
      overview: viewOverview,
      audit: viewAudit,
      ai: viewAi,
      sites: viewSites,
      settings: viewSettings,
    }[v](view);
  } catch (e) {
    view.innerHTML = `<div class="banner warn"><span class="ico">⚠</span><div><b>Не получилось загрузить раздел</b><br>${esc(
      e.message
    )}</div></div>`;
  }
}
function noSite(view) {
  view.innerHTML = `<div class="empty"><div class="art"><svg width="44" height="44" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12h4l3-8 4 16 3-8h4"/></svg></div>
    <h2>Добавьте сайт, чтобы начать</h2><p>Можно сразу посмотреть, как всё выглядит, на демонстрационных данных, или добавить свой сайт.</p>
    <div class="row" style="justify-content:center"><button class="btn primary" id="seed" type="button">Загрузить демо-данные</button><button class="btn" id="goSites" type="button">Добавить свой сайт</button></div></div>`;
  $("#seed").onclick = seedDemo;
  $("#goSites").onclick = () => go("sites");
}
async function seedDemo() {
  const b = $("#seed");
  if (b) {
    b.disabled = true;
    b.textContent = "Готовлю данные…";
  }
  await api("/api/demo/seed", { method: "POST" });
  await loadSites();
  state.siteId = "demo";
  localStorage.setItem("siteId", "demo");
  await loadSites();
  go("overview");
}

/* ---------- обзор ---------- */
async function viewOverview(view) {
  if (!state.siteId) return noSite(view);
  const ov = await api(
    `/api/overview?site_id=${encodeURIComponent(state.siteId)}&days=${
      state.days
    }`
  );
  if (ov.empty) {
    const sn = await api(
      `/api/sites/${encodeURIComponent(state.siteId)}/snippet`
    );
    view.innerHTML = `<div class="card"><h3>Пока нет данных о посещениях</h3><div class="sub">Вставьте этот код на страницы сайта перед закрывающим тегом &lt;/head&gt;, и через минуту здесь появятся первые визиты.</div>
      <pre class="snip mono" id="snip">${esc(
        sn.snippet
      )}</pre><div class="row"><button class="btn primary" id="copy" type="button">Скопировать код</button><a class="btn" href="/demo?site=${encodeURIComponent(
      state.siteId
    )}" target="_blank">Открыть тестовую страницу</a><button class="btn" id="seed" type="button">Показать на демо-данных</button></div>
      ${
        sn.local_only
          ? '<p class="muted">Адрес localhost доступен только на этом компьютере. Чтобы считать посетителей реального сайта, сервер SitePulse должен быть доступен из интернета. Без счётчика работает раздел «Проверка сайта».</p>'
          : ""
      }</div>`;
    $("#copy").onclick = () => {
      navigator.clipboard?.writeText(sn.snippet);
      toast("Код скопирован");
    };
    $("#seed").onclick = seedDemo;
    return;
  }
  const a = ov.cards.all,
    c = ov.cards.clean;
  const kpi = (label, val, note) =>
    `<div class="card kpi"><div class="label">${label}</div><div class="value">${val}</div><div class="note">${note}</div></div>`;
  const diff =
    a.depth && c.depth ? Math.round((a.depth / c.depth - 1) * 100) : 0;
  view.innerHTML = `
  ${
    ov.cards.bots_share > 0
      ? `<div class="banner"><span class="ico">🤖</span><div><b>${
          ov.cards.bots_share
        }% визитов похожи на ботов (${fmt(ov.cards.bots_total)})</b><br>
    <span class="muted">Все показатели ниже посчитаны без них. Если бы боты остались в статистике, глубина просмотра выглядела бы как ${
      a.depth
    } вместо ${c.depth}${
          diff > 5 ? ` (завышение на ${diff}%)` : ""
        }.</span></div></div>`
      : ""
  }
  <div class="grid cards">
    ${kpi(
      "Визиты",
      fmt(c.sessions),
      `людей: ${fmt(c.visitors)} · с ботами: ${fmt(a.sessions)}`
    )}
    ${kpi(
      "Просмотры страниц",
      fmt(c.pageviews),
      `с ботами: ${fmt(a.pageviews)}`
    )}
    ${kpi("Глубина просмотра", c.depth, `с ботами: ${a.depth}`)}
    ${kpi("Время на сайте", dur(c.duration), `с ботами: ${dur(a.duration)}`)}
    ${kpi("Отказы", c.bounce + "%", `ушли с первой страницы`)}
    ${kpi("Конверсия", c.conversion + "%", "дошли до цели")}
  </div>
  <div class="grid two" style="margin-bottom:16px">
    <div class="card"><h3>Посещаемость по дням</h3><div class="sub">Люди и боты, линия — просмотры страниц</div><div class="chart tall"><canvas id="ch-days"></canvas></div></div>
    <div class="card"><h3>Кто заходит</h3><div class="sub">Люди и боты</div><div class="chart tall"><canvas id="ch-kinds"></canvas></div></div>
  </div>
  <div class="grid three" style="margin-bottom:16px">
    <div class="card"><h3>Откуда приходят</h3><div class="sub">Только люди</div><div class="chart"><canvas id="ch-src"></canvas></div></div>
    <div class="card"><h3>Устройства</h3><div class="sub">Все визиты</div><div class="chart"><canvas id="ch-dev"></canvas></div></div>
    <div class="card"><h3>Популярные страницы</h3><div class="sub">Сколько визитов открыли страницу</div><div class="chart"><canvas id="ch-pages"></canvas></div></div>
  </div>
  <div class="grid half">
    <div class="card funnel"><h3>Путь посетителя</h3><div class="sub">От входа до цели</div>${ov.funnel
      .map((s, i) => {
        const p = ov.funnel[0].count
          ? Math.round((s.count / ov.funnel[0].count) * 100)
          : 0;
        return `<div class="step"><div class="meta"><span>${esc(
          s.step
        )}</span><b>${fmt(
          s.count
        )} · ${p}%</b></div><div class="bar"><i style="width:${p}%"></i></div></div>`;
      })
      .join("")}</div>
    <div class="card"><h3>Подозрительные визиты</h3><div class="sub">Сначала самые необычные</div><div id="sus"><span class="spin"></span></div></div>
  </div>`;
  const css_ = {
    primary: css("--primary"),
    accent: css("--accent"),
    warn: css("--warn"),
    bad: css("--bad"),
    grid: css("--border"),
  };
  const labels = ov.series.labels.map(
    (d) => d.slice(8, 10) + "." + d.slice(5, 7)
  );
  chart("ch-days", {
    data: {
      labels,
      datasets: [
        {
          type: "bar",
          label: "Люди",
          data: ov.series.human,
          backgroundColor: css_.primary,
          borderRadius: 4,
          stack: "s",
          yAxisID: "y",
        },
        {
          type: "bar",
          label: "Боты",
          data: ov.series.bot,
          backgroundColor: css_.warn,
          borderRadius: 4,
          stack: "s",
          yAxisID: "y",
        },
        {
          type: "line",
          label: "Просмотры",
          data: ov.series.pageviews,
          borderColor: css_.accent,
          backgroundColor: css_.accent,
          tension: 0.35,
          pointRadius: 2,
          yAxisID: "y1",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { stacked: true, grid: { display: false } },
        y: { stacked: true, grid: { color: css_.grid }, beginAtZero: true },
        y1: { position: "right", grid: { display: false }, beginAtZero: true },
      },
      plugins: {
        legend: {
          position: "bottom",
          labels: { usePointStyle: true, boxWidth: 8 },
        },
      },
    },
  });
  const donut = (id, obj, colors) =>
    chart(id, {
      type: "doughnut",
      data: {
        labels: Object.keys(obj),
        datasets: [
          { data: Object.values(obj), backgroundColor: colors, borderWidth: 0 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "66%",
        plugins: {
          legend: {
            position: "bottom",
            labels: { usePointStyle: true, boxWidth: 8 },
          },
        },
      },
    });
  donut("ch-kinds", ov.kinds, [css_.primary, css_.warn, css_.bad]);
  donut(
    "ch-dev",
    Object.fromEntries(ov.devices.map((d) => [d.name, d.count])),
    [css_.primary, css_.accent, css_.warn]
  );
  const bars = (id, rows, key, color) =>
    chart(id, {
      type: "bar",
      data: {
        labels: rows.map((r) => r[key]),
        datasets: [
          {
            data: rows.map((r) => r.count),
            backgroundColor: color,
            borderRadius: 6,
          },
        ],
      },
      options: {
        indexAxis: "y",
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          x: { grid: { color: css_.grid }, beginAtZero: true },
          y: { grid: { display: false } },
        },
      },
    });
  bars("ch-src", ov.sources, "name", css_.accent);
  bars("ch-pages", ov.top_pages, "page", css_.primary);
  const [an, bu] = await Promise.all([
    api(
      `/api/sessions?site_id=${encodeURIComponent(state.siteId)}&days=${
        state.days
      }&kind=anomaly&limit=5`
    ),
    api(
      `/api/sessions?site_id=${encodeURIComponent(state.siteId)}&days=${
        state.days
      }&kind=bot_ua&limit=3`
    ),
  ]);
  const rows = [...an, ...bu];
  $("#sus").innerHTML = rows.length
    ? `<table><thead><tr><th>Визит</th><th>Страниц</th><th>За сколько</th><th>Тип</th></tr></thead><tbody>${rows
        .map(
          (r) =>
            `<tr><td class="mono">${esc(r.session_id.slice(0, 8))}</td><td>${
              r.pageviews
            }</td><td>${dur(r.duration_s)}</td><td><span class="chip ${
              r.kind === "anomaly" ? "bad" : "warn"
            }">${
              r.kind === "anomaly"
                ? "аномальное поведение"
                : "бот по User-Agent"
            }</span></td></tr>`
        )
        .join("")}</tbody></table>`
    : '<span class="muted">Подозрительных визитов нет.</span>';
}

/* ---------- проверка сайта ---------- */
function scoreColor(v) {
  return v >= 80 ? "var(--ok)" : v >= 50 ? "var(--warn)" : "var(--bad)";
}
function ring(v, label, big) {
  return `<div class="ringbox ${
    big ? "big" : ""
  }"><div class="ring" style="--p:${v};--c:${scoreColor(
    v
  )}"><span>${v}</span></div><div class="t">${label}</div></div>`;
}
async function viewAudit(view) {
  if (!state.siteId) return noSite(view);
  const s = site();
  view.innerHTML = `<div class="card" style="margin-bottom:16px"><h3>Проверить сайт по адресу</h3>
    <div class="sub">Проверка пассивная: сайт открывается так же, как это делает обычный посетитель или поисковый робот. Ничего не взламывается и не подбирается.</div>
    <div class="row"><input class="field" id="a-url" style="flex:1;min-width:260px" placeholder="https://ваш-сайт.ru" value="${esc(
      s?.url || ""
    )}">
    <label class="row muted">Страниц: <input type="range" id="a-n" min="5" max="60" value="25"><b id="a-nv" style="color:var(--text)">25</b></label>
    <button class="btn primary" id="a-go" type="button">Проверить</button></div><div id="a-prog"></div></div>
    <div class="banner"><span class="ico">ℹ️</span><div class="muted">Автоматическая проверка находит <b>признаки</b> рисков по персональным данным (152-ФЗ) и безопасности. Она не заменяет юридическую оценку и не доказывает соответствие закону.</div></div>
    <div id="a-res"></div>`;
  $("#a-n").oninput = (e) => ($("#a-nv").textContent = e.target.value);
  $("#a-go").onclick = async () => {
    const url = $("#a-url").value.trim();
    if (!url) return toast("Введите адрес сайта");
    try {
      const r = await api("/api/audits", {
        method: "POST",
        body: JSON.stringify({
          url,
          site_id: state.siteId,
          max_pages: +$("#a-n").value,
        }),
      });
      watchAudit(r.id);
    } catch (e) {
      toast(e.message);
    }
  };
  const last = await api(
    `/api/sites/${encodeURIComponent(state.siteId)}/audit/latest`
  );
  if (last) {
    last.status === "running" ? watchAudit(last.id) : renderAudit(last);
  } else
    $("#a-res").innerHTML =
      '<div class="empty"><p>Здесь появится результат проверки: оценки по разделам и список проблем с понятными подсказками.</p></div>';
}
function watchAudit(id) {
  clearInterval(state.poll);
  const tick = async () => {
    const a = await api(`/api/audits/${id}`).catch(() => null);
    if (!a) return;
    if (a.status === "running") {
      $("#a-go").disabled = true;
      $(
        "#a-prog"
      ).innerHTML = `<div class="progress"><i style="width:${Math.min(
        100,
        Math.round((a.pages_done / a.pages_max) * 100)
      )}%"></i></div><span class="muted">Проверено страниц: ${
        a.pages_done
      }</span>`;
    } else {
      clearInterval(state.poll);
      $("#a-go").disabled = false;
      $("#a-prog").innerHTML = "";
      renderAudit(a);
    }
  };
  tick();
  state.poll = setInterval(tick, 1000);
}
function renderAudit(a) {
  const box = $("#a-res");
  if (!box) return;
  if (a.status === "error") {
    box.innerHTML = `<div class="banner warn"><span class="ico">⚠</span><div><b>Проверка не выполнена</b><br>${esc(
      a.error
    )}</div></div>`;
    return;
  }
  const sc = a.scores || {};
  const counts = { high: 0, medium: 0, low: 0 };
  a.findings.forEach(
    (f) => counts[f.severity] !== undefined && counts[f.severity]++
  );
  let fsev = "all",
    fcat = "all";
  box.innerHTML = `<div class="rings">${ring(
    sc.total ?? 0,
    "Общая оценка",
    true
  )}${Object.keys(CAT)
    .map((k) => ring(sc[k] ?? 100, CAT[k]))
    .join("")}</div>
    <div class="row" style="margin:6px 0 10px"><div class="seg" id="f-sev"><button class="on" data-s="all" type="button">Все (${
      a.findings.length
    })</button><button data-s="high" type="button">Высокая (${
    counts.high
  })</button><button data-s="medium" type="button">Средняя (${
    counts.medium
  })</button><button data-s="low" type="button">Низкая (${
    counts.low
  })</button></div>
    <select class="field" id="f-cat"><option value="all">Все разделы</option>${Object.keys(
      CAT
    )
      .map((k) => `<option value="${k}">${CAT[k]}</option>`)
      .join("")}</select>
    <span class="muted right">Проверено страниц: ${
      a.pages.length
    }</span></div><div id="f-list"></div>
    <details class="card" style="margin-top:16px"><summary style="cursor:pointer;font-weight:650">Проверенные страницы (${
      a.pages.length
    })</summary><table style="margin-top:10px"><thead><tr><th>Адрес</th><th>Код</th><th>Загрузка</th><th>Заголовок</th></tr></thead><tbody>${a.pages
    .map(
      (p) =>
        `<tr><td class="mono">${esc(p.url)}</td><td><span class="chip ${
          p.status >= 400 || !p.status ? "bad" : "ok"
        }">${p.status || "ошибка"}</span></td><td>${p.load_ms} мс</td><td>${esc(
          p.title || "—"
        )}</td></tr>`
    )
    .join("")}</tbody></table></details>`;
  const draw = () => {
    const list = a.findings.filter(
      (f) =>
        (fsev === "all" || f.severity === fsev) &&
        (fcat === "all" || f.category === fcat)
    );
    $("#f-list").innerHTML = list.length
      ? list
          .map(
            (f) => `<details class="find"><summary><span class="chip ${
              f.severity
            }">${SEV[f.severity]}</span><span class="chip info">${
              CAT[f.category] || f.category
            }</span><span>${esc(f.title)}</span></summary><div class="body">
      <div><div class="k">Почему это важно</div>${esc(f.detail)}</div>${
              f.evidence
                ? `<div><div class="k">Где найдено</div><span class="mono">${esc(
                    f.evidence
                  )}</span></div>`
                : ""
            }
      <div class="fixbox"><div class="k">Как исправить</div>${esc(
        f.fix
      )}</div></div></details>`
          )
          .join("")
      : '<div class="empty"><p>В этом разделе замечаний нет.</p></div>';
  };
  draw();
  $("#f-sev").onclick = (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    fsev = b.dataset.s;
    [...$("#f-sev").children].forEach((x) => x.classList.toggle("on", x === b));
    draw();
  };
  $("#f-cat").onchange = (e) => {
    fcat = e.target.value;
    draw();
  };
}

/* ---------- советы ИИ ---------- */
async function viewAi(view) {
  if (!state.siteId) return noSite(view);
  const [st, last] = await Promise.all([
    api("/api/settings"),
    api(`/api/ai/latest?site_id=${encodeURIComponent(state.siteId)}`),
  ]);
  view.innerHTML = `<div class="card" style="margin-bottom:16px"><div class="row"><div><h3>ИИ-помощник по сайту</h3><div class="sub" style="margin:0">Берёт результаты проверки и статистику и объясняет простыми словами, что исправить, как привлечь больше людей и сократить ботов.</div></div>
    <span class="chip ${st.provider === "gigachat" ? "ok" : "warn"} right">${
    st.provider === "gigachat"
      ? "GigaChat · " + esc(st.gigachat_model)
      : "Демо-режим (без ИИ)"
  }</span><button class="btn primary" id="ai-go" type="button">Получить рекомендации</button></div>
    ${
      st.provider !== "gigachat"
        ? '<p class="muted" style="margin:10px 0 0">Сейчас рекомендации строятся по готовым правилам. Чтобы подключить GigaChat, откройте «Настройки».</p>'
        : ""
    }</div><div id="ai-res"></div>`;
  $("#ai-go").onclick = async () => {
    const b = $("#ai-go");
    b.disabled = true;
    b.innerHTML = '<span class="spin"></span> Анализирую…';
    try {
      renderAi(
        await api("/api/ai/analyze", {
          method: "POST",
          body: JSON.stringify({ site_id: state.siteId, days: state.days }),
        })
      );
    } catch (e) {
      $(
        "#ai-res"
      ).innerHTML = `<div class="banner warn"><span class="ico">⚠</span><div>${esc(
        e.message
      )}</div></div>`;
    }
    b.disabled = false;
    b.textContent = "Получить рекомендации";
  };
  if (last) renderAi(last);
  else
    $("#ai-res").innerHTML =
      '<div class="empty"><p>Сначала запустите проверку сайта (раздел «Проверка сайта»), затем нажмите «Получить рекомендации».</p></div>';
}
function renderAi(r) {
  const box = $("#ai-res");
  if (!box) return;
  if (!r.ok) {
    box.innerHTML = `<div class="banner warn"><span class="ico">⚠</span><div><b>ИИ не смог подготовить рекомендации</b><br>${esc(
      r.error
    )}<br><a href="#" id="to-set">Открыть настройки</a></div></div>`;
    $("#to-set").onclick = (e) => {
      e.preventDefault();
      go("settings");
    };
    return;
  }
  const c = r.content;
  const pr = { high: "Срочно", medium: "Важно", low: "Можно позже" };
  const sec = (title, icon, items) =>
    `<div class="card sec-card"><h3>${icon} ${title}</h3><ul>${items
      .map((i) => `<li><b>${esc(i.title)}</b><span>${esc(i.text)}</span></li>`)
      .join("")}</ul></div>`;
  box.innerHTML = `<div class="card" style="margin-bottom:16px"><div class="row"><span class="chip">Тип сайта: ${esc(
    c.site_type.label || "не определён"
  )}</span><span class="chip info">уверенность ${Math.round(
    (c.site_type.confidence || 0) * 100
  )}%</span><span class="muted right">${esc(
    r.provider === "gigachat" ? "Ответ GigaChat" : "Демо-режим"
  )} · ${new Date(r.created_at * 1000).toLocaleString("ru-RU")}</span></div>
    <p style="margin:12px 0 4px;font-size:16px">${esc(
      c.summary
    )}</p><div class="muted">${esc(c.site_type.reason)}</div></div>
    <h3 style="margin:18px 0 8px">Что исправить в первую очередь</h3>
    ${
      c.problems.length
        ? c.problems
            .map(
              (p) => `<details class="find" open><summary><span class="chip ${
                p.priority
              }">${pr[p.priority] || p.priority}</span><span>${esc(
                p.title
              )}</span>${
                p.verified
                  ? '<span class="chip ok right" title="Подтверждено автоматической проверкой">✓ подтверждено проверкой</span>'
                  : '<span class="chip warn right" title="ИИ не привёл подтверждающих фактов">предположение ИИ</span>'
              }</summary>
      <div class="body"><div><div class="k">Почему важно</div>${esc(
        p.why
      )}</div><div class="fixbox"><div class="k">Что сделать</div>${esc(
                p.fix
              )}</div></div></details>`
            )
            .join("")
        : '<div class="card muted">Серьёзных проблем не найдено.</div>'
    }
    <div class="grid half" style="margin-top:18px">${sec(
      "Как привлечь больше посетителей",
      "📈",
      c.grow_traffic
    )}${sec("Как сократить ботов", "🤖", c.reduce_bots)}${sec(
    "Безопасность",
    "🔒",
    c.improve_security
  )}${sec("Идеи для продаж (гипотезы)", "💡", c.business_ideas)}</div>
    <div class="banner" style="margin-top:18px"><span class="ico">ℹ️</span><div class="muted">${esc(
      c.disclaimer
    )}</div></div>`;
}

/* ---------- сайты и счётчик ---------- */
async function viewSites(view) {
  const [mi] = await Promise.all([api("/api/model/info")]);
  view.innerHTML = `<div class="grid half"><div class="card"><h3>Мои сайты</h3><div class="sub">Выберите сайт в списке сверху или добавьте новый.</div>
    <table><tbody>${
      state.sites
        .map(
          (s) =>
            `<tr><td><b>${esc(s.name)}</b><div class="muted">${esc(
              s.url || "без адреса"
            )}</div></td><td style="text-align:right"><button class="btn small" data-del="${esc(
              s.id
            )}" type="button">Удалить</button></td></tr>`
        )
        .join("") || '<tr><td class="muted">Пока нет ни одного сайта</td></tr>'
    }</tbody></table>
    <h3 style="margin-top:18px">Добавить сайт</h3><div class="form-grid"><input class="field" id="n-name" placeholder="Название, например «Шинный центр»"><input class="field" id="n-url" placeholder="Адрес: https://example.ru"><div class="row"><button class="btn primary" id="n-add" type="button">Добавить</button><button class="btn" id="seed" type="button">Загрузить демо-данные</button></div></div></div>
    <div class="card" id="snipbox"><h3>Код счётчика</h3><div class="sub">Вставьте на страницы сайта перед &lt;/head&gt;.</div><div id="snipin"><span class="spin"></span></div></div></div>
    <div class="card" style="margin-top:16px"><h3>Выявление ботов</h3><div class="sub">Модель Isolation Forest оценивает каждый визит по поведению: скорости, ритму, кликам.</div>
    <div class="row"><span class="chip">${
      mi.trained_on === "synthetic"
        ? "обучена на тестовых данных"
        : "дообучена на данных сайта"
    }</span>${
    mi.precision
      ? `<span class="chip info">точность ${mi.precision}</span><span class="chip info">полнота ${mi.recall}</span><span class="chip info">F1 ${mi.f1}</span>`
      : ""
  }
    <button class="btn small right" id="retrain" type="button">Дообучить на данных этого сайта</button></div>
    <p class="muted" style="margin:10px 0 0">Показатели точности относятся к тестовым данным и не гарантируют такого же результата на вашем сайте. Дообучение нужно не меньше чем на 50 визитах.</p></div>`;
  view.onclick = async (e) => {
    const d = e.target.closest("[data-del]");
    if (d && confirm("Удалить сайт и все его данные?")) {
      await api("/api/sites/" + d.dataset.del, { method: "DELETE" });
      await loadSites();
      go("sites");
    }
  };
  $("#n-add").onclick = async () => {
    try {
      const r = await api("/api/sites", {
        method: "POST",
        body: JSON.stringify({
          name: $("#n-name").value,
          url: $("#n-url").value,
        }),
      });
      state.siteId = r.id;
      await loadSites();
      go("sites");
    } catch (e) {
      toast(e.message);
    }
  };
  $("#seed").onclick = seedDemo;
  $("#retrain").onclick = async () => {
    try {
      const r = await api(
        "/api/model/retrain?site_id=" + encodeURIComponent(state.siteId),
        { method: "POST" }
      );
      toast(`Модель дообучена на ${r.sessions} визитах`);
      go("sites");
    } catch (e) {
      toast(e.message);
    }
  };
  if (state.siteId) {
    const sn = await api(
      `/api/sites/${encodeURIComponent(state.siteId)}/snippet`
    );
    $("#snipin").innerHTML = `<pre class="snip mono">${esc(
      sn.snippet
    )}</pre><div class="row"><button class="btn primary" id="copy" type="button">Скопировать</button><a class="btn" href="/demo?site=${encodeURIComponent(
      state.siteId
    )}" target="_blank">Тестовая страница</a></div>
      ${
        sn.local_only
          ? '<p class="muted">Сейчас адрес сервера — localhost: счётчик на сайтах в интернете до него не достучится. Разместите SitePulse на сервере с публичным адресом и задайте переменную PUBLIC_URL.</p>'
          : ""
      }`;
    $("#copy").onclick = () => {
      navigator.clipboard?.writeText(sn.snippet);
      toast("Код скопирован");
    };
  } else
    $("#snipin").innerHTML =
      '<span class="muted">Сначала добавьте сайт.</span>';
}

/* ---------- настройки ---------- */
async function viewSettings(view) {
  const s = await api("/api/settings");
  view.innerHTML = `<div class="card"><h3>Искусственный интеллект</h3><div class="sub">Рекомендации можно получать без ключа (по правилам) или через GigaChat.</div>
    <div class="form-grid"><label>Режим<select class="field" id="s-prov"><option value="demo" ${
      s.provider === "demo" ? "selected" : ""
    }>Демо-режим (без ИИ, работает всегда)</option><option value="gigachat" ${
    s.provider === "gigachat" ? "selected" : ""
  }>GigaChat (российский API)</option></select></label>
    <div id="giga" style="display:${
      s.provider === "gigachat" ? "grid" : "none"
    };gap:14px">
    <label>Ключ авторизации GigaChat<input class="field" id="s-key" type="password" autocomplete="off" placeholder="${
      s.has_credentials
        ? "сохранён " + esc(s.credentials_hint) + " — введите, чтобы заменить"
        : "вставьте ключ из личного кабинета"
    }"><span class="hint">Получить ключ: личный кабинет GigaChat API, раздел «Настройки API». Ключ хранится только в файле data/settings.json на вашем компьютере.</span></label>
    <label>Тип доступа<select class="field" id="s-scope">${[
      "GIGACHAT_API_PERS",
      "GIGACHAT_API_B2B",
      "GIGACHAT_API_CORP",
    ]
      .map(
        (x) =>
          `<option ${s.gigachat_scope === x ? "selected" : ""}>${x}</option>`
      )
      .join(
        ""
      )}</select><span class="hint">Для физических лиц — GIGACHAT_API_PERS.</span></label>
    <label>Модель<select class="field" id="s-model">${[
      "GigaChat-2",
      "GigaChat-2-Pro",
      "GigaChat-2-Max",
    ]
      .map(
        (x) =>
          `<option ${s.gigachat_model === x ? "selected" : ""}>${x}</option>`
      )
      .join(
        ""
      )}</select><span class="hint">Pro — разумный выбор по качеству и цене; Lite проще, но хуже следует формату.</span></label>
    <label>Файл с сертификатами НУЦ Минцифры (.pem)<input class="field" id="s-ca" placeholder="C:\\certs\\russian_ca.pem" value="${esc(
      s.ca_bundle
    )}"><span class="hint">Нужен, если появляется ошибка сертификата.</span></label>
    <label style="display:flex;gap:8px;align-items:center;font-weight:600"><input type="checkbox" id="s-ssl" ${
      s.verify_ssl ? "checked" : ""
    }> Проверять сертификат сервера <span class="hint">(отключайте только для проверки, это небезопасно)</span></label></div>
    <div class="row"><button class="btn primary" id="s-save" type="button">Сохранить</button><button class="btn" id="s-ping" type="button">Проверить подключение</button></div><div id="s-msg"></div></div></div>`;
  $("#s-prov").onchange = (e) =>
    ($("#giga").style.display =
      e.target.value === "gigachat" ? "grid" : "none");
  const save = async () =>
    api("/api/settings", {
      method: "POST",
      body: JSON.stringify({
        provider: $("#s-prov").value,
        gigachat_credentials: $("#s-key")?.value || "",
        gigachat_scope: $("#s-scope")?.value,
        gigachat_model: $("#s-model")?.value,
        ca_bundle: $("#s-ca")?.value ?? "",
        verify_ssl: $("#s-ssl")?.checked ?? true,
      }),
    });
  $("#s-save").onclick = async () => {
    await save();
    toast("Настройки сохранены");
  };
  $("#s-ping").onclick = async () => {
    $("#s-msg").innerHTML = '<span class="spin"></span>';
    await save();
    const r = await api("/api/ai/ping", { method: "POST" });
    $("#s-msg").innerHTML = `<div class="banner ${
      r.ok ? "" : "warn"
    }" style="margin-top:12px"><span class="ico">${
      r.ok ? "✅" : "⚠"
    }</span><div>${esc(r.message)}</div></div>`;
  };
}

/* ---------- запуск ---------- */
document.addEventListener("click", (e) => {
  const b = e.target.closest("#nav button");
  if (b) go(b.dataset.v);
});
$("#site").onchange = (e) => {
  state.siteId = e.target.value;
  localStorage.setItem("siteId", state.siteId);
  go(state.view);
};
$("#days").onchange = (e) => {
  state.days = +e.target.value;
  go(state.view);
};
$("#xlsx").onclick = () => {
  if (!state.siteId) return toast("Сначала добавьте сайт");
  location.href = `/api/export.xlsx?site_id=${encodeURIComponent(
    state.siteId
  )}&days=${state.days}`;
};
$("#theme").onclick = () => {
  const d =
    document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = d;
  localStorage.setItem("theme", d);
  $("#theme").textContent = d === "dark" ? "Светлая тема" : "Тёмная тема";
  go(state.view);
};
(async () => {
  const t =
    localStorage.getItem("theme") ||
    (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  document.documentElement.dataset.theme = t;
  $("#theme").textContent = t === "dark" ? "Светлая тема" : "Тёмная тема";
  await loadSites();
  go(state.view);
})();
