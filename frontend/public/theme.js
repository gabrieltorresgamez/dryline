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
})();
