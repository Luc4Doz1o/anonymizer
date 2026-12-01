"""Stateful in-memory text anonymization service.

Used by the web backend (and, through it, by the Firefox extension) to anonymize short
strings such as chat prompts. Unlike the file pipeline it keeps one ``PlaceholderMapper``
per client session, so that in ``pseudonymize`` mode the same value always maps to the same
placeholder across the prompts of a conversation.

Privacy: original values are only kept in RAM (inside the mapper), sessions expire after a
TTL, and nothing here logs or returns the original text.

Run as a worker (JSON lines on stdin/stdout)::

    python -m anonymizer.text_service
"""

from __future__ import annotations

import base64
import json
import sys
import time
from collections import OrderedDict
from dataclasses import dataclass, field

from anonymizer.config import AnonymizationMode, DetectionConfig, PlaceholderConfig
from anonymizer.detection import HybridDetector
from anonymizer.file_scanner import UnreadableFileError, scan_bytes
from anonymizer.replacement import PlaceholderMapper

MAX_SESSIONS = 64
SESSION_TTL_SECONDS = 6 * 3600
MAX_TEXTS_PER_REQUEST = 256
MAX_CHARS_PER_REQUEST = 1_000_000


def utf16_index(text: str, index: int) -> int:
    """Convert a code-point offset into a UTF-16 code-unit offset (JavaScript string index)."""
    return len(text[:index].encode("utf-16-le")) // 2


@dataclass(slots=True)
class _Session:
    mapper: PlaceholderMapper
    touched: float = field(default_factory=time.monotonic)


class TextAnonymizerService:
    def __init__(self, detection: DetectionConfig | None = None) -> None:
        self._detector = HybridDetector(detection or DetectionConfig())
        self._sessions: OrderedDict[tuple[str, str], _Session] = OrderedDict()

    # -- public API -------------------------------------------------------------------
    def anonymize(self, texts: list[str], mode: str = "pseudonymize", session_id: str | None = None) -> dict:
        if len(texts) > MAX_TEXTS_PER_REQUEST or sum(len(t) for t in texts) > MAX_CHARS_PER_REQUEST:
            raise ValueError("Richiesta troppo grande.")
        anon_mode = AnonymizationMode.ANONYMIZE if mode == "anonymize" else AnonymizationMode.PSEUDONYMIZE
        mapper = self._mapper_for(session_id, anon_mode)

        results: list[dict] = []
        totals: dict[str, int] = {}
        for text in texts:
            matches = self._detector.detect(text, "text")
            replacements = mapper.build_replacements(matches)
            items = []
            for rep in replacements:
                totals[rep.entity_type] = totals.get(rep.entity_type, 0) + 1
                items.append(
                    {
                        "entity_type": rep.entity_type,
                        "start": utf16_index(text, rep.start),
                        "end": utf16_index(text, rep.end),
                        "placeholder": rep.placeholder,
                        "recognizer": rep.recognizer,
                    }
                )
            results.append({"text": mapper.apply_to_text(text, replacements), "replacements": items})
        return {"mode": anon_mode.value, "results": results, "counts_by_entity": totals}

    def scan_file(self, filename: str, data: bytes) -> dict:
        """Detect-only scan of a document: counts per entity type, never the values."""
        try:
            return {"status": "ok", **scan_bytes(self._detector, filename, data)}
        except UnreadableFileError as error:
            return {"status": "unreadable", "filename": filename, "reason": str(error)}

    def reset_session(self, session_id: str) -> None:
        for key in [k for k in self._sessions if k[0] == session_id]:
            del self._sessions[key]

    # -- internals --------------------------------------------------------------------
    def _mapper_for(self, session_id: str | None, mode: AnonymizationMode) -> PlaceholderMapper:
        if not session_id or mode == AnonymizationMode.ANONYMIZE:
            return PlaceholderMapper(mode, PlaceholderConfig())
        now = time.monotonic()
        for key in [k for k, s in self._sessions.items() if now - s.touched > SESSION_TTL_SECONDS]:
            del self._sessions[key]
        key = (session_id, mode.value)
        session = self._sessions.get(key)
        if session is None:
            session = _Session(PlaceholderMapper(mode, PlaceholderConfig()))
            self._sessions[key] = session
        session.touched = now
        self._sessions.move_to_end(key)
        while len(self._sessions) > MAX_SESSIONS:
            self._sessions.popitem(last=False)
        return session.mapper


def _handle(service: TextAnonymizerService, request: dict) -> dict:
    op = request.get("op", "anonymize")
    if op == "ping":
        return {"ok": True}
    if op == "reset":
        service.reset_session(str(request.get("sessionId", "")))
        return {"ok": True}
    if op == "scan_file":
        encoded = request.get("data")
        if not isinstance(encoded, str):
            raise ValueError("'data' deve essere una stringa base64.")
        return service.scan_file(str(request.get("filename", "")), base64.b64decode(encoded))
    texts = request.get("texts")
    if not isinstance(texts, list) or not all(isinstance(t, str) for t in texts):
        raise ValueError("'texts' deve essere una lista di stringhe.")
    session_id = request.get("sessionId")
    return service.anonymize(
        texts,
        mode=str(request.get("mode", "pseudonymize")),
        session_id=str(session_id) if session_id else None,
    )


def main() -> None:
    # Keep the real stdout for the protocol; anything a library prints goes to stderr.
    protocol_out = sys.stdout
    sys.stdout = sys.stderr
    sys.stdin.reconfigure(encoding="utf-8")
    protocol_out.reconfigure(encoding="utf-8")

    service = TextAnonymizerService()
    protocol_out.write(json.dumps({"id": None, "ready": True}) + "\n")
    protocol_out.flush()

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        request_id = None
        try:
            request = json.loads(line)
            request_id = request.get("id")
            payload = _handle(service, request)
            response = {"id": request_id, "ok": True, **payload}
        except Exception as error:  # noqa: BLE001 - worker must never die on bad input
            response = {"id": request_id, "ok": False, "error": type(error).__name__ + ": " + str(error)}
        protocol_out.write(json.dumps(response, ensure_ascii=False) + "\n")
        protocol_out.flush()


if __name__ == "__main__":
    main()
