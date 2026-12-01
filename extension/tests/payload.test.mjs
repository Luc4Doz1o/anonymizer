import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { transformBody, shouldInspectUrl } = require("../lib/payload.js");

// Fake backend: replaces the literal "Mario Rossi" and any e-mail.
async function fake(texts) {
  return texts.map((text) => {
    const replacements = [];
    let out = text.replace(/Mario Rossi/g, () => { replacements.push({ entity_type: "PERSONA" }); return "[PERSONA_1]"; });
    out = out.replace(/\S+@\S+\.\w+/g, () => { replacements.push({ entity_type: "EMAIL" }); return "[EMAIL_1]"; });
    return { text: out, replacements };
  });
}

test("ChatGPT-like JSON body", async () => {
  const body = JSON.stringify({
    action: "next",
    messages: [{ id: "6f1c1c1e-1111-4222-8333-944455556666", author: { role: "user" }, content: { content_type: "text", parts: ["Scrivi a Mario Rossi mario@x.it"] } }],
    model: "Mario Rossi"
  });
  const out = await transformBody(body, "application/json", fake);
  const parsed = JSON.parse(out.body);
  assert.equal(parsed.messages[0].content.parts[0], "Scrivi a [PERSONA_1] [EMAIL_1]");
  assert.equal(parsed.model, "Mario Rossi", "skipped key must stay untouched");
  assert.equal(parsed.messages[0].id, "6f1c1c1e-1111-4222-8333-944455556666");
  assert.equal(out.count, 2);
});

test("unchanged body is returned byte-identical", async () => {
  const body = '{"a":  "niente di sensibile qui"}';
  const out = await transformBody(body, "application/json", fake);
  assert.equal(out.changed, false);
  assert.equal(out.body, body);
});

test("Google batchexecute f.req (nested JSON in urlencoded)", async () => {
  const inner = JSON.stringify([null, JSON.stringify([["Chiedi di Mario Rossi"], null, "wXbhsf"])]);
  const body = "f.req=" + encodeURIComponent(JSON.stringify([[["xyz", inner, null, "generic"]]])) + "&at=AbCdEf";
  const out = await transformBody(body, "application/x-www-form-urlencoded;charset=UTF-8", fake);
  assert.equal(out.changed, true);
  const params = new URLSearchParams(out.body);
  assert.ok(params.get("f.req").includes("[PERSONA_1]"));
  assert.ok(!params.get("f.req").includes("Mario Rossi"));
  assert.equal(params.get("at"), "AbCdEf");
  // still valid nested JSON
  assert.doesNotThrow(() => JSON.parse(params.get("f.req")));
});

test("WebSocket-style JSON frame (Copilot)", async () => {
  const frame = JSON.stringify({ event: "send", content: [{ type: "text", text: "Sono Mario Rossi" }] });
  const out = await transformBody(frame, "application/json", fake);
  assert.equal(JSON.parse(out.body).content[0].text, "Sono [PERSONA_1]");
});

test("plain text body", async () => {
  const out = await transformBody("ciao Mario Rossi come stai", "text/plain", fake);
  assert.equal(out.body, "ciao [PERSONA_1] come stai");
});

test("URL filter skips telemetry and third-party hosts", () => {
  assert.equal(shouldInspectUrl("/backend-api/conversation", "https://chatgpt.com"), true);
  assert.equal(shouldInspectUrl("https://chatgpt.com/ces/v1/t", "https://chatgpt.com"), false);
  assert.equal(shouldInspectUrl("https://evil.example/collect", "https://chatgpt.com"), false);
  assert.equal(shouldInspectUrl("https://api.anthropic.com/x", "https://claude.ai"), true);
});
