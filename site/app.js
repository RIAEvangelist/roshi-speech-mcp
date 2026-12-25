/* Adaptive popover/inline navbar, accessible tabs, copy buttons, live filter, and 10-locale auto-i18n */
(function () {
  "use strict";

  const SITE_LOCALES = {
    en: {
      dir: "ltr",
      skip_to_content: "Skip to main content",
      menu_btn: "Menu",
      nav_overview: "Overview",
      nav_engines: "Engines & Samples",
      nav_triggers: "Triggers & Hooks",
      nav_privacy: "Privacy & Quiet Hours",
      nav_tools: "15 MCP Tools",
      nav_cli: "CLI & Setup",
      nav_github: "GitHub ↗",
      lang_label: "Language",
      filter_label: "Filter tools",
      filter_status: "{count} tools shown",
      copy_btn: "Copy",
      copied_btn: "Copied!"
    },
    es: {
      dir: "ltr",
      skip_to_content: "Saltar al contenido principal",
      menu_btn: "Menú",
      nav_overview: "Resumen",
      nav_engines: "Motores y Muestras",
      nav_triggers: "Disparadores y Hooks",
      nav_privacy: "Privacidad y Silencio",
      nav_tools: "15 Herramientas MCP",
      nav_cli: "CLI y Configuración",
      nav_github: "GitHub ↗",
      lang_label: "Idioma",
      filter_label: "Filtrar herramientas",
      filter_status: "{count} herramientas visibles",
      copy_btn: "Copiar",
      copied_btn: "¡Copiado!"
    },
    "zh-Hans": {
      dir: "ltr",
      skip_to_content: "跳到主要内容",
      menu_btn: "菜单",
      nav_overview: "概览",
      nav_engines: "引擎与示例",
      nav_triggers: "触发器与钩子",
      nav_privacy: "隐私与静音时段",
      nav_tools: "15 个 MCP 工具",
      nav_cli: "CLI 与配置",
      nav_github: "GitHub ↗",
      lang_label: "语言",
      filter_label: "筛选工具",
      filter_status: "显示 {count} 个工具",
      copy_btn: "复制",
      copied_btn: "已复制"
    },
    hi: {
      dir: "ltr",
      skip_to_content: "मुख्य सामग्री पर जाएं",
      menu_btn: "मेनू",
      nav_overview: "अवलोकन",
      nav_engines: "इंजन और नमूने",
      nav_triggers: "ट्रिगर और हुक",
      nav_privacy: "गोपनीयता और शांत समय",
      nav_tools: "15 MCP टूल",
      nav_cli: "CLI और सेटअप",
      nav_github: "GitHub ↗",
      lang_label: "भाषा",
      filter_label: "टूल फ़िल्टर करें",
      filter_status: "{count} टूल दिखाए गए",
      copy_btn: "कॉपी",
      copied_btn: "कॉपी हो गया!"
    },
    ar: {
      dir: "rtl",
      skip_to_content: "تخطي إلى المحتوى الرئيسي",
      menu_btn: "القائمة",
      nav_overview: "نظرة عامة",
      nav_engines: "المحركات والعينات",
      nav_triggers: "المشغلات والخطافات",
      nav_privacy: "الخصوصية وساعات الهدوء",
      nav_tools: "15 أداة MCP",
      nav_cli: "CLI والإعداد",
      nav_github: "GitHub ↗",
      lang_label: "اللغة",
      filter_label: "تصفية الأدوات",
      filter_status: "عرض {count} أداة",
      copy_btn: "نسخ",
      copied_btn: "تم النسخ!"
    },
    pt: {
      dir: "ltr",
      skip_to_content: "Ir para o conteúdo principal",
      menu_btn: "Menu",
      nav_overview: "Visão Geral",
      nav_engines: "Motores e Amostras",
      nav_triggers: "Gatilhos e Hooks",
      nav_privacy: "Privacidade e Silêncio",
      nav_tools: "15 Ferramentas MCP",
      nav_cli: "CLI e Configuração",
      nav_github: "GitHub ↗",
      lang_label: "Idioma",
      filter_label: "Filtrar ferramentas",
      filter_status: "{count} ferramentas visíveis",
      copy_btn: "Copiar",
      copied_btn: "Copiado!"
    },
    fr: {
      dir: "ltr",
      skip_to_content: "Aller au contenu principal",
      menu_btn: "Menu",
      nav_overview: "Aperçu",
      nav_engines: "Moteurs & Exemples",
      nav_triggers: "Déclencheurs & Hooks",
      nav_privacy: "Confidentialité & Silence",
      nav_tools: "15 Outils MCP",
      nav_cli: "CLI et Configuration",
      nav_github: "GitHub ↗",
      lang_label: "Langue",
      filter_label: "Filtrer les outils",
      filter_status: "{count} outils affichés",
      copy_btn: "Copier",
      copied_btn: "Copié !"
    },
    ja: {
      dir: "ltr",
      skip_to_content: "メインコンテンツへ移動",
      menu_btn: "メニュー",
      nav_overview: "概要",
      nav_engines: "エンジンとサンプル",
      nav_triggers: "トリガーとフック",
      nav_privacy: "プライバシーと静音",
      nav_tools: "15個のMCPツール",
      nav_cli: "CLIと設定",
      nav_github: "GitHub ↗",
      lang_label: "言語",
      filter_label: "ツールを絞り込む",
      filter_status: "{count}件のツールを表示",
      copy_btn: "コピー",
      copied_btn: "コピーしました"
    },
    ko: {
      dir: "ltr",
      skip_to_content: "본문으로 건너뛰기",
      menu_btn: "메뉴",
      nav_overview: "개요",
      nav_engines: "엔진 및 샘플",
      nav_triggers: "트리거 및 훅",
      nav_privacy: "개인정보 및 방해 금지",
      nav_tools: "15개 MCP 도구",
      nav_cli: "CLI 및 설정",
      nav_github: "GitHub ↗",
      lang_label: "언어",
      filter_label: "도구 필터링",
      filter_status: "{count}개 도구 표시됨",
      copy_btn: "복사",
      copied_btn: "복사됨!"
    },
    de: {
      dir: "ltr",
      skip_to_content: "Zum Hauptinhalt springen",
      menu_btn: "Menü",
      nav_overview: "Übersicht",
      nav_engines: "Engines & Beispiele",
      nav_triggers: "Trigger & Hooks",
      nav_privacy: "Datenschutz & Ruhezeit",
      nav_tools: "15 MCP-Werkzeuge",
      nav_cli: "CLI & Einrichtung",
      nav_github: "GitHub ↗",
      lang_label: "Sprache",
      filter_label: "Werkzeuge filtern",
      filter_status: "{count} Werkzeuge angezeigt",
      copy_btn: "Kopieren",
      copied_btn: "Kopiert!"
    }
  };

  const LOCALE_LABELS = {
    en: "English",
    es: "Español",
    "zh-Hans": "简体中文",
    hi: "हिन्दी",
    ar: "العربية",
    pt: "Português",
    fr: "Français",
    ja: "日本語",
    ko: "한국어",
    de: "Deutsch"
  };

  const STORAGE_KEY = "roshi_speech_site_lang";

  function resolveLocale(candidates) {
    const list = Array.isArray(candidates) ? candidates : [candidates];
    for (const raw of list) {
      if (!raw || typeof raw !== "string") continue;
      const tag = raw.trim();
      if (!tag) continue;
      if (SITE_LOCALES[tag]) return tag;
      const lower = tag.toLowerCase();
      for (const key of Object.keys(SITE_LOCALES)) {
        if (key.toLowerCase() === lower) return key;
      }
      try {
        const loc = typeof Intl !== "undefined" && Intl.Locale ? new Intl.Locale(tag) : null;
        if (loc) {
          if (loc.language === "zh") return "zh-Hans";
          if (SITE_LOCALES[loc.language]) return loc.language;
        }
      } catch (_) {}
      const base = lower.split("-")[0];
      if (base === "zh") return "zh-Hans";
      if (SITE_LOCALES[base]) return base;
    }
    return "en";
  }

  function detectInitialLocale() {
    try {
      const urlLang = new URLSearchParams(window.location.search).get("lang");
      if (urlLang) return resolveLocale(urlLang);
    } catch (_) {}
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      if (saved) return resolveLocale(saved);
    } catch (_) {}
    const navList = [];
    if (typeof navigator !== "undefined") {
      if (Array.isArray(navigator.languages)) navList.push(...navigator.languages);
      if (navigator.language) navList.push(navigator.language);
    }
    return resolveLocale(navList);
  }

  function updateToolFilterCount(localeCode) {
    const statusEl = document.getElementById("filter-status");
    if (!statusEl) return;
    const rows = Array.from(document.querySelectorAll("[data-tool-row]"));
    const visible = rows.filter((row) => !row.hidden).length;
    const dict = SITE_LOCALES[localeCode || document.documentElement.lang] || SITE_LOCALES.en;
    statusEl.textContent = (dict.filter_status || "{count} tools shown").replace("{count}", String(visible));
  }

  function applyLocale(localeCode, persist) {
    const code = resolveLocale(localeCode);
    const dict = SITE_LOCALES[code] || SITE_LOCALES.en;
    document.documentElement.lang = code;
    document.documentElement.dir = dict.dir || "ltr";
    if (persist) {
      try { window.localStorage.setItem(STORAGE_KEY, code); } catch (_) {}
    }

    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const key = el.getAttribute("data-i18n");
      if (key && dict[key]) {
        el.textContent = dict[key];
      }
    });

    const sel = document.getElementById("site-lang-select");
    if (sel && sel.value !== code) sel.value = code;
    const lbl = document.getElementById("site-lang-label");
    if (lbl) lbl.textContent = dict.lang_label || "Language";

    document.querySelectorAll("[data-copy-target]").forEach((btn) => {
      if (!btn.dataset.copyState) {
        btn.textContent = dict.copy_btn || "Copy";
      }
    });
    updateToolFilterCount(code);
    return code;
  }

  function injectLanguageSwitcher(currentCode) {
    const headerInner = document.querySelector(".header-inner");
    const navEl = headerInner ? headerInner.querySelector(".site-nav") : null;
    if (!headerInner || document.getElementById("site-lang-select")) return;

    const wrap = document.createElement("div");
    wrap.className = "lang-picker";

    const label = document.createElement("label");
    label.id = "site-lang-label";
    label.className = "sr-only";
    label.setAttribute("for", "site-lang-select");
    label.textContent = (SITE_LOCALES[currentCode] || SITE_LOCALES.en).lang_label;

    const select = document.createElement("select");
    select.id = "site-lang-select";
    select.className = "site-lang-select";
    select.setAttribute("aria-label", "Language");

    Object.keys(SITE_LOCALES).forEach((code) => {
      const opt = document.createElement("option");
      opt.value = code;
      opt.textContent = LOCALE_LABELS[code] || code;
      if (code === currentCode) opt.selected = true;
      select.appendChild(opt);
    });

    select.addEventListener("change", () => {
      applyLocale(select.value, true);
    });

    wrap.appendChild(label);
    wrap.appendChild(select);
    if (navEl) {
      headerInner.insertBefore(wrap, navEl);
    } else {
      headerInner.appendChild(wrap);
    }
  }

  window.RoshiSpeechSiteI18n = {
    locales: Object.keys(SITE_LOCALES),
    resolveLocale: resolveLocale,
    applyLocale: applyLocale
  };

  document.addEventListener("DOMContentLoaded", () => {
    const initialLocale = detectInitialLocale();
    injectLanguageSwitcher(initialLocale);
    applyLocale(initialLocale, false);

    // 1. Adaptive Header Navigation (inline when row fits, native popover on narrow screens)
    const header = document.querySelector(".site-header");
    const inner = header ? header.querySelector(".header-inner") : null;
    const menu = document.getElementById("site-menu");
    let lastCollapsedWidth = 0;

    function syncNavLayout() {
      if (!header || !inner || !menu) return;
      const isWideNow = header.classList.contains("is-wide");
      if (!isWideNow && inner.clientWidth <= lastCollapsedWidth) return;

      const wasOpen = !isWideNow && menu.matches(":popover-open");
      header.classList.add("is-measuring", "is-wide");
      menu.removeAttribute("popover");
      const fits = inner.scrollWidth <= inner.clientWidth;

      if (!fits) {
        header.classList.remove("is-wide");
        menu.setAttribute("popover", "auto");
        lastCollapsedWidth = inner.clientWidth;
        if (wasOpen && typeof menu.showPopover === "function") {
          try { menu.showPopover(); } catch (_) {}
        }
      } else {
        lastCollapsedWidth = 0;
      }
      requestAnimationFrame(() => header.classList.remove("is-measuring"));
    }

    if (header && inner && menu) {
      syncNavLayout();
      if (typeof ResizeObserver !== "undefined") {
        const ro = new ResizeObserver(syncNavLayout);
        ro.observe(header);
        ro.observe(menu);
      } else {
        window.addEventListener("resize", syncNavLayout);
      }
    }

    // 2. Live Tool Reference Filter
    const filterInput = document.getElementById("tool-filter");
    if (filterInput) {
      const rows = Array.from(document.querySelectorAll("[data-tool-row]"));
      filterInput.addEventListener("input", () => {
        const q = filterInput.value.trim().toLowerCase();
        rows.forEach((row) => {
          row.hidden = q.length > 0 && !row.textContent.toLowerCase().includes(q);
        });
        updateToolFilterCount(document.documentElement.lang);
      });
      updateToolFilterCount(initialLocale);
    }

    // 3. Accessible Install Tabs (keyboard arrow/Home/End + hidden=until-found)
    const tabButtons = Array.from(document.querySelectorAll("[data-install-tab]"));
    const tabPanels = Array.from(document.querySelectorAll("[data-install-panel]"));
    function activateTab(btn, moveFocus = false) {
      const target = btn.getAttribute("data-install-tab");
      tabButtons.forEach((b) => {
        const active = b === btn;
        b.setAttribute("aria-selected", active ? "true" : "false");
        b.tabIndex = active ? 0 : -1;
      });
      tabPanels.forEach((panel) => {
        const match = panel.getAttribute("data-install-panel") === target;
        if (match) {
          panel.removeAttribute("hidden");
        } else {
          panel.setAttribute("hidden", "until-found");
        }
      });
      if (moveFocus) btn.focus();
      btn.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
    if (tabButtons.length && tabPanels.length) {
      tabButtons.forEach((btn, idx) => {
        btn.addEventListener("click", () => activateTab(btn));
        btn.addEventListener("keydown", (ev) => {
          const isRtl = document.documentElement.dir === "rtl";
          let nextIdx = -1;
          if (ev.key === "ArrowRight") {
            nextIdx = isRtl
              ? (idx - 1 + tabButtons.length) % tabButtons.length
              : (idx + 1) % tabButtons.length;
          } else if (ev.key === "ArrowLeft") {
            nextIdx = isRtl
              ? (idx + 1) % tabButtons.length
              : (idx - 1 + tabButtons.length) % tabButtons.length;
          } else if (ev.key === "Home") {
            nextIdx = 0;
          } else if (ev.key === "End") {
            nextIdx = tabButtons.length - 1;
          }
          if (nextIdx >= 0) {
            ev.preventDefault();
            activateTab(tabButtons[nextIdx], true);
          }
        });
      });
      tabPanels.forEach((panel) => {
        panel.addEventListener("beforematch", () => {
          const key = panel.getAttribute("data-install-panel");
          const btn = tabButtons.find((b) => b.getAttribute("data-install-tab") === key);
          if (btn) activateTab(btn);
        });
      });
    }

    // 4. Copy Code Buttons
    document.querySelectorAll("[data-copy-target]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const sel = btn.getAttribute("data-copy-target");
        const target = sel ? document.querySelector(sel) : null;
        if (!target) return;
        const dict = SITE_LOCALES[document.documentElement.lang] || SITE_LOCALES.en;
        try {
          await navigator.clipboard.writeText(target.textContent.trim());
          btn.dataset.copyState = "copied";
          btn.textContent = dict.copied_btn || "Copied!";
          window.setTimeout(() => {
            delete btn.dataset.copyState;
            const currentDict = SITE_LOCALES[document.documentElement.lang] || SITE_LOCALES.en;
            btn.textContent = currentDict.copy_btn || "Copy";
          }, 1400);
        } catch (_) {}
      });
    });
  });
})();
