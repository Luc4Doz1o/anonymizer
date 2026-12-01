import React, { useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

const supportedExtensions = [".docx", ".xlsx", ".pptx", ".txt", ".csv"];
const maxFileSizeMb = 20;

function App() {
  const [file, setFile] = useState(null);
  const [mode, setMode] = useState("pseudonymize");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);

  const accept = useMemo(() => supportedExtensions.join(","), []);

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setResult(null);

    if (!file) {
      setError("Seleziona un file prima di avviare l'elaborazione.");
      return;
    }

    if (file.size > maxFileSizeMb * 1024 * 1024) {
      setError("Il file supera il limite massimo di 20 MB.");
      return;
    }

    const formData = new FormData();
    formData.append("file", file);
    formData.append("mode", mode);

    setIsSubmitting(true);
    try {
      const response = await fetch("/api/process", {
        method: "POST",
        body: formData
      });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(payload.error || "Elaborazione non riuscita.");
      }
      setResult(payload);
    } catch (submissionError) {
      setError(submissionError.message);
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <main className="page-shell">
      <section className="hero">
        <p className="eyebrow">Anonymizer Web</p>
        <h1>Carica un documento, anonimizza il contenuto e scarica il risultato.</h1>
        <p className="lede">
          Interfaccia web standard con frontend React e backend Express che usa la business logic
          esistente per elaborare file DOCX, XLSX, PPTX, TXT e CSV.
        </p>
      </section>

      <section className="panel">
        <form className="upload-form" onSubmit={handleSubmit}>
          <label className="field">
            <span>File da elaborare</span>
            <input
              type="file"
              accept={accept}
              onChange={(event) => setFile(event.target.files?.[0] ?? null)}
            />
          </label>

          <fieldset className="field mode-group">
            <legend>Modalita'</legend>
            <label className="choice">
              <input
                type="radio"
                name="mode"
                value="pseudonymize"
                checked={mode === "pseudonymize"}
                onChange={(event) => setMode(event.target.value)}
              />
              <span>Pseudonymize</span>
            </label>
            <label className="choice">
              <input
                type="radio"
                name="mode"
                value="anonymize"
                checked={mode === "anonymize"}
                onChange={(event) => setMode(event.target.value)}
              />
              <span>Anonymize</span>
            </label>
          </fieldset>

          <div className="hint-grid">
            <p>Formati supportati: {supportedExtensions.join(", ")}</p>
            <p>Dimensione massima: {maxFileSizeMb} MB</p>
          </div>

          <button className="submit-button" type="submit" disabled={isSubmitting}>
            {isSubmitting ? "Elaborazione in corso..." : "Avvia elaborazione"}
          </button>
        </form>

        {error ? <p className="message error">{error}</p> : null}

        {result ? <ResultPanel result={result} /> : null}
      </section>
    </main>
  );
}

function ResultPanel({ result }) {
  const counts = result.report?.counts_by_entity ?? {};
  const entries = Object.entries(counts).sort((left, right) => right[1] - left[1]);
  const totalDetections = entries.reduce((sum, [, count]) => sum + count, 0);

  return (
    <section className="result-card">
      <div className="result-header">
        <div>
          <p className="eyebrow">Elaborazione completata</p>
          <h2>{result.filename}</h2>
        </div>
        <a className="download-link" href={result.downloadUrl}>
          Scarica file anonimizzato
        </a>
      </div>

      <div className="summary-grid">
        <article>
          <span className="metric">{totalDetections}</span>
          <p>entita' rilevate</p>
        </article>
        <article>
          <span className="metric">{result.mode}</span>
          <p>modalita' applicata</p>
        </article>
      </div>

      <div className="report-section">
        <div className="section-header">
          <h3>Riepilogo report</h3>
          <a href={result.reportUrl} target="_blank" rel="noreferrer">
            Apri report JSON
          </a>
        </div>
        {entries.length > 0 ? (
          <ul className="entity-list">
            {entries.map(([entity, count]) => (
              <li key={entity}>
                <span>{entity}</span>
                <strong>{count}</strong>
              </li>
            ))}
          </ul>
        ) : (
          <p className="message neutral">Nessuna entita' sensibile rilevata nel contenuto processato.</p>
        )}
      </div>
    </section>
  );
}

createRoot(document.getElementById("root")).render(<App />);
