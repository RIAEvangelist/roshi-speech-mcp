/* Adaptive popover/inline navbar, accessible tabs, copy buttons, and live tool filter */
document.addEventListener("DOMContentLoaded", () => {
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
    });
  }

  // 3. Accessible Install Tabs (keyboard arrow keys + hidden=until-found)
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
        if (ev.key === "ArrowRight") {
          ev.preventDefault();
          activateTab(tabButtons[(idx + 1) % tabButtons.length], true);
        } else if (ev.key === "ArrowLeft") {
          ev.preventDefault();
          activateTab(tabButtons[(idx - 1 + tabButtons.length) % tabButtons.length], true);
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
      try {
        await navigator.clipboard.writeText(target.textContent.trim());
        const orig = btn.textContent;
        btn.textContent = "Copied!";
        setTimeout(() => { btn.textContent = orig; }, 1400);
      } catch (_) {}
    });
  });
});
