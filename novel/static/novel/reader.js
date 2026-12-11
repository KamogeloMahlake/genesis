// Reading settings for chapter pages: text size, font, line spacing, theme.
// Choices are saved in this browser (localStorage) and applied to every chapter.
// Left/right arrow keys go to the previous/next chapter.
// Also: the floating dock hides while scrolling down and returns on scroll up,
// a thin line shows progress through the chapter, and the scroll position of
// the last few chapters is remembered so reopening one resumes where you were.
(function () {
  "use strict";

  const KEY = "genesis.reader";
  const DEFAULTS = { size: 100, font: "sans", spacing: "1.5", theme: "default", autoNext: false };
  const LIMITS = { min: 70, max: 200, step: 10 };
  const THEMES = ["default", "sepia", "light", "night"];

  // Settings saved on the reader's account (logged-in users). Used on a device that has none yet.
  function accountDefaults() {
    try {
      const el = document.getElementById("reader-defaults");
      const data = el ? JSON.parse(el.textContent || "{}") : {};
      return data && typeof data === "object" && !Array.isArray(data) ? data : {};
    } catch (e) { return {}; }
  }

  function load() {
    try {
      const raw = localStorage.getItem(KEY);
      const saved = raw === null ? accountDefaults() : JSON.parse(raw || "{}");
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
      autoNext: s.autoNext === true,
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

    const field = name => bar.querySelector('[data-reader="' + name + '"]');
    const sync = () => {
      field("font").value = settings.font;
      field("spacing").value = settings.spacing;
      field("theme").value = settings.theme;
      const auto = field("autoNext");
      if (auto) auto.checked = settings.autoNext;
    };
    // Keep a copy on the account (logged-in readers) so settings follow them to a new device.
    let syncTimer = null;
    const syncToAccount = () => {
      const url = bar.dataset.syncUrl;
      if (!url || typeof csrfFetch !== "function") return;
      clearTimeout(syncTimer);
      syncTimer = setTimeout(() => {
        csrfFetch(url, { method: "POST", body: JSON.stringify(settings) }).catch(() => {});
      }, 800);
    };
    const update = changes => {
      settings = clean({ ...settings, ...changes });
      apply(settings, content);
      save(settings);
      sync();
      syncToAccount();
    };
    sync();

    field("smaller").addEventListener("click", () => update({ size: settings.size - LIMITS.step }));
    field("larger").addEventListener("click", () => update({ size: settings.size + LIMITS.step }));
    field("font").addEventListener("change", e => update({ font: e.target.value }));
    field("spacing").addEventListener("change", e => update({ spacing: e.target.value }));
    field("theme").addEventListener("change", e => update({ theme: e.target.value }));
    field("reset").addEventListener("click", () => update({ ...DEFAULTS }));
    const autoBox = field("autoNext");
    if (autoBox) autoBox.addEventListener("change", e => update({ autoNext: e.target.checked }));
    const speakButton = field("speak");
    if (speakButton) readAloud(content, speakButton);

    // The "Aa" button opens and closes the settings sheet (hidden until JS is running).
    const toggle = document.querySelector('[data-reader="toggle"]');
    if (toggle) {
      toggle.hidden = false;
      toggle.addEventListener("click", () => {
        bar.hidden = !bar.hidden;
        toggle.setAttribute("aria-expanded", String(!bar.hidden));
      });
    }

    scrollBehaviour(content, bar, () => settings);

    document.addEventListener("keydown", e => {
      const tag = (e.target.tagName || "").toLowerCase();
      if (["input", "textarea", "select"].includes(tag) || e.altKey || e.ctrlKey || e.metaKey) return;
      const link = document.getElementById(e.key === "ArrowLeft" ? "prev-chapter" : e.key === "ArrowRight" ? "next-chapter" : "");
      if (link) window.location.href = link.href;
    });
  }

  // ---- read aloud (the browser's built-in voices; nothing is sent anywhere) ----
  function readAloud(content, button) {
    const synth = window.speechSynthesis;
    if (!synth || typeof window.SpeechSynthesisUtterance !== "function") return; // button stays hidden
    button.hidden = false;
    let active = false;

    // Long utterances are cut off by some browsers, so speak a sentence or two at a time.
    function pieces(text) {
      const out = [];
      let buffer = "";
      (text.match(/[^.!?…]+[.!?…]*\s*/g) || [text]).forEach(sentence => {
        if (buffer && (buffer + sentence).length > 220) { out.push(buffer); buffer = ""; }
        buffer += sentence;
      });
      if (buffer.trim()) out.push(buffer);
      return out;
    }

    function stop() {
      active = false;
      synth.cancel();
      button.textContent = "Read aloud";
      button.setAttribute("aria-pressed", "false");
    }

    function start() {
      const blocks = Array.from(content.querySelectorAll("p, h1, h2, h3, h4")).filter(el => el.textContent.trim());
      // Begin with the first paragraph that is on screen.
      let first = blocks.findIndex(el => el.getBoundingClientRect().bottom > 80);
      if (first < 0) first = 0;
      active = true;
      button.textContent = "Stop reading";
      button.setAttribute("aria-pressed", "true");
      synth.cancel();
      let last = null;
      blocks.slice(first).forEach(block => {
        pieces(block.textContent).forEach((piece, index) => {
          const utterance = new window.SpeechSynthesisUtterance(piece);
          if (index === 0) utterance.onstart = () => block.scrollIntoView({ block: "center", behavior: "smooth" });
          synth.speak(utterance);
          last = utterance;
        });
      });
      if (last) last.onend = () => { if (active) stop(); };
      else stop();
    }

    button.addEventListener("click", () => (active ? stop() : start()));
    window.addEventListener("pagehide", () => synth.cancel());
  }

  // ---- dock hiding, progress line, remembered scroll position ----
  const SCROLL_KEY = "genesis.scroll";
  const SCROLL_KEEP = 30; // chapters remembered

  function loadScrolls() {
    try {
      const data = JSON.parse(localStorage.getItem(SCROLL_KEY) || "{}");
      return data && typeof data === "object" && !Array.isArray(data) ? data : {};
    } catch (e) { return {}; }
  }

  function storeScroll(id, y) {
    const data = loadScrolls();
    delete data[id]; // re-insert so the newest entries stay last
    if (y > 0) data[id] = Math.round(y);
    const ids = Object.keys(data);
    ids.slice(0, Math.max(0, ids.length - SCROLL_KEEP)).forEach(k => delete data[k]);
    try { localStorage.setItem(SCROLL_KEY, JSON.stringify(data)); } catch (e) { /* private mode */ }
  }

  function scrollBehaviour(content, bar, getSettings) {
    const dock = document.getElementById("reader-dock");
    const progress = document.getElementById("read-progress");
    const pageInput = document.getElementById("page");
    let chapterId = pageInput ? String(pageInput.value).replace(/\D/g, "") : "";

    // Resume where the reader left off (unless the URL points at an anchor).
    if (chapterId && !location.hash) {
      const saved = Number(loadScrolls()[chapterId]);
      if (Number.isFinite(saved) && saved > 200) window.scrollTo(0, saved);
    }

    // Click or tap the text to hide the chapter controls (dock) and the settings sheet,
    // and click again to bring them back. While they are hidden by hand, scrolling
    // leaves them alone; the settings sheet reopens if it was open before.
    let manualHidden = false;
    let sheetWasOpen = false;
    if (dock) {
      content.addEventListener("click", e => {
        if (e.target.closest("a, button, input, select, textarea")) return;
        if (window.getSelection && String(window.getSelection())) return; // the reader is selecting text
        const toggle = document.querySelector('[data-reader="toggle"]');
        if (!manualHidden) {
          manualHidden = true;
          sheetWasOpen = !bar.hidden;
          dock.classList.add("is-hidden");
          bar.hidden = true;
          if (toggle) toggle.setAttribute("aria-expanded", "false");
        } else {
          manualHidden = false;
          dock.classList.remove("is-hidden");
          bar.hidden = !sheetWasOpen;
          if (toggle) toggle.setAttribute("aria-expanded", String(sheetWasOpen));
        }
      });
    }

    // Optional: append the next chapter when the reader gets near the end.
    let loadingNext = false;
    async function loadNext() {
      const link = document.getElementById("next-chapter");
      if (!link || loadingNext || !getSettings().autoNext) return;
      loadingNext = true;
      try {
        const response = await fetch(link.href, { credentials: "same-origin" });
        if (!response.ok) throw new Error("HTTP " + response.status);
        const doc = new DOMParser().parseFromString(await response.text(), "text/html");
        const incoming = doc.getElementById("content");
        const heading = doc.querySelector(".reader-head h1");
        const idInput = doc.getElementById("page");
        if (!incoming || !heading || !idInput) throw new Error("Unexpected page");

        // Build the new section from DOM nodes (the server has already sanitised the text).
        const section = document.createElement("section");
        section.className = "chapter-break";
        const title = document.createElement("h2");
        title.textContent = heading.textContent;
        section.appendChild(title);
        Array.from(incoming.childNodes).forEach(node => section.appendChild(document.importNode(node, true)));
        content.appendChild(section);

        // Move "the current chapter" forward: address bar, title, neighbours, progress memory.
        const previousUrl = window.location.href;
        const newId = String(idInput.value).replace(/\D/g, "");
        history.replaceState(null, "", link.href);
        document.title = doc.title.trim() || document.title;
        const prev = document.getElementById("prev-chapter");
        if (prev) prev.href = previousUrl;
        const upcoming = doc.getElementById("next-chapter");
        if (upcoming) link.href = upcoming.href;
        else link.remove(); // this was the last chapter
        chapterId = newId;
        const novelId = content.dataset.novel;
        if (novelId && newId && typeof csrfFetch === "function") {
          csrfFetch("/last_read/" + novelId + "/" + newId, { method: "POST" }).catch(() => {});
        }
      } catch (e) {
        /* offline or unexpected reply: the normal Next button still works */
      } finally {
        loadingNext = false;
      }
    }

    let lastY = window.scrollY;
    let waiting = false;
    let saveTimer = null;

    const update = () => {
      waiting = false;
      const y = window.scrollY;
      const viewport = window.innerHeight;
      const doc = document.documentElement.scrollHeight;

      if (progress && content.offsetHeight) {
        const done = (y + viewport - content.offsetTop) / content.offsetHeight;
        progress.style.transform = "scaleX(" + Math.min(1, Math.max(0, done)) + ")";
      }

      if (dock && !manualHidden) {
        const delta = y - lastY;
        const nearEnd = y + viewport >= doc - 80;
        if (Math.abs(delta) > 8) {
          // Hide when scrolling down (unless the settings sheet is open); show when scrolling up.
          dock.classList.toggle("is-hidden", delta > 0 && y > 120 && bar.hidden && !nearEnd);
          lastY = y;
        }
        if (nearEnd || y < 120) dock.classList.remove("is-hidden");
      }

      if (y + viewport >= doc - 800) loadNext();

      if (chapterId) {
        clearTimeout(saveTimer);
        saveTimer = setTimeout(() => {
          const finished = y + viewport >= doc - 120;
          storeScroll(chapterId, finished ? 0 : y);
        }, 400);
      }
    };

    window.addEventListener("scroll", () => {
      if (!waiting) { waiting = true; requestAnimationFrame(update); }
    }, { passive: true });
    update();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();

  // Exposed for the tests only.
  window.__readerClean = clean;
  window.__readerScrolls = loadScrolls;
})();
