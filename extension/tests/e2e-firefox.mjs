/* End-to-end test in a real Firefox (headless) driven over Marionette, no extra dependencies.
 *
 * Prerequisites: Firefox installed, backend running (`npm start`, default http://127.0.0.1:3000).
 * Run:  MOZ_REMOTE_ALLOW_SYSTEM_ACCESS=1 node extension/tests/e2e-firefox.mjs   (env var optional)
 * Env:  FIREFOX_BIN to override the Firefox path.
 *
 * What it does: copies the extension to a temp dir, adds http://127.0.0.1/* to the content-script
 * matches (dev only, the shipped manifest is untouched), serves a fake chat page plus an /echo
 * endpoint on :3112, then checks that the visible prompt AND the outgoing request body are anonymized.
 */
import http from "node:http";
import net from "node:net";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const extSrc = path.resolve(here, "..");
const FIREFOX = process.env.FIREFOX_BIN || "C:/Program Files/Mozilla Firefox/firefox.exe";
const PORT = 3112;
const BACKEND = process.env.BACKEND_URL || "http://127.0.0.1:3000";

// The first request spawns the Python worker (loads spaCy): warm it up so timings below are stable.
let warmed = false;
for (let i = 0; i < 30 && !warmed; i++) {
  try {
    const warm = await fetch(`${BACKEND}/api/text/anonymize`, {
      method: "POST",
      headers: { "content-type": "application/json", "x-anonymizer-client": "firefox-extension" },
      body: JSON.stringify({ texts: ["warm up"], sessionId: "warmup" })
    });
    warmed = warm.ok;
  } catch {
    await new Promise((r) => setTimeout(r, 1000));
  }
}
if (!warmed) {
  console.error(`Backend non raggiungibile su ${BACKEND}: avvialo con "npm start".`);
  process.exit(2);
}

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "anon-e2e-"));
const extDir = path.join(tmp, "ext");
const profile = path.join(tmp, "profile");
fs.mkdirSync(profile);
fs.cpSync(extSrc, extDir, { recursive: true, filter: (src) => !/[\\/](tests|node_modules)([\\/]|$)/.test(src) });
const manifestPath = path.join(extDir, "manifest.json");
const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf-8"));
for (const cs of manifest.content_scripts) cs.matches.push("http://127.0.0.1/*"); // Firefox ignores ports
fs.writeFileSync(manifestPath, JSON.stringify(manifest, null, 1));

let lastBody = null;
const page = `<!doctype html><textarea id=p rows=3 cols=60></textarea><div id=c contenteditable=true style='border:1px solid;min-height:2em'></div><input type=file id=f><button id=s type=submit>Send</button><div id=ov hidden>DROP HERE</div>
<script>let dragDepth=0;const ov=document.getElementById('ov');
addEventListener('dragenter',()=>{dragDepth++;ov.hidden=false});
addEventListener('dragleave',()=>{dragDepth--;if(dragDepth<=0)ov.hidden=true});
addEventListener('drop',(e)=>{e.preventDefault();dragDepth=0;ov.hidden=true;document.documentElement.dataset.dropFiles=(document.documentElement.dataset.dropFiles||'')+(e.dataTransfer?e.dataTransfer.files.length:'x')+','});
window.changes=0;document.getElementById('f').addEventListener('change',()=>window.changes++);
document.documentElement.dataset.hook=String(!!window.__anonHookInstalled);
document.getElementById('s').addEventListener('click',()=>{fetch('/echo',{method:'POST',headers:{'content-type':'application/json'},
body:JSON.stringify({model:'x',messages:[{content:{parts:[document.getElementById('p').value]}}]})})});</script>`;
const server = http
  .createServer((req, res) => {
    if (req.method === "POST") {
      let body = "";
      req.on("data", (d) => (body += d));
      req.on("end", () => { lastBody = body; res.end("ok"); });
    } else {
      res.setHeader("content-type", "text/html");
      res.end(page);
    }
  })
  .listen(PORT, "127.0.0.1");

