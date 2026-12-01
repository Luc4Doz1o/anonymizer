import express from "express";
import multer from "multer";
import { randomUUID } from "node:crypto";
import { promises as fs } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { spawn } from "node:child_process";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const rootDir = path.resolve(__dirname, "..");
const publicDir = path.join(rootDir, "public");
const jobsDir = path.join(rootDir, "web-runs");

const MAX_FILE_SIZE_BYTES = 20 * 1024 * 1024;
const DEFAULT_PORT = Number.parseInt(process.env.PORT ?? "3000", 10);
const HOST = process.env.HOST || "127.0.0.1";
const TEXT_API_TOKEN = process.env.ANONYMIZER_TEXT_TOKEN || "";
const PYTHON_BIN = process.env.PYTHON_BIN || "python";
const SCAN_TIMEOUT_MS = 90000;
const APP_MODE_DEFAULT = "pseudonymize";
const SUPPORTED_EXTENSIONS = new Set([".docx", ".xlsx", ".pptx", ".txt", ".csv"]);
const MIME_BY_EXTENSION = {
  ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  ".txt": "text/plain; charset=utf-8",
  ".csv": "text/csv; charset=utf-8"
};

await fs.mkdir(jobsDir, { recursive: true });

const storage = multer.diskStorage({
  destination(req, file, cb) {
    cb(null, jobsDir);
  },
  filename(req, file, cb) {
    cb(null, `${randomUUID()}${path.extname(file.originalname).toLowerCase()}`);
  }
});

const upload = multer({
  storage,
  limits: { fileSize: MAX_FILE_SIZE_BYTES }
});

const app = express();

app.use(express.json({ limit: "2mb" }));
app.use("/assets", express.static(path.join(publicDir, "assets")));
app.use("/jobs", express.static(jobsDir));

app.get("/api/health", (req, res) => {
  res.json({
    ok: true,
    node: process.version,
    pythonBin: PYTHON_BIN,
    maxFileSizeBytes: MAX_FILE_SIZE_BYTES,
    supportedExtensions: [...SUPPORTED_EXTENSIONS]
  });
});

app.post("/api/process", (req, res, next) => {
  upload.single("file")(req, res, (error) => {
    if (error instanceof multer.MulterError) {
      if (error.code === "LIMIT_FILE_SIZE") {
        return res.status(413).json({
          error: "Il file supera il limite massimo di 20 MB."
        });
      }
      return res.status(400).json({ error: error.message });
    }
    if (error) {
      return next(error);
    }
    return next();
  });
}, async (req, res, next) => {
  const uploadedFile = req.file;
  const mode = req.body.mode === "anonymize" ? "anonymize" : APP_MODE_DEFAULT;

  if (!uploadedFile) {
    return res.status(400).json({ error: "Seleziona un file da elaborare." });
  }

  const extension = path.extname(uploadedFile.originalname).toLowerCase();
  if (!SUPPORTED_EXTENSIONS.has(extension)) {
    await safeUnlink(uploadedFile.path);
    return res.status(400).json({
      error: "Formato non supportato. Sono accettati docx, xlsx, pptx, txt e csv."
    });
  }

  const jobId = randomUUID();
  const jobDir = path.join(jobsDir, jobId);
  const safeBaseName = slugify(path.basename(uploadedFile.originalname, extension)) || "documento";
  const inputPath = path.join(jobDir, `input${extension}`);
  const outputFilename = `${safeBaseName}_anon${extension}`;
  const outputPath = path.join(jobDir, outputFilename);
  const reportPath = path.join(jobDir, `${safeBaseName}_report.json`);

  try {
    await fs.mkdir(jobDir, { recursive: true });
    await fs.rename(uploadedFile.path, inputPath);

    const runResult = await runAnonymizer({
      inputPath,
      outputPath,
      reportPath,
      mode
    });

    const report = JSON.parse(await fs.readFile(reportPath, "utf-8"));

    return res.json({
      jobId,
      filename: outputFilename,
      downloadUrl: `/api/download/${jobId}`,
      reportUrl: `/api/report/${jobId}`,
      mode,
      report,
      process: runResult
    });
  } catch (error) {
    await safeRm(jobDir);
    return next(error);
  }
});

app.get("/api/download/:jobId", async (req, res) => {
  const { jobId } = req.params;
  const jobDir = path.join(jobsDir, jobId);

  try {
    const entries = await fs.readdir(jobDir);
    const outputFile = entries.find((entry) => /_anon\.(docx|xlsx|pptx|txt|csv)$/i.test(entry));
    if (!outputFile) {
      return res.status(404).json({ error: "Risultato non trovato." });
    }

    const filePath = path.join(jobDir, outputFile);
    const extension = path.extname(outputFile).toLowerCase();
    res.setHeader("Content-Type", MIME_BY_EXTENSION[extension] || "application/octet-stream");
    return res.download(filePath, outputFile);
  } catch {
    return res.status(404).json({ error: "Risultato non trovato." });
  }
});

