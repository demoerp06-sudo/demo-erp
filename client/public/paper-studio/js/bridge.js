// Connects Paper Studio to SIRMV (same origin, so the SIRMV login token is available here).
// Re-routes its original API paths to /api/paper-studio and attaches the signed-in user's token.
(function () {
  try { if (window.self !== window.top) document.documentElement.classList.add("embedded"); } catch (e) { document.documentElement.classList.add("embedded"); }
  var MAP = [
    [/^\/api\/db\//, "/api/paper-studio/db/"],
    [/^\/api\/wizard\//, "/api/paper-studio/wizard/"],
    [/^\/api\/tests\/bank/, "/api/paper-studio/tests-bank"],
    [/^\/api\/convert/, "/api/paper-studio/convert"],
    [/^\/api\/ocr\/status/, "/api/paper-studio/ocr-status"],
  ];
  // Where SIRMV's API lives (the page that embeds us passes it: it can be a separate backend, not this origin).
  try { document.documentElement.dataset.mode = new URLSearchParams(location.search).get("mode") || ""; } catch (e) { /* none */ }
  var BASE = "";
  try { BASE = (new URLSearchParams(location.search).get("api") || "").replace(/\/$/, ""); } catch (e) { /* none */ }
  var orig = window.fetch.bind(window);
  window.fetch = function (input, init) {
    if (typeof input === "string" && input.indexOf("/api/") === 0) {
      for (var i = 0; i < MAP.length; i++) input = input.replace(MAP[i][0], MAP[i][1]);
      if (BASE && BASE !== "/api") input = BASE + input.slice(4);
      var tok = ""; try { tok = localStorage.getItem("sirmv_token") || ""; } catch (e) { /* blocked */ }
      init = init || {};
      init.headers = Object.assign({}, init.headers || {}, tok ? { Authorization: "Bearer " + tok } : {});
    }
    return orig(input, init);
  };
})();
