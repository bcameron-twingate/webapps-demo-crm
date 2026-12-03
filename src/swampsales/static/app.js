// SwampSales: dialogs, flash messages and the theme toggle. No inline scripts (CSP).
(function () {
  "use strict";

  const pristine = new Map();

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("dialog[data-pristine]").forEach(function (d) {
      pristine.set(d.id, d.innerHTML);
    });
  });

  function closeDialogs() {
    document.querySelectorAll("dialog[open]").forEach(function (d) { d.close(); });
  }

  // Restore the add form to its blank state whenever its dialog closes.
  document.addEventListener("close", function (e) {
    const d = e.target;
    if (d.tagName === "DIALOG" && pristine.has(d.id)) {
      d.innerHTML = pristine.get(d.id);
      window.htmx.process(d);
    }
  }, true);

  function showFlash(message, kind) {
    const area = document.getElementById("flash");
    if (!area) return;
    const box = document.createElement("div");
    box.className = "flash flash-" + (kind === "error" ? "error" : "ok");
    box.setAttribute("role", "status");
    const text = document.createElement("span");
    text.textContent = message;
    const close = document.createElement("button");
    close.type = "button";
    close.className = "flash-close";
    close.setAttribute("data-dismiss-flash", "");
    close.setAttribute("aria-label", "Dismiss");
    close.textContent = "×";
    box.append(text, close);
    area.replaceChildren(box);
    autoDismiss(box);
  }

  function autoDismiss(box) {
    setTimeout(function () { box.remove(); }, 6000);
  }

  function toggleTheme() {
    const root = document.documentElement;
    const current = root.dataset.theme ||
      (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    const next = current === "dark" ? "light" : "dark";
    root.dataset.theme = next;
    window.htmx.ajax("POST", "/prefs/theme", { values: { theme: next }, swap: "none" });
  }

  document.addEventListener("click", function (e) {
    const opener = e.target.closest("[data-open-dialog]");
    if (opener) {
      const d = document.getElementById(opener.dataset.openDialog);
      if (d && !d.open) d.showModal();
    }
    const closer = e.target.closest("[data-close-dialog]");
    if (closer) {
      const d = closer.closest("dialog");
      if (d) d.close();
    }
    const dismiss = e.target.closest("[data-dismiss-flash]");
    if (dismiss) {
      const box = dismiss.closest(".flash");
      if (box) box.remove();
    }
    if (e.target.closest("#theme-toggle")) toggleTheme();
  });

  document.addEventListener("swampsales:close-dialog", closeDialogs);
  document.addEventListener("swampsales:flash", function (e) {
    showFlash(e.detail.message, e.detail.kind);
  });

  // Server-rendered flash fragments (403s, demo reset) also fade out.
  document.addEventListener("htmx:afterSwap", function (e) {
    if (e.detail.target && e.detail.target.id === "flash") {
      const box = e.detail.target.querySelector(".flash");
      if (box) autoDismiss(box);
    }
  });
})();
