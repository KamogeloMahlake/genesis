// Reading settings for chapter pages: text size, font, line spacing, theme.
// Choices are saved in this browser (localStorage) and applied to every chapter.
// Left/right arrow keys go to the previous/next chapter.
(function () {
  "use strict";

  const KEY = "genesis.reader";
  const DEFAULTS = { size: 100, font: "sans", spacing: "1.5", theme: "default" };
  const LIMITS = { min: 70, max: 200, step: 10 };
  const THEMES = ["default", "sepia", "light", "night"];

  function load() {
    try {
      const saved = JSON.parse(localStorage.getItem(KEY) || "{}");
      return clean({ ...DEFAULTS, ...saved });
    } catch (e) {
      return { ...DEFAULTS };
    }
  }

  function save(settings) {
    try { localStorage.setItem(KEY, JSON.stringify(settings)); } catch (e) { /* private mode */ }
  }

  // Never trust stored values: they are written back into style properties.
  function clean(s) {
    const size = Number(s.size);
    const spacing = ["1.5", "1.8", "2.1"].includes(String(s.spacing)) ? String(s.spacing) : DEFAULTS.spacing;
    return {
      size: Number.isFinite(size) ? Math.min(LIMITS.max, Math.max(LIMITS.min, size)) : DEFAULTS.size,
      font: s.font === "serif" ? "serif" : "sans",
      spacing: spacing,
      theme: THEMES.includes(s.theme) ? s.theme : DEFAULTS.theme,
    };
  }

  function apply(settings, content) {
    content.style.fontSize = settings.size + "%";
    content.style.lineHeight = settings.spacing;
    content.dataset.font = settings.font;
    content.dataset.theme = settings.theme;
  }

  function init() {
    const content = document.getElementById("content");
    const bar = document.getElementById("reader-bar");
    if (!content || !bar) return;

    let settings = load();
    apply(settings, content);
    bar.hidden = false;

    const field = name => bar.querySelector('[data-reader="' + name + '"]');
    const sync = () => {
      field("font").value = settings.font;
      field("spacing").value = settings.spacing;
      field("theme").value = settings.theme;
    };
    const update = changes => {
      settings = clean({ ...settings, ...changes });
      apply(settings, content);
      save(settings);
      sync();
    };
    sync();

    field("smaller").addEventListener("click", () => update({ size: settings.size - LIMITS.step }));
    field("larger").addEventListener("click", () => update({ size: settings.size + LIMITS.step }));
    field("font").addEventListener("change", e => update({ font: e.target.value }));
    field("spacing").addEventListener("change", e => update({ spacing: e.target.value }));
    field("theme").addEventListener("change", e => update({ theme: e.target.value }));
    field("reset").addEventListener("click", () => update({ ...DEFAULTS }));

    document.addEventListener("keydown", e => {
      const tag = (e.target.tagName || "").toLowerCase();
      if (["input", "textarea", "select"].includes(tag) || e.altKey || e.ctrlKey || e.metaKey) return;
      const link = document.getElementById(e.key === "ArrowLeft" ? "prev-chapter" : e.key === "ArrowRight" ? "next-chapter" : "");
      if (link) window.location.href = link.href;
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();

  // Exposed for the tests only.
  window.__readerClean = clean;
})();
