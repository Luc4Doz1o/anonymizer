/* Runs in the PAGE world (manifest "world": "MAIN") at document_start.
 * Wraps fetch / XMLHttpRequest.send / WebSocket.send so that outgoing request bodies are
 * anonymized before they leave the browser. It has no extension APIs: it talks to the isolated
 * content script (content/isolated.js) through window.postMessage.
 */
(function () {
  "use strict";
  if (window.__anonHookInstalled) return;
  window.__anonHookInstalled = true;

  const Payload = window.__AnonPayload;
  const origFetch = window.fetch;
  const origXhrSend = XMLHttpRequest.prototype.send;
  const origXhrOpen = XMLHttpRequest.prototype.open;
  const origWsSend = WebSocket.prototype.send;
  const CHANNEL = "__anonymizer__";
  const pending = new Map();
  let seq = 0;

  window.addEventListener("message", (event) => {
    const data = event.data;
    if (event.source !== window || !data || data.channel !== CHANNEL || data.dir !== "res") return;
    const entry = pending.get(data.id);
    if (!entry) return;
    pending.delete(data.id);
    if (data.error) entry.reject(new Error(data.error));
    else entry.resolve(data);
  });

  function ask(texts) {
    return new Promise((resolve, reject) => {
      const id = ++seq;
      const timer = setTimeout(() => {
        pending.delete(id);
        reject(new Error("Anonymizer: timeout del backend"));
      }, 25000);
      pending.set(id, {
        resolve: (value) => { clearTimeout(timer); resolve(value); },
        reject: (error) => { clearTimeout(timer); reject(error); }
      });
      window.postMessage({ channel: CHANNEL, dir: "req", id, texts }, "*");
    });
  }

  const SCAN_EXT = /\.(docx|pptx|xlsx|doc|ppt|xls|txt|md|markdown|csv|tsv)$/i;

  /** Documents carried by a request body (FormData parts or a bare File). */
  function scannableFiles(body) {
    const files = [];
    try {
      if (typeof File !== "undefined" && body instanceof File) files.push(body);
      else if (typeof FormData !== "undefined" && body instanceof FormData) {
        for (const value of body.values()) if (typeof File !== "undefined" && value instanceof File) files.push(value);
      }
    } catch { /* exotic body: ignore */ }
    return files.filter((file) => SCAN_EXT.test(file.name || ""));
  }

  /** Resolves with the names of files that must NOT leave the browser (empty = allowed). */
  function askScan(files) {
    return new Promise((resolve, reject) => {
      const id = ++seq;
      const timer = setTimeout(() => {
        pending.delete(id);
        reject(new Error("Anonymizer: timeout della scansione file"));
      }, 100000);
      pending.set(id, {
        resolve: (value) => { clearTimeout(timer); resolve(value); },
        reject: (error) => { clearTimeout(timer); reject(error); }
      });
      window.postMessage({ channel: CHANNEL, dir: "scan-req", id, files }, "*");
    });
  }

  /** Throws when the body carries a document with confidential data (or cannot be verified). */
  async function assertFilesAllowed(body) {
    const files = scannableFiles(body);
    if (!files.length) return;
    const response = await askScan(files);
    if (response.error) throw new Error(response.error);
    if (response.blocked && response.blocked.length) {
      throw new TypeError("Prompt Anonymizer: caricamento bloccato (il file contiene dati confidenziali).");
    }
  }

  /** Returns null when the extension is disabled for this page (pass-through). */
  async function anonymizeBatch(texts) {
    const response = await ask(texts);
    if (response.disabled) return null;
    return response.results;
  }

  async function transform(body, contentType) {
    let disabled = false;
    const outcome = await Payload.transformBody(body, contentType, async (texts) => {
      const results = await anonymizeBatch(texts);
      if (results === null) {
        disabled = true;
        return texts.map((text) => ({ text, replacements: [] }));
      }
      return results;
    });
    if (!disabled && outcome.changed) {
      window.postMessage({ channel: CHANNEL, dir: "notify", count: outcome.count, entities: outcome.entities, where: "request" }, "*");
    }
    return outcome;
  }

  function reportFailure(error) {
    window.postMessage({ channel: CHANNEL, dir: "failure", message: String((error && error.message) || error) }, "*");
  }

  // ---- fetch ---------------------------------------------------------------------------------
  window.fetch = async function anonymizedFetch(input, init) {
    let method = "GET";
    let url = "";
    try {
      const isRequest = typeof Request !== "undefined" && input instanceof Request;
      method = String((init && init.method) || (isRequest ? input.method : "GET")).toUpperCase();
      url = isRequest ? input.url : String(input);
      if (method !== "GET" && method !== "HEAD" && init && init.body !== undefined) {
        await assertFilesAllowed(init.body);
      }
      if (method === "GET" || method === "HEAD" || !Payload.shouldInspectUrl(url, location.origin)) {
        return origFetch.call(this, input, init);
      }

      let body = init && init.body !== undefined ? init.body : undefined;
      let headers = (init && init.headers) || (isRequest ? input.headers : undefined);
      let fromRequestObject = false;
      if (body === undefined && isRequest) {
        body = await input.clone().text();
        fromRequestObject = true;
      }
      const contentType = headers ? new Headers(headers).get("content-type") || "" : "";
      if (typeof body === "string" || body instanceof URLSearchParams) {
        const outcome = await transform(body, contentType);
        if (outcome.changed) {
          if (fromRequestObject) input = new Request(input.clone(), { body: outcome.body });
          else init = { ...(init || {}), body: outcome.body };
        }
      }
    } catch (error) {
      if (error && error.name === "TypeError" && /caricamento bloccato/.test(error.message)) throw error;
      if (await shouldBlock()) {
        reportFailure(error);
        throw new TypeError("Prompt Anonymizer: invio bloccato (backend non raggiungibile).");
      }
    }
    return origFetch.call(this, input, init);
  };

  // ---- XMLHttpRequest ------------------------------------------------------------------------
  XMLHttpRequest.prototype.open = function (method, url) {
    this.__anonMeta = { method: String(method).toUpperCase(), url: String(url) };
    return origXhrOpen.apply(this, arguments);
  };
  XMLHttpRequest.prototype.send = function (body) {
    const meta = this.__anonMeta;
    if (meta && meta.method !== "GET" && meta.method !== "HEAD" && scannableFiles(body).length) {
      const xhr = this;
      assertFilesAllowed(body)
        .then(() => origXhrSend.call(xhr, body))
        .catch(async (error) => {
          const blockedByContent = error && error.name === "TypeError" && /caricamento bloccato/.test(error.message);
          if (blockedByContent || await shouldBlock()) {
            if (!blockedByContent) reportFailure(error);
            xhr.abort();
            xhr.dispatchEvent(new ProgressEvent("error"));
          } else {
            origXhrSend.call(xhr, body);
          }
        });
      return;
    }
    if (!meta || meta.method === "GET" || meta.method === "HEAD" || typeof body !== "string" ||
        !Payload.shouldInspectUrl(meta.url, location.origin)) {
      return origXhrSend.call(this, body);
    }
    const xhr = this;
    const contentType = xhr.__anonContentType || "";
    transform(body, contentType)
      .then((outcome) => origXhrSend.call(xhr, outcome.changed ? outcome.body : body))
      .catch(async (error) => {
        if (await shouldBlock()) {
          reportFailure(error);
          xhr.abort();
        } else {
          origXhrSend.call(xhr, body);
        }
      });
  };
  const origSetHeader = XMLHttpRequest.prototype.setRequestHeader;
  XMLHttpRequest.prototype.setRequestHeader = function (name, value) {
    if (String(name).toLowerCase() === "content-type") this.__anonContentType = String(value);
    return origSetHeader.apply(this, arguments);
  };

  // ---- WebSocket (e.g. Copilot) --------------------------------------------------------------
  WebSocket.prototype.send = function (data) {
    const inspect = typeof data === "string" && this.readyState === WebSocket.OPEN &&
      Payload.shouldInspectUrl(this.url.replace(/^ws/, "http"), location.origin);
    if (!inspect && !this.__anonQueue) return origWsSend.call(this, data);
    return queueSend(this, data, inspect);
  };
  // Sends are chained per socket so that async anonymization never reorders messages.
  function queueSend(socket, data, inspect) {
    const previous = socket.__anonQueue || Promise.resolve();
    socket.__anonQueue = previous
      .then(async () => {
        let outgoing = data;
        if (inspect) {
          try {
            const outcome = await transform(data, "application/json");
            if (outcome.changed) outgoing = outcome.body;
          } catch (error) {
            if (await shouldBlock()) {
              reportFailure(error);
              return;
            }
          }
        }
        if (socket.readyState === WebSocket.OPEN) origWsSend.call(socket, outgoing);
      })
      .catch(() => {});
  }

  async function shouldBlock() {
    try {
      const response = await ask([]);
      return response.failClosed !== false;
    } catch {
      return true; // cannot even reach the isolated script: fail closed
    }
  }
})();
