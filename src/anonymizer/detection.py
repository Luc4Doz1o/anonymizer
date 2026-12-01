from __future__ import annotations

from anonymizer.config import DetectionConfig
from anonymizer.models import EntityMatch
from anonymizer.recognizers import BaseRecognizer, build_default_recognizers


class HybridDetector:
    """Runs regex-based and heuristic recognizers, then resolves overlaps."""

    def __init__(
        self,
        config: DetectionConfig | None = None,
        recognizers: list[BaseRecognizer] | None = None,
    ) -> None:
        self.config = config or DetectionConfig()
        self.recognizers = recognizers or build_default_recognizers(self.config)

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        candidates: list[EntityMatch] = []
        for recognizer in self.recognizers:
            candidates.extend(recognizer.detect(text, location))
        return self._resolve_overlaps(candidates)

    @staticmethod
    def _resolve_overlaps(candidates: list[EntityMatch]) -> list[EntityMatch]:
        if not candidates:
            return []

        ranked = sorted(candidates, key=lambda item: (item.start, -item.score, -(item.end - item.start)))
        kept: list[EntityMatch] = []
        for candidate in ranked:
            if not kept:
                kept.append(candidate)
                continue

            previous = kept[-1]
            overlaps = candidate.start < previous.end and candidate.end > previous.start
            if not overlaps:
                kept.append(candidate)
                continue

            previous_span = previous.end - previous.start
            candidate_span = candidate.end - candidate.start
            if (candidate.score, candidate_span) > (previous.score, previous_span):
                kept[-1] = candidate

        return kept
