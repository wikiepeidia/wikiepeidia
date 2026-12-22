// Runs synchronously in <head> before first paint to prevent a brief flash of English on non-English browsers.
// Scoped strictly to this sub-app via "wikiepeidia-rank-lang" so it never collides with wikiepeidia.github.io.
(function () {
  var KEY = "wikiepeidia-rank-lang";
  var LOCALES = { vi: "vi-VN", fr: "fr-FR", zh: "zh-CN", pt: "pt-PT" };
  var saved = null;
  try { saved = localStorage.getItem(KEY) || sessionStorage.getItem(KEY); } catch (_) {}
  var chosen = saved && (saved === "en" || LOCALES[saved]) ? saved : null;
  if (!chosen) {
    var list = (navigator.languages && navigator.languages.length) ? navigator.languages : [navigator.language || "en"];
    for (var i = 0; i < list.length; i++) {
      var tag = String(list[i] || "").slice(0, 2).toLowerCase();
      if (tag === "en" || LOCALES[tag]) { chosen = tag; break; }
    }
  }
  if (chosen && LOCALES[chosen]) {
    var root = document.documentElement;
    root.lang = LOCALES[chosen];
    root.classList.add("i18n-loading");
    setTimeout(function () { root.classList.remove("i18n-loading"); }, 1200);
  }
})();