app.get("/api/report/:jobId", async (req, res) => {
  const { jobId } = req.params;
  const jobDir = path.join(jobsDir, jobId);

  try {
    const entries = await fs.readdir(jobDir);
    const reportFile = entries.find((entry) => entry.endsWith("_report.json"));
    if (!reportFile) {
      return res.status(404).json({ error: "Report non trovato." });
    }
    const report = JSON.parse(await fs.readFile(path.join(jobDir, reportFile), "utf-8"));
    return res.json(report);
  } catch {
    return res.status(404).json({ error: "Report non trovato." });
  }
});


// ---------------------------------------------------------------------------------------
// Text API (used by the Firefox extension). Plain text in, anonymized text + spans out.
// The Python worker is long-lived so that spaCy/Presidio load once and pseudonym mappings
// stay stable per session. Original values are never logged.
// ---------------------------------------------------------------------------------------
const textWorker = createTextWorker();

function guardTextApi(req, res, next) {
  const origin = req.get("origin");
  const fromExtension = !origin || origin.startsWith("moz-extension://");
  if (!fromExtension || req.get("x-anonymizer-client") !== "firefox-extension") {
    return res.status(403).json({ error: "Client non autorizzato." });
  }
  if (TEXT_API_TOKEN && req.get("authorization") !== `Bearer ${TEXT_API_TOKEN}`) {
    return res.status(401).json({ error: "Token non valido." });
  }
  return next();
}

app.get("/api/text/health", guardTextApi, async (req, res) => {
  try {
    await textWorker.request({ op: "ping" });
    res.json({ ok: true });
  } catch (error) {
    res.status(503).json({ ok: false, error: "Motore di anonimizzazione non disponibile." });
  }
});

app.post("/api/text/anonymize", guardTextApi, async (req, res) => {
  const { texts, mode, sessionId } = req.body ?? {};
  if (!Array.isArray(texts) || !texts.every((item) => typeof item === "string")) {
    return res.status(400).json({ error: "'texts' deve essere una lista di stringhe." });
  }
  try {
    const result = await textWorker.request({
      op: "anonymize",
      texts,
      mode: mode === "anonymize" ? "anonymize" : "pseudonymize",
      sessionId: typeof sessionId === "string" ? sessionId.slice(0, 128) : null
    });
    return res.json(result);
  } catch (error) {
    return res.status(500).json({ error: "Anonimizzazione non riuscita." });
  }
});

// File scan (detect-only): raw bytes in, counts per entity type out. Never returns the values.
const SCAN_MAX_BYTES = 25 * 1024 * 1024;
const SCAN_EXTENSIONS = new Set([".docx", ".pptx", ".xlsx", ".doc", ".ppt", ".xls", ".txt", ".md", ".markdown", ".csv", ".tsv"]);
app.post(
  "/api/text/scan-file",
  guardTextApi,
  express.raw({ type: () => true, limit: SCAN_MAX_BYTES }),
  async (req, res) => {
    let filename = "";
    try {
      filename = decodeURIComponent(req.get("x-anonymizer-filename") || "");
    } catch {
      return res.status(400).json({ error: "Nome file non valido." });
    }
    const extension = path.extname(filename).toLowerCase();
    if (!SCAN_EXTENSIONS.has(extension)) {
      return res.status(400).json({ error: "Formato non supportato per la scansione." });
    }
    if (!Buffer.isBuffer(req.body) || req.body.length === 0) {
      return res.status(400).json({ error: "File vuoto." });
    }
    try {
      const result = await textWorker.request(
        { op: "scan_file", filename: path.basename(filename), data: req.body.toString("base64") },
        SCAN_TIMEOUT_MS
      );
      const { id, ok, ...payload } = result;
      return res.json(payload);
    } catch (error) {
      return res.status(500).json({ error: "Scansione non riuscita." });
    }
  }
);

app.post("/api/text/reset", guardTextApi, async (req, res) => {
  try {
    await textWorker.request({ op: "reset", sessionId: String(req.body?.sessionId ?? "") });
    res.json({ ok: true });
  } catch {
    res.status(500).json({ error: "Reset non riuscito." });
  }
});

app.get("*", (req, res) => {
  res.sendFile(path.join(publicDir, "index.html"));
});

