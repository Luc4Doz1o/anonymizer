/* Isolated-world content script.
 *  1. Bridge: page-world hook (main_hook.js) <-> background page (window.postMessage <-> runtime messages)
 *  2. On-screen layer: watches the chat composer (textarea / contenteditable), replaces matched
 *     strings in the visible input shortly after typing stops, and again right before submit
 *     (Enter / send button), so the user sees exactly what will be sent.
 *  3. Small toast (shadow DOM) telling what was replaced, or that sending was blocked.
 *  4. File layer: documents picked / dropped / pasted into the page (docx pptx xlsx doc ppt xls
 *     txt md csv) are scanned by the backend; if they hold confidential data the upload is
 *     aborted and an alert is shown. Detect-only for now: files are never rewritten.
 */
(function () {
  "use strict";
  const CHANNEL = "__anonymizer__";
  const DEBOUNCE_MS = 700;

  // One pseudonym session per tab so [PERSONA_1] stays [PERSONA_1] across the whole chat.
  let sessionId = sessionStorage.getItem("__anon_sid");
  if (!sessionId) {
    sessionId = crypto.randomUUID();
    sessionStorage.setItem("__anon_sid", sessionId);
  }

  async function anonymize(texts) {
    return browser.runtime.sendMessage({ type: "anonymize", texts, sessionId });
  }

  // ---- 1. bridge -----------------------------------------------------------------------------
  window.addEventListener("message", async (event) => {
    const data = event.data;
    if (event.source !== window || !data || data.channel !== CHANNEL) return;
    if (data.dir === "req") {
      let reply;
      try {
        const answer = await anonymize(data.texts);
        if (answer && answer.error) reply = { error: answer.error, failClosed: answer.failClosed };
        else reply = answer || { disabled: true };
      } catch (error) {
        reply = { error: String(error && error.message ? error.message : error) };
      }
      window.postMessage({ channel: CHANNEL, dir: "res", id: data.id, ...reply }, "*");
    } else if (data.dir === "scan-req") {
      // request layer asks whether these files may leave the browser
      let reply;
      try {
        const outcome = await evaluate(Array.from(data.files || []));
        if (outcome.blocked.length) alertBlocked(outcome.blocked);
        reply = { blocked: outcome.blocked.map((b) => b.name) };
      } catch (error) {
        reply = { error: String(error && error.message ? error.message : error) };
      }
      window.postMessage({ channel: CHANNEL, dir: "res", id: data.id, ...reply }, "*");
    } else if (data.dir === "notify") {
      browser.runtime.sendMessage({ type: "stats", count: data.count, entities: data.entities });
      toast(summary(data.entities, data.count, "nella richiesta"), "ok");
    } else if (data.dir === "failure") {
      toast("Invio bloccato: backend di anonimizzazione non raggiungibile. Avvia il server (npm start) o disattiva il blocco dal popup.", "error", true);
    }
  });

  // ---- 3. toast ------------------------------------------------------------------------------
  let toastHost = null;
  let toastTimer = null;
  function toast(text, kind, sticky) {
    if (!document.documentElement) return;
    if (!toastHost) {
      toastHost = document.createElement("div");
      toastHost.style.cssText = "all:initial;position:fixed;top:16px;right:16px;z-index:2147483647;";
      const root = toastHost.attachShadow({ mode: "closed" });
      const box = document.createElement("div");
      box.id = "box";
      root.innerHTML = `<style>
        #box{font:13px/1.4 system-ui,sans-serif;max-width:340px;padding:10px 14px;border-radius:10px;
        color:#fff;box-shadow:0 6px 24px rgba(0,0,0,.3);display:none;background:#0f3d3e}
        #box.error{background:#8a1c1c}
        #box.block{background:#8a1c1c;max-width:440px;font-size:14px;padding:14px 18px;border:2px solid #fff;cursor:pointer}
      </style>`;
      root.appendChild(box);
      toastHost.__box = box;
      document.documentElement.appendChild(toastHost);
    }
    const box = toastHost.__box;
    box.textContent = (kind === "block" ? "⛔ " : "\u{1F6E1} ") + text;
    box.className = kind === "error" || kind === "block" ? kind : "";
    box.style.display = "block";
    box.onclick = () => { box.style.display = "none"; };
    clearTimeout(toastTimer);
    if (!sticky) toastTimer = setTimeout(() => { box.style.display = "none"; }, 4500);
  }

  function hideToast() {
    if (toastHost && toastHost.__box) toastHost.__box.style.display = "none";
  }

  function summary(entities, count, where) {
    const parts = Object.entries(entities || {}).map(([type, n]) => `${n} ${type}`);
    return `${count} ${count === 1 ? "dato sostituito" : "dati sostituiti"} ${where} (${parts.join(", ")})`;
  }

  // ---- 4. file layer -------------------------------------------------------------------------
  const SCAN_EXT = /\.(docx|pptx|xlsx|doc|ppt|xls|txt|md|markdown|csv|tsv)$/i;
  const isScannable = (file) => !!file && typeof file.name === "string" && SCAN_EXT.test(file.name);
  const verdicts = new Map(); // "name|size|mtime" -> Promise<verdict>
  const cleanFiles = new WeakSet(); // File objects already approved (no need to hold the event)
  let fileBypass = false;

  function fileKey(file) { return `${file.name}|${file.size}|${file.lastModified}`; }

  function readAsDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(reader.error || new Error("Lettura del file non riuscita."));
      reader.readAsDataURL(file);
    });
  }

  /** -> {name, block, reason?, counts?, total?, disabled?, retry?} */
  async function scanOne(file) {
    if (file.size === 0) return { name: file.name, block: false };
    const answer = await browser.runtime.sendMessage({ type: "scan-file", name: file.name, dataUrl: await readAsDataUrl(file) });
    if (!answer || answer.disabled) return { name: file.name, block: false, disabled: true };
    if (answer.error) {
      return { name: file.name, block: answer.failClosed !== false, reason: "error", detail: answer.error, retry: true };
    }
    const result = answer.result || {};
    if (result.status === "unreadable") {
      return { name: file.name, block: true, reason: "unreadable", detail: result.reason };
    }
    if (result.sensitive) {
      return { name: file.name, block: true, reason: "sensitive", counts: result.counts_by_entity, total: result.total };
    }
    if (result.truncated) {
      return { name: file.name, block: true, reason: "unreadable", detail: "file troppo grande per un'analisi completa" };
    }
    return { name: file.name, block: false };
  }

  function verdictFor(file) {
    const key = fileKey(file);
    let promise = verdicts.get(key);
    if (!promise) {
      promise = scanOne(file).catch((error) => ({
        name: file.name, block: true, reason: "error", detail: String((error && error.message) || error), retry: true
      }));
      verdicts.set(key, promise);
      if (verdicts.size > 100) verdicts.delete(verdicts.keys().next().value);
      promise.then((v) => { if (v.retry || v.disabled) verdicts.delete(key); });
    }
    return promise;
  }

  /** @returns {Promise<{blocked: object[]}>} */
  async function evaluate(files) {
    const list = files.filter(isScannable);
    if (!list.length) return { blocked: [] };
    const results = await Promise.all(list.map(verdictFor));
    return { blocked: results.filter((v) => v.block) };
  }

  function alertBlocked(blocked) {
    const parts = blocked.map((v) => {
      if (v.reason === "sensitive") {
        const kinds = Object.entries(v.counts || {}).map(([type, n]) => `${n} ${type}`).join(", ");
        return `«${v.name}» contiene dati confidenziali (${kinds})`;
      }
      if (v.reason === "unreadable") return `«${v.name}» non analizzabile (${v.detail || "formato non leggibile"})`;
      return `«${v.name}» non verificabile: backend di anonimizzazione non raggiungibile`;
    });
    toast(`ATTENZIONE – caricamento annullato: ${parts.join("; ")}. Rimuovi i dati personali e riprova. (clic per chiudere)`, "block", true);
  }

  async function guardFiles(files, onAllowed, onBlocked) {
    const outcome = await evaluate(files);
    if (outcome.blocked.length) {
      alertBlocked(outcome.blocked);
      if (onBlocked) onBlocked();
    } else {
      hideToast();
      files.filter(isScannable).forEach((f) => cleanFiles.add(f));
      onAllowed();
    }
  }

  /** True when some scannable file has not been approved yet, so the event must be held. */
  function needsGuard(files) {
    const list = files.filter(isScannable);
    return list.length > 0 && !list.every((f) => cleanFiles.has(f));
  }

  function onFileInput(event) {
    const input = event.target;
    if (fileBypass || !input || input.tagName !== "INPUT" || input.type !== "file") return;
    const files = Array.from(input.files || []);
    if (!needsGuard(files)) return;
    event.stopImmediatePropagation();
    guardFiles(
      files,
      () => {
        fileBypass = true;
        try { input.dispatchEvent(new Event(event.type, { bubbles: true, cancelable: event.cancelable })); }
        finally { fileBypass = false; }
      },
      () => { try { input.value = ""; } catch { /* ignore */ } }
    );
  }
  window.addEventListener("change", onFileInput, true);
  window.addEventListener("input", onFileInput, true);

  function replayWithFiles(event, files, build) {
    try {
      const transfer = new DataTransfer();
      files.forEach((f) => transfer.items.add(f));
      fileBypass = true;
      try { event.target.dispatchEvent(build(transfer)); } finally { fileBypass = false; }
    } catch {
      // Could not replay the event: the files are approved, so the user's next attempt passes.
      toast("File verificato (nessun dato confidenziale): ripeti l'operazione di caricamento.", "ok");
    }
  }

  /** We swallowed the real `drop`, so the page never learns the drag is over and keeps its
   *  "drop files here" overlay (and a locked composer). Tell it: dragleave/dragend for counter-based
   *  overlays, plus a drop carrying NO files, which every drop handler treats as "reset, nothing to add". */
  function endDragForPage(event) {
    const target = event.target && event.target.isConnected ? event.target : document.body;
    fileBypass = true;
    try {
      const coords = { clientX: event.clientX, clientY: event.clientY, screenX: event.screenX, screenY: event.screenY };
      for (const type of ["dragleave", "dragend", "drop"]) {
        try {
          target.dispatchEvent(new DragEvent(type, {
            bubbles: true, cancelable: true, composed: true, dataTransfer: new DataTransfer(), ...coords
          }));
        } catch { /* keep going: best effort */ }
      }
    } finally {
      fileBypass = false;
    }
  }

  window.addEventListener("drop", (event) => {
    if (fileBypass) return;
    const files = Array.from((event.dataTransfer && event.dataTransfer.files) || []);
    if (!needsGuard(files)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    toast("Analisi del file in corso…", "ok", true);
    guardFiles(
      files,
      () => {
        replayWithFiles(event, files, (dt) => new DragEvent("drop", {
          bubbles: true, cancelable: true, composed: true, dataTransfer: dt,
          clientX: event.clientX, clientY: event.clientY, screenX: event.screenX, screenY: event.screenY
        }));
      },
      () => endDragForPage(event)
    ).catch(() => endDragForPage(event));
  }, true);

  window.addEventListener("paste", (event) => {
    if (fileBypass) return;
    const files = Array.from((event.clipboardData && event.clipboardData.files) || []);
    if (!needsGuard(files)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    guardFiles(files, () => {
      replayWithFiles(event, files, (dt) => new ClipboardEvent("paste", {
        bubbles: true, cancelable: true, composed: true, clipboardData: dt
      }));
    });
  }, true);

  // ---- 2. composer layer ---------------------------------------------------------------------
  const COMPOSER =
    'textarea, input[type="text"], input:not([type]), [contenteditable="true"], [contenteditable="plaintext-only"], [role="textbox"]';
  const state = new WeakMap(); // element -> {timer, lastChecked, busy}
  let bypass = false;

  function composerOf(target) {
    return target && target.closest ? target.closest(COMPOSER) : null;
  }
  function stateOf(el) {
    let s = state.get(el);
    if (!s) { s = { timer: null, lastChecked: null, busy: null }; state.set(el, s); }
    return s;
  }
  function isTextarea(el) { return el.tagName === "TEXTAREA" || el.tagName === "INPUT"; }

  function textNodesOf(el) {
    const nodes = [];
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (node.data.trim().length >= 5) nodes.push(node);
    }
    return nodes;
  }
  function signature(el) {
    return isTextarea(el) ? el.value : textNodesOf(el).map((n) => n.data).join("\u0000");
  }

  function setNativeValue(el, value) {
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  }

  function replaceInEditable(el, original, placeholder) {
    for (const node of textNodesOf(el)) {
      const index = node.data.indexOf(original);
      if (index === -1) continue;
      const range = document.createRange();
      range.setStart(node, index);
      range.setEnd(node, index + original.length);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      // execCommand goes through the editor's own input pipeline (ProseMirror, Lexical, ...)
      if (!document.execCommand("insertText", false, placeholder)) {
        node.data = node.data.slice(0, index) + placeholder + node.data.slice(index + original.length);
        el.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertText", data: placeholder }));
      }
      return true;
    }
    return false;
  }

  async function processComposer(el) {
    const s = stateOf(el);
    if (s.busy) return s.busy;
    const run = async () => {
      try {
        const before = signature(el);
        if (!before || before === s.lastChecked) return;
        const nodes = isTextarea(el) ? null : textNodesOf(el);
        const texts = isTextarea(el) ? [el.value] : nodes.map((n) => n.data);
        const answer = await anonymize(texts);
        if (!answer || answer.disabled) { s.lastChecked = before; return; }
        if (answer.error) {
          if (answer.failClosed !== false) {
            toast("Backend di anonimizzazione non raggiungibile: il prompt NON viene inviato.", "error", true);
            throw new Error(answer.error);
          }
          s.lastChecked = before; // user chose fail-open: let it through
          return;
        }
        if (signature(el) !== before) return; // user kept typing: next debounce will catch up

        const entities = {};
        let count = 0;
        if (isTextarea(el)) {
          const result = answer.results[0];
          if (result.replacements.length) {
            const caretFromEnd = el.value.length - (el.selectionEnd ?? el.value.length);
            setNativeValue(el, result.text);
            const pos = Math.max(0, result.text.length - caretFromEnd);
            el.setSelectionRange(pos, pos);
            result.replacements.forEach((r) => { count++; entities[r.entity_type] = (entities[r.entity_type] || 0) + 1; });
          }
        } else {
          answer.results.forEach((result, i) => {
            const source = texts[i];
            // descending offsets, but we re-search the node text each time (robust to DOM churn)
            [...result.replacements].sort((a, b) => b.start - a.start).forEach((r) => {
              if (replaceInEditable(el, source.slice(r.start, r.end), r.placeholder)) {
                count++;
                entities[r.entity_type] = (entities[r.entity_type] || 0) + 1;
              }
            });
          });
        }
        s.lastChecked = signature(el);
        if (count) {
          browser.runtime.sendMessage({ type: "stats", count, entities });
          toast(summary(entities, count, "nel prompt"), "ok");
        }
      } catch (error) {
        throw error;
      }
    };
    // .finally() runs asynchronously, i.e. after s.busy is assigned (a sync `finally` inside the
    // async body would clear it BEFORE assignment on early return and leave it stuck forever).
    s.busy = run().finally(() => { s.busy = null; });
    return s.busy;
  }

  function schedule(el) {
    const s = stateOf(el);
    clearTimeout(s.timer);
    s.timer = setTimeout(() => processComposer(el).catch(() => {}), DEBOUNCE_MS);
  }

  document.addEventListener("input", (event) => {
    if (bypass) return;
    const el = composerOf(event.target);
    if (el) schedule(el);
  }, true);

  // Rich editors (ProseMirror, Lexical, ...) swallow paste/drop and update the DOM without a
  // native `input` event, so also watch the composer's DOM and the paste/drop events.
  // One observer on the whole document, filtered to composers: no dependency on focus events.
  const domObserver = new MutationObserver((records) => {
    if (bypass) return;
    const seen = new Set();
    for (const record of records) {
      const node = record.target.nodeType === 1 ? record.target : record.target.parentElement;
      const el = composerOf(node);
      if (el && !isTextarea(el) && !seen.has(el)) { seen.add(el); schedule(el); }
    }
  });
  domObserver.observe(document, { childList: true, characterData: true, subtree: true });
  for (const type of ["paste", "drop", "cut"]) {
    document.addEventListener(type, (event) => {
      const el = composerOf(event.target);
      if (el) setTimeout(() => schedule(el), 50);
    }, true);
  }

  function isDirty(el) {
    const s = stateOf(el);
    const sig = signature(el);
    return !!sig && sig !== s.lastChecked;
  }

  // Enter => make sure the visible prompt is anonymized first, then let the site submit.
  document.addEventListener("keydown", (event) => {
    if (bypass || event.key !== "Enter" || event.shiftKey || event.isComposing) return;
    const el = composerOf(event.target);
    if (!el || !isDirty(el)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    const init = {
      key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true, cancelable: true,
      ctrlKey: event.ctrlKey, metaKey: event.metaKey, altKey: event.altKey
    };
    processComposer(el)
      .catch(() => null)
      .then(() => {
        if (!isDirty(el)) {
          bypass = true;
          try { el.dispatchEvent(new KeyboardEvent("keydown", init)); } finally { bypass = false; }
        }
      });
  }, true);

  // Click on a send/submit button, same idea.
  document.addEventListener("click", (event) => {
    if (bypass || !event.isTrusted) return;
    const button = event.target.closest && event.target.closest("button, [role=button]");
    if (!button) return;
    const scope = button.closest("form") || button.parentElement?.parentElement?.parentElement || document;
    const el = [...scope.querySelectorAll(COMPOSER)].find((c) => isDirty(c));
    if (!el) return;
    const looksLikeSend =
      button.type === "submit" ||
      /send|submit|invia|ask|chiedi/i.test(
        `${button.getAttribute("aria-label") || ""} ${button.getAttribute("data-testid") || ""} ${button.textContent || ""}`
      );
    if (!looksLikeSend) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    processComposer(el)
      .catch(() => null)
      .then(() => {
        if (!isDirty(el)) {
          bypass = true;
          try { button.click(); } finally { bypass = false; }
        }
      });
  }, true);
})();
