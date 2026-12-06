// Connects Paper Studio to Demo ERP (same origin as the app, so the Demo ERP session applies here).
// Re-routes its original API paths to /api/paper-studio and sends the signed-in user's cookies + CSRF token.
(function () {
  try { if (window.self !== window.top) document.documentElement.classList.add("embedded"); } catch (e) { document.documentElement.classList.add("embedded"); }
  var MAP = [
    [/^\/api\/db\//, "/api/paper-studio/db/"],
    [/^\/api\/wizard\//, "/api/paper-studio/wizard/"],
    [/^\/api\/tests\/bank/, "/api/paper-studio/tests-bank"],
  ];
  // Where Demo ERP's API lives (the page that embeds us passes it: it can be a separate backend, not this origin).
  try { document.documentElement.dataset.mode = new URLSearchParams(location.search).get("mode") || ""; } catch (e) { /* none */ }
  var BASE = "";
  try { BASE = (new URLSearchParams(location.search).get("api") || "").replace(/\/$/, ""); } catch (e) { /* none */ }
  var orig = window.fetch.bind(window);
  window.fetch = function (input, init) {
    if (typeof input === "string" && input.indexOf("/api/") === 0) {
      for (var i = 0; i < MAP.length; i++) input = input.replace(MAP[i][0], MAP[i][1]);
      if (BASE && BASE !== "/api") input = BASE + input.slice(4);
      // Auth is the Demo ERP httpOnly session cookie; writes also need the CSRF token the app stored for this tab.
      init = init || {};
      init.credentials = "include";
      var method = String(init.method || "GET").toUpperCase();
      if (method !== "GET" && method !== "HEAD") {
        var csrf = ""; try { csrf = sessionStorage.getItem("demo_erp_csrf") || ""; } catch (e) { /* blocked */ }
        if (!csrf) { var m = document.cookie.match(/(?:^|; )csrftoken=([^;]*)/); csrf = m ? decodeURIComponent(m[1]) : ""; }
        if (csrf) init.headers = Object.assign({}, init.headers || {}, { "X-CSRFToken": csrf });
      }
    }
    return orig(input, init);
  };
  // Inside Demo ERP: tell the page how tall we are (no scrollbar of our own) and where the visible part is (for windows).
  if (document.documentElement.classList.contains("embedded")) {
    var last = 0, root = document.documentElement;
    var report = function () {
      var h = Math.ceil(document.body.getBoundingClientRect().height);
      if (h !== last) { last = h; try { window.parent.postMessage({ type: "ps-height", h: h }, location.origin); } catch (e) { /* none */ } }
    };
    var place = function () {
      try {
        var r = window.frameElement.getBoundingClientRect();
        root.style.setProperty("--vt", Math.max(0, -r.top) + "px");
        root.style.setProperty("--vh", window.parent.innerHeight + "px");
      } catch (e) { /* none */ }
    };
    window.addEventListener("DOMContentLoaded", function () {
      new ResizeObserver(report).observe(document.body);
      report(); place();
      try { window.parent.addEventListener("scroll", place, true); window.parent.addEventListener("resize", place); } catch (e) { /* none */ }
      new MutationObserver(place).observe(document.body, { childList: true });
    });
  }
})();
