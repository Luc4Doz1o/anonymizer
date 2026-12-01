/* Event page: the only place that talks to the local anonymizer backend.
 * Content scripts cannot call http://127.0.0.1 directly on https pages (mixed content / CORS),
 * the background page can thanks to host_permissions.
 */
"use strict";

const DEFAULTS = {
  enabled: true,
  mode: "pseudonymize", // or "anonymize"
  backendUrl: "http://127.0.0.1:3000",
  token: "",
  failClosed: true,
  scanFiles: true, // file uploads: detect confidential data, warn and abort (no rewriting yet)
  disabledHosts: []
};

async function getSettings() {
  const stored = await browser.storage.local.get(DEFAULTS);
  return { ...DEFAULTS, ...stored };
}

function backendBase(settings) {
  const url = new URL(settings.backendUrl);
  // The backend receives raw, un-anonymized text: only ever talk to loopback.
  if (!["127.0.0.1", "localhost", "[::1]"].includes(url.hostname)) {
    throw new Error("Backend non locale rifiutato (solo loopback).");
  }
  return url.origin;
}

async function callBackend(path, payload, settings) {
  const headers = {
    "Content-Type": "application/json",
    "X-Anonymizer-Client": "firefox-extension"
  };
  if (settings.token) headers.Authorization = `Bearer ${settings.token}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 22000);
  try {
    const response = await fetch(backendBase(settings) + path, {
      method: payload ? "POST" : "GET",
      headers,
      body: payload ? JSON.stringify(payload) : undefined,
      signal: controller.signal,
      cache: "no-store"
    });
    if (!response.ok) throw new Error(`Backend HTTP ${response.status}`);
    return await response.json();
  } finally {
    clearTimeout(timer);
  }
}

/** Detect-only scan of an uploaded document. `dataUrl` is the file as a data: URL. */
async function scanFile(name, dataUrl, settings) {
  const blob = await (await fetch(dataUrl)).blob();
  const headers = {
    "Content-Type": "application/octet-stream",
    "X-Anonymizer-Client": "firefox-extension",
    "X-Anonymizer-Filename": encodeURIComponent(name)
  };
  if (settings.token) headers.Authorization = `Bearer ${settings.token}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 95000);
  try {
    const response = await fetch(backendBase(settings) + "/api/text/scan-file", {
      method: "POST", headers, body: blob, signal: controller.signal, cache: "no-store"
    });
    if (!response.ok) throw new Error(`Backend HTTP ${response.status}`);
    return await response.json();
  } finally {
    clearTimeout(timer);
  }
}

const tabStats = new Map(); // tabId -> {count, entities}

function recordStats(tabId, count, entities) {
  if (tabId == null || !count) return;
  const current = tabStats.get(tabId) || { count: 0, entities: {} };
  current.count += count;
  for (const [type, n] of Object.entries(entities || {})) current.entities[type] = (current.entities[type] || 0) + n;
  tabStats.set(tabId, current);
  browser.action.setBadgeText({ tabId, text: String(current.count) });
  browser.action.setBadgeBackgroundColor({ tabId, color: "#0f3d3e" });
}

browser.tabs.onRemoved.addListener((tabId) => tabStats.delete(tabId));
browser.tabs.onUpdated.addListener((tabId, change) => {
  if (change.status === "loading" && change.url) {
    tabStats.delete(tabId);
    browser.action.setBadgeText({ tabId, text: "" });
  }
});

browser.runtime.onMessage.addListener((message, sender) => {
  switch (message && message.type) {
    case "anonymize":
      return (async () => {
        const settings = await getSettings();
        const host = sender.tab ? new URL(sender.tab.url).hostname : "";
        if (!settings.enabled || settings.disabledHosts.includes(host)) return { disabled: true };
        if (!message.texts.length) return { results: [], failClosed: settings.failClosed };
        try {
          const data = await callBackend(
            "/api/text/anonymize",
            { texts: message.texts, mode: settings.mode, sessionId: message.sessionId },
            settings
          );
          return { results: data.results };
        } catch (error) {
          return { error: String(error.message || error), failClosed: settings.failClosed };
        }
      })();
    case "scan-file":
      return (async () => {
        const settings = await getSettings();
        const host = sender.tab ? new URL(sender.tab.url).hostname : "";
        if (!settings.enabled || !settings.scanFiles || settings.disabledHosts.includes(host)) return { disabled: true };
        try {
          return { result: await scanFile(message.name, message.dataUrl, settings) };
        } catch (error) {
          return { error: String(error.message || error), failClosed: settings.failClosed };
        }
      })();
    case "config":
      return getSettings().then((s) => ({
        enabled: s.enabled,
        failClosed: s.failClosed,
        disabled: !s.enabled || s.disabledHosts.includes(sender.tab ? new URL(sender.tab.url).hostname : "")
      }));
    case "stats":
      if (sender.tab) recordStats(sender.tab.id, message.count, message.entities);
      return Promise.resolve({ ok: true });
    case "popup-state":
      return (async () => {
        const settings = await getSettings();
        let backend = { ok: false };
        try {
          backend = await callBackend("/api/text/health", null, settings);
        } catch (error) {
          backend = { ok: false, error: String(error.message || error) };
        }
        return { settings, backend, stats: tabStats.get(message.tabId) || { count: 0, entities: {} } };
      })();
    case "reset-session":
      return getSettings().then((s) => callBackend("/api/text/reset", { sessionId: message.sessionId }, s).catch(() => ({})));
    default:
      return undefined;
  }
});
