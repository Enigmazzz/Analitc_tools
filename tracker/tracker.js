/* Мини-трекер: просмотр страницы, клики, прокрутка, цель.
   Подключение: <script src="/tracker/tracker.js" data-site="demo" data-endpoint="http://localhost:8000/collect" defer></script>
   Любая ошибка внутри трекера гасится, чтобы не ломать сайт. */
(function () {
  try {
    var s = document.currentScript;
    var SITE = (s && s.getAttribute("data-site")) || "demo";
    var ENDPOINT = (s && s.getAttribute("data-endpoint")) || "/collect";
    var SESSION_TTL = 30 * 60 * 1000;

    function rnd() { return Math.random().toString(36).slice(2) + Date.now().toString(36); }
    function store(kind) { try { return window[kind]; } catch (e) { return null; } }

    function visitorId() {
      var ls = store("localStorage"), id = ls && ls.getItem("wa_vid");
      if (!id) { id = rnd(); if (ls) ls.setItem("wa_vid", id); }
      return id;
    }
    function sessionId() {
      var ls = store("localStorage"), now = Date.now();
      var sid = ls && ls.getItem("wa_sid"), last = ls && +ls.getItem("wa_last");
      if (!sid || !last || now - last > SESSION_TTL) { sid = rnd(); if (ls) ls.setItem("wa_sid", sid); }
      if (ls) ls.setItem("wa_last", String(now));
      return sid;
    }

    function send(type) {
      try {
        window.dispatchEvent(new CustomEvent("wa:event", { detail: type }));   // для демо-страницы
        var body = JSON.stringify({
          site_id: SITE, visitor_id: visitorId(), session_id: sessionId(), type: type,
          url: location.href, referrer: document.referrer || null, ts: Date.now() / 1000
        });
        if (navigator.sendBeacon) {
          if (navigator.sendBeacon(ENDPOINT, new Blob([body], { type: "application/json" }))) return;
        }
        fetch(ENDPOINT, { method: "POST", body: body, headers: { "Content-Type": "application/json" }, keepalive: true });
      } catch (e) { /* игнорируем */ }
    }

    send("pageview");

    var lastClick = 0;
    document.addEventListener("click", function () {
      var n = Date.now(); if (n - lastClick < 500) return; lastClick = n; send("click");
    }, true);

    var marks = { 25: false, 50: false, 75: false, 100: false };
    window.addEventListener("scroll", function () {
      var h = document.documentElement, total = h.scrollHeight - h.clientHeight;
      if (total <= 0) return;
      var pct = Math.round((h.scrollTop / total) * 100);
      [25, 50, 75, 100].forEach(function (m) { if (pct >= m && !marks[m]) { marks[m] = true; send("scroll"); } });
    }, { passive: true });

    window.waGoal = function () { send("goal"); };   // вызвать при целевом действии
  } catch (e) { /* игнорируем */ }
})();
