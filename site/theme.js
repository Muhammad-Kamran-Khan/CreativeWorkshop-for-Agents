(() => {
  "use strict";
  const key = "creativeworkshop-theme";
  const root = document.documentElement;
  const system = matchMedia("(prefers-color-scheme: dark)");
  const bar = document.querySelector('meta[name="theme-color"]');

  function apply(choice) {
    const theme = choice === "dark" || choice === "light" ? choice : "system";
    root.dataset.theme = theme;
    const dark = theme === "system" ? system.matches : theme === "dark";
    bar.content = dark ? "#121219" : "#ffffff";
    const picker = document.getElementById("theme");
    if (picker) picker.setAttribute("aria-checked", dark);
  }

  // Read the override before the first paint. CSS handles the device preference on its own.
  function restore() {
    try { apply(localStorage.getItem(key)); }
    catch { apply(root.dataset.theme); }
  }

  restore();
  system.addEventListener("change", () => apply(root.dataset.theme));
  window.addEventListener("storage", event => {
    if (event.key === key || event.key === null) restore();
  });
  window.addEventListener("pageshow", event => {
    if (event.persisted) restore();
  });
  document.addEventListener("DOMContentLoaded", () => {
    const picker = document.getElementById("theme");
    apply(root.dataset.theme);
    picker.hidden = false;
    picker.addEventListener("click", () => {
      const dark = picker.getAttribute("aria-checked") !== "true";
      // Switching back to the device's appearance also resumes automatic changes.
      const choice = dark === system.matches ? "system" : dark ? "dark" : "light";
      apply(choice);
      try {
        if (choice === "system") localStorage.removeItem(key);
        else localStorage.setItem(key, choice);
      } catch { /* Keep the selection for this page when storage is blocked. */ }
    });
  });
})();