const ff = spawn(FIREFOX, ["-marionette", "-headless", "-no-remote", "-profile", profile], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

let sock;
for (let i = 0; i < 60 && !sock; i++) {
  try {
    sock = await new Promise((res, rej) => { const s = net.connect(2828, "127.0.0.1", () => res(s)); s.on("error", rej); });
  } catch { await sleep(500); }
}
if (!sock) { cleanup(); throw new Error("Marionette non raggiungibile"); }

let buf = "", id = 0;
const waiters = new Map();
sock.on("data", (d) => {
  buf += d.toString();
  for (;;) {
    const i = buf.indexOf(":");
    if (i < 0) return;
    const n = +buf.slice(0, i);
    if (buf.length < i + 1 + n) return;
    const m = JSON.parse(buf.slice(i + 1, i + 1 + n));
    buf = buf.slice(i + 1 + n);
    if (Array.isArray(m) && m[0] === 1 && waiters.has(m[1])) {
      const w = waiters.get(m[1]);
      waiters.delete(m[1]);
      m[2] ? w.rej(new Error(JSON.stringify(m[2]))) : w.res(m[3]);
    }
  }
});
const cmd = (name, params = {}) => new Promise((res, rej) => {
  const i = ++id;
  waiters.set(i, { res, rej });
  const s = JSON.stringify([0, i, name, params]);
  sock.write(s.length + ":" + s);
});
const js = (script) => cmd("WebDriver:ExecuteScript", { script, args: [] }).then((r) => r.value);

function cleanup() {
  try { ff.kill(); } catch {}
  server.close();
  setTimeout(() => fs.rmSync(tmp, { recursive: true, force: true }), 1500);
}

let failure = null;
try {
  await sleep(1000);
  await cmd("WebDriver:NewSession", {});
  await cmd("Addon:Install", { path: extDir, temporary: true });
  await sleep(3000); // let content scripts register
  await cmd("WebDriver:Navigate", { url: `http://127.0.0.1:${PORT}/` });
  await sleep(1500);

  assert.equal(await js("return document.documentElement.dataset.hook"), "true", "main-world hook not installed");

  // 1. on-screen layer: typing triggers the debounced replacement
  await js(`const t=document.getElementById('p');t.focus();
    t.value='Sono Mario Rossi, CF RSSMRA80A01H501U, soffro di diabete. Mail mario.rossi@email.it';
    t.dispatchEvent(new Event('input',{bubbles:true}));`);
  await sleep(4500);
  const shown = await js("return document.getElementById('p').value");
  console.log("on-screen:", shown);
  for (const original of ["Mario Rossi", "RSSMRA80A01H501U", "diabete", "mario.rossi@email.it"]) {
    assert.ok(!shown.includes(original), `on-screen still contains "${original}"`);
  }
  assert.match(shown, /\[PERSONA_1\].*\[CF_1\].*\[DATO_SALUTE_1\].*\[EMAIL_1\]/);

  // 1b. rich editor: DOM changes with NO input event (what a paste into ProseMirror looks like)
  // regression: an EMPTY composer is processed first (editor mount) and must not wedge later processing
  await js(`const c=document.getElementById('c');c.focus();c.innerHTML='<p><br></p>';`);
  await sleep(1500);
  await js(`document.getElementById('c').innerHTML='<p>Luca Dozio DZOLCU80A01H501X</p>';`);
  await sleep(4500);
  const rich = await js("return document.getElementById('c').innerText");
  console.log("contenteditable:", rich);
  assert.ok(!rich.includes("Dozio") && !rich.includes("DZOLCU80A01H501X"), "contenteditable not anonymized");
  assert.match(rich, /\[PERSONA_\d+\].*\[CF_\d+\]/);

  // 1c. dropping a file with personal data: blocked, and the page must NOT stay in "drag" state
  await js(`const dt=new DataTransfer();
    dt.items.add(new File(['Mario Rossi, CF RSSMRA80A01H501U, soffre di diabete'],'dati.txt',{type:'text/plain'}));
    window.__dt=dt;
    document.body.dispatchEvent(new Event('dragenter',{bubbles:true}));`);
  assert.equal(await js("return document.getElementById('ov').hidden"), false, "test rig: overlay should show on dragenter");
  assert.equal(await js("return window.__dt.files.length"), 1, "test rig: DataTransfer should hold the file");
  await js(`document.body.dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:window.__dt}));`);
  await sleep(6000);
  console.log("drop debug: overlay hidden =", await js("return document.getElementById('ov').hidden"),
    "| page drop calls (files) =", await js("return String(document.documentElement.dataset.dropFiles)"));
  assert.equal(await js("return document.getElementById('ov').hidden"), true, "drop overlay stuck after blocked file");

  // 2. request layer: no input event, so only the fetch hook can anonymize
  await js(`document.getElementById('p').value='Scrivi a luca.bianchi@email.it, IBAN IT60X0542811101000000123456';
    document.getElementById('s').click();`);
  await sleep(5000);
  console.log("request body:", lastBody);
  assert.ok(lastBody, "server received no request");
  assert.ok(!lastBody.includes("luca.bianchi@email.it") && !lastBody.includes("IT60X0542811101000000123456"));
  assert.match(lastBody, /\[EMAIL_2\].*\[IBAN_1\]/);
  assert.ok(lastBody.includes('"model":"x"'), "non-prompt fields must be untouched");
  // 3. file layer: a document with confidential data must be refused (detect-only, no rewrite)
  const pick = (name, text) => js(`const f=document.getElementById('f');const dt=new DataTransfer();
    dt.items.add(new File([${JSON.stringify(text)}],${JSON.stringify(name)},{type:'text/plain'}));
    f.files=dt.files;f.dispatchEvent(new Event('change',{bubbles:true}));`);
  await pick("clienti.csv", "nome;codice fiscale\nMario Rossi;RSSMRA80A01H501U\n");
  await sleep(6000);
  assert.equal(await js("return window.changes"), 0, "page saw the change event of a confidential file");
  assert.equal(await js("return document.getElementById('f').files.length"), 0, "confidential file still attached");
  console.log("file input (confidential): blocked");

  await pick("note.txt", "Domani riunione alle 10 per il progetto di migrazione.");
  await sleep(6000);
  assert.equal(await js("return window.changes"), 1, "clean file was not let through");
  console.log("file input (clean): allowed");

  // 3b. request layer: FormData carrying the same kind of document must never leave the page
  lastBody = null;
  const sent = await js(`const fd=new FormData();
    fd.append('file',new File(['CF RSSMRA80A01H501U IBAN IT60X0542811101000000123456'],'dati.md'));
    return fetch('/echo',{method:'POST',body:fd}).then(()=> 'sent', (e)=> 'blocked:'+e.message);`
  ).catch((e) => "script-error:" + e.message);
  console.log("formdata upload:", sent);
  assert.match(String(sent), /blocked/, "FormData upload with confidential file was not aborted");
  assert.equal(lastBody, null, "server received the confidential file");
  console.log("E2E OK");
} catch (error) {
  failure = error;
  console.error("E2E FAILED:", error.message);
}
await cmd("Marionette:Quit", {}).catch(() => {});
cleanup();
process.exit(failure ? 1 : 0);