app.use((error, req, res, next) => {
  const status = error.statusCode || 500;
  const message = error.publicMessage || error.message || "Errore interno del server.";
  res.status(status).json({ error: message });
});

app.listen(DEFAULT_PORT, HOST, () => {
  console.log(`Web app disponibile su http://${HOST}:${DEFAULT_PORT}`);
});

process.on("exit", () => textWorker.stop());
for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => process.exit(0));
}

function createTextWorker() {
  const REQUEST_TIMEOUT_MS = 20000;
  let child = null;
  let buffer = "";
  let ready = null;
  const pending = new Map();
  let nextId = 1;

  function start() {
    child = spawn(PYTHON_BIN, ["-m", "anonymizer.text_service"], {
      cwd: rootDir,
      env: { ...process.env, PYTHONPATH: path.join(rootDir, "src"), PYTHONIOENCODING: "utf-8" },
      stdio: ["pipe", "pipe", "inherit"]
    });
    buffer = "";
    ready = new Promise((resolve, reject) => {
      const onExit = () => reject(new Error("Worker terminato prima di essere pronto."));
      child.once("exit", onExit);
      child.stdout.setEncoding("utf-8");
      child.stdout.on("data", (chunk) => {
        buffer += chunk;
        let newline;
        while ((newline = buffer.indexOf("\n")) !== -1) {
          const line = buffer.slice(0, newline);
          buffer = buffer.slice(newline + 1);
          if (!line.trim()) continue;
          let message;
          try {
            message = JSON.parse(line);
          } catch {
            continue;
          }
          if (message.ready) {
            child.off("exit", onExit);
            resolve();
            continue;
          }
          const entry = pending.get(message.id);
          if (!entry) continue;
          pending.delete(message.id);
          clearTimeout(entry.timer);
          if (message.ok) entry.resolve(message);
          else entry.reject(new Error(message.error || "Errore del worker."));
        }
      });
    });
    ready.catch(() => {});
    child.on("exit", () => {
      for (const [id, entry] of pending) {
        clearTimeout(entry.timer);
        entry.reject(new Error("Worker terminato."));
        pending.delete(id);
      }
      child = null;
    });
    child.on("error", () => {
      child = null;
    });
  }

  return {
    async request(payload, timeoutMs = REQUEST_TIMEOUT_MS) {
      if (!child) start();
      await ready;
      return new Promise((resolve, reject) => {
        const id = nextId++;
        const timer = setTimeout(() => {
          pending.delete(id);
          reject(new Error("Timeout del worker."));
        }, timeoutMs);
        pending.set(id, { resolve, reject, timer });
        child.stdin.write(JSON.stringify({ id, ...payload }) + "\n");
      });
    },
    stop() {
      if (child) child.kill();
    }
  };
}

function runAnonymizer({ inputPath, outputPath, reportPath, mode }) {
  return new Promise((resolve, reject) => {
    const args = [
      "-m",
      "anonymizer",
      inputPath,
      "--output",
      outputPath,
      "--report",
      reportPath,
      "--mode",
      mode
    ];

    const child = spawn(PYTHON_BIN, args, {
      cwd: rootDir,
      env: {
        ...process.env,
        PYTHONPATH: path.join(rootDir, "src")
      },
      stdio: ["ignore", "pipe", "pipe"]
    });

    let stdout = "";
    let stderr = "";

    child.stdout.on("data", (chunk) => {
      stdout += chunk.toString();
    });
    child.stderr.on("data", (chunk) => {
      stderr += chunk.toString();
    });
    child.on("error", (error) => {
      reject(withPublicMessage(error, "Impossibile avviare il motore Python di anonimizzazione."));
    });
    child.on("close", (code) => {
      if (code === 0) {
        resolve({ stdout: stdout.trim(), stderr: stderr.trim() });
        return;
      }

      const detail = [stderr.trim(), stdout.trim()].filter(Boolean).join("\n");
      reject(
        withPublicMessage(
          new Error(detail || `Processo Python terminato con codice ${code}.`),
          "L'elaborazione non e' andata a buon fine."
        )
      );
    });
  });
}

function slugify(value) {
  return value
    .normalize("NFKD")
    .replace(/[^\w\s-]/g, "")
    .trim()
    .replace(/[\s_-]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .toLowerCase();
}

async function safeUnlink(filePath) {
  try {
    await fs.unlink(filePath);
  } catch {}
}

async function safeRm(targetPath) {
  try {
    await fs.rm(targetPath, { recursive: true, force: true });
  } catch {}
}

function withPublicMessage(error, publicMessage) {
  error.publicMessage = publicMessage;
  return error;
}
