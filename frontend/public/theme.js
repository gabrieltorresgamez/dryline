// Runs before the first paint, so the page never shows the wrong theme. From the TORRES. README.
(function () {
  var root = document.documentElement;
  var dark = matchMedia("(prefers-color-scheme: dark)");
  var more = matchMedia("(prefers-contrast: more)");
  function applyTheme() {
    var choice = "auto"; // auto | light | dark | hc
    try {
      choice = localStorage.getItem("theme") || "auto";
    } catch (e) {}
    var scheme = choice === "light" || choice === "dark" ? choice : dark.matches ? "dark" : "light";
    var hc = choice === "hc" || (choice === "auto" && more.matches);
    root.dataset.theme = hc ? "hc-" + scheme : scheme;
    root.style.colorScheme = scheme;
  }
  applyTheme();
  dark.addEventListener("change", applyTheme);
  more.addEventListener("change", applyTheme);
  window.applyTheme = applyTheme;

  function readChoice() {
    try {
      return localStorage.getItem("theme") || "auto";
    } catch (e) {
      return "auto";
    }
  }

  function wireSelect() {
    var select = document.querySelector("select[data-theme-select]");
    if (!select) return;
    select.value = readChoice();
    var box = select.closest("[hidden]");
    if (box) box.hidden = false;
    select.addEventListener("change", function () {
      try {
        localStorage.setItem("theme", select.value);
      } catch (e) {
        select.value = "auto";
      }
      applyTheme();
    });
  }

  // Keep open tabs (such as /sources or /privacy beside the app) on the same theme.
  window.addEventListener("storage", function (event) {
    if (event.key !== null && event.key !== "theme") return;
    applyTheme();
    var select = document.querySelector("select[data-theme-select]");
    if (select) select.value = readChoice();
  });

  // Standalone pages (/privacy, /sources) carry a plain theme select, hidden until JS runs.
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", wireSelect);
  } else {
    wireSelect();
  }
})();
