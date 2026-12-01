"use strict";
const $ = (id) => document.getElementById(id);

async function load() {
  const [tab] = await browser.tabs.query({ active: true, currentWindow: true });
  const host = tab && tab.url ? new URL(tab.url).hostname : "";
  const state = await browser.runtime.sendMessage({ type: "popup-state", tabId: tab && tab.id });
  const { settings, backend, stats } = state;

  $("host").textContent = host || "questo sito";
  $("enabled").checked = settings.enabled;
  $("siteEnabled").checked = !settings.disabledHosts.includes(host);
  $("failClosed").checked = settings.failClosed;
  $("scanFiles").checked = settings.scanFiles !== false;
  $("mode").value = settings.mode;
  $("backendUrl").value = settings.backendUrl;
  $("token").value = settings.token;

  const status = $("status");
  status.className = "status " + (backend.ok ? "ok" : "bad");
  status.textContent = backend.ok ? "Backend raggiungibile" : "Backend NON raggiungibile (" + (backend.error || "errore") + ")";

  const parts = Object.entries(stats.entities).map(([type, n]) => `${n} ${type}`);
  $("stats").textContent = stats.count ? `In questa scheda: ${stats.count} sostituzioni (${parts.join(", ")})` : "Nessuna sostituzione in questa scheda.";

  // Firefox grants site access to MV3 extensions only on user consent (often off for temporary installs).
  if (tab && /^https:/.test(tab.url || "")) {
    const origin = new URL(tab.url).origin + "/*";
    const granted = await browser.permissions.contains({ origins: [origin] });
    $("perm").hidden = granted;
    $("grant").onclick = async () => {
      const ok = await browser.permissions.request({ origins: [origin] });
      if (ok) { $("perm").hidden = true; $("stats").textContent = "Accesso concesso: ricarica la pagina del sito."; }
    };
  }

  $("save").onclick = async () => {
    const disabled = new Set(settings.disabledHosts);
    if (host) { if ($("siteEnabled").checked) disabled.delete(host); else disabled.add(host); }
    await browser.storage.local.set({
      enabled: $("enabled").checked,
      failClosed: $("failClosed").checked,
      scanFiles: $("scanFiles").checked,
      mode: $("mode").value,
      backendUrl: $("backendUrl").value.trim() || "http://127.0.0.1:3000",
      token: $("token").value,
      disabledHosts: [...disabled]
    });
    window.close();
  };
}
load();
