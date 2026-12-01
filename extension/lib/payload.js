/* Payload transformer: finds natural-language strings inside request bodies (JSON, nested JSON
 * strings, x-www-form-urlencoded such as Google's batchexecute `f.req`, plain text) and
 * rewrites them through an async `anonymizeBatch(texts) -> results` callback.
 *
 * Format-agnostic on purpose: chat sites change their wire format often, so instead of per-site
 * schemas we walk every string leaf and let the (deterministic) backend decide what to replace.
 * If nothing is replaced the original body is returned byte-for-byte untouched.
 */
(function (root) {
  "use strict";

  const SKIP_KEYS =
    /^(id|uuid|guid|model|model_slug|type|role|content_type|timezone|timezone_offset_min|locale|language|lang|status|action|origin|source|version|kind|format|mime_?type|.*_?(id|ids|uuid|token|url|uri|hash|signature|nonce|key)|authorization)$/i;
  const MIN_LEN = 5;
  const MAX_DEPTH = 40;
  const UUID_OR_TOKEN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$|^[A-Za-z0-9_\-+/=]{40,}$/;
  const URL_ONLY = /^(?:https?:\/\/|\/)\S+$/;

  function isCandidate(text, key) {
    if (typeof text !== "string" || text.length < MIN_LEN) return false;
    if (key && SKIP_KEYS.test(key)) return false;
    const trimmed = text.trim();
    if (UUID_OR_TOKEN.test(trimmed) || URL_ONLY.test(trimmed)) return false;
    return /[A-Za-zÀ-ÿ0-9]/.test(trimmed);
  }

  function tryParseJson(text) {
    const t = text.trim();
    const first = t[0];
    const last = t[t.length - 1];
    if (!((first === "{" && last === "}") || (first === "[" && last === "]"))) return undefined;
    try {
      return JSON.parse(t);
    } catch {
      return undefined;
    }
  }

  /** Collect string leaves. Each leaf: {text, set(newText)}. `finalizers` re-serialize nested JSON. */
  function collect(node, key, leaves, finalizers, depth) {
    if (depth > MAX_DEPTH || node === null || typeof node !== "object") return;
    const keys = Array.isArray(node) ? node.keys() : Object.keys(node);
    for (const k of keys) {
      const value = node[k];
      const keyName = Array.isArray(node) ? key : k;
      if (typeof value === "string") {
        const nested = tryParseJson(value);
        if (nested !== undefined && typeof nested === "object") {
          const before = leaves.length;
          collect(nested, keyName, leaves, finalizers, depth + 1);
          if (leaves.length > before) {
            finalizers.push({ leafFrom: before, leafTo: leaves.length, apply: () => { node[k] = JSON.stringify(nested); } });
          }
        } else if (isCandidate(value, keyName)) {
          leaves.push({ text: value, set: (next) => { node[k] = next; } });
        }
      } else if (value && typeof value === "object") {
        collect(value, keyName, leaves, finalizers, depth + 1);
      }
    }
  }

  async function rewrite(leaves, finalizers, anonymizeBatch) {
    if (!leaves.length) return { changed: false, count: 0, entities: {} };
    const results = await anonymizeBatch(leaves.map((leaf) => leaf.text));
    let count = 0;
    const entities = {};
    const changedLeaf = new Array(leaves.length).fill(false);
    results.forEach((result, index) => {
      if (result && result.replacements && result.replacements.length && result.text !== leaves[index].text) {
        leaves[index].set(result.text);
        changedLeaf[index] = true;
        for (const rep of result.replacements) {
          count += 1;
          entities[rep.entity_type] = (entities[rep.entity_type] || 0) + 1;
        }
      }
    });
    for (const fin of finalizers) {
      if (changedLeaf.slice(fin.leafFrom, fin.leafTo).some(Boolean)) fin.apply();
    }
    return { changed: count > 0, count, entities };
  }

  /**
   * @param {string|URLSearchParams} body
   * @param {string} contentType
   * @param {(texts:string[])=>Promise<{text:string,replacements:object[]}[]>} anonymizeBatch
   * @returns {Promise<{body:any, changed:boolean, count:number, entities:object}>}
   */
  async function transformBody(body, contentType, anonymizeBatch) {
    const ct = (contentType || "").toLowerCase();
    const unchanged = { body, changed: false, count: 0, entities: {} };

    if (body instanceof URLSearchParams || (typeof body === "string" && ct.includes("x-www-form-urlencoded"))) {
      const params = body instanceof URLSearchParams ? new URLSearchParams(body) : new URLSearchParams(body);
      const leaves = [];
      const finalizers = [];
      const holder = {};
      for (const [name, value] of params.entries()) holder[name] = value;
      collect(holder, null, leaves, finalizers, 0);
      const outcome = await rewrite(leaves, finalizers, anonymizeBatch);
      if (!outcome.changed) return unchanged;
      for (const [name, value] of Object.entries(holder)) params.set(name, value);
      return { ...outcome, body: body instanceof URLSearchParams ? params : params.toString() };
    }

    if (typeof body !== "string") return unchanged;

    const parsed = tryParseJson(body);
    if (parsed !== undefined) {
      const leaves = [];
      const finalizers = [];
      collect({ root: parsed }, null, leaves, finalizers, 0);
      const outcome = await rewrite(leaves, finalizers, anonymizeBatch);
      return outcome.changed ? { ...outcome, body: JSON.stringify(parsed) } : unchanged;
    }

    if (ct.includes("json") || !ct || ct.startsWith("text/")) {
      if (isCandidate(body, null)) {
        const leaf = { text: body, set: (next) => { leaf.next = next; } };
        const outcome = await rewrite([leaf], [], anonymizeBatch);
        if (outcome.changed) return { ...outcome, body: leaf.next };
      }
    }
    return unchanged;
  }

  const TELEMETRY = /(telemetry|analytics|rgstr|sentry|statsig|datadog|collect|metrics|gtag|segment|beacon|\/log(?:s|ging)?(?:\/|\?|$)|\/ces\/|\/track)/i;
  function shouldInspectUrl(url, pageOrigin) {
    try {
      const u = new URL(url, pageOrigin);
      if (TELEMETRY.test(u.pathname + u.search)) return false;
      const host = u.hostname;
      const pageHost = new URL(pageOrigin).hostname;
      const base = (h) => h.split(".").slice(-2).join(".");
      return host === pageHost || base(host) === base(pageHost) || /(^|\.)((microsoft|openai|anthropic|google|office|x)\.com|cloud\.microsoft)$/.test(host);
    } catch {
      return false;
    }
  }

  const api = { transformBody, shouldInspectUrl, isCandidate };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.__AnonPayload = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
