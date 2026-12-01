from __future__ import annotations

import re
from collections import defaultdict

from anonymizer.config import AnonymizationMode, PlaceholderConfig
from anonymizer.models import EntityMatch, Replacement


class PlaceholderMapper:
    """Maps entity values to placeholders according to the selected mode."""

    def __init__(self, mode: AnonymizationMode, placeholder_config: PlaceholderConfig | None = None) -> None:
        self.mode = mode
        self.placeholder_config = placeholder_config or PlaceholderConfig()
        self._value_to_placeholder: dict[tuple[str, str], str] = {}
        self._counters: dict[str, int] = defaultdict(int)

    def build_replacements(self, matches: list[EntityMatch]) -> list[Replacement]:
        replacements: list[Replacement] = []
        for match in sorted(matches, key=lambda item: item.start):
            replacements.append(
                Replacement(
                    entity_type=match.entity_type,
                    start=match.start,
                    end=match.end,
                    original_text=match.text,
                    placeholder=self._placeholder_for(match.entity_type, match.text),
                    recognizer=match.recognizer,
                    location=match.location,
                )
            )
        return replacements

    def apply_to_text(self, text: str, replacements: list[Replacement]) -> str:
        cursor = 0
        parts: list[str] = []
        for replacement in sorted(replacements, key=lambda item: item.start):
            parts.append(text[cursor : replacement.start])
            parts.append(replacement.placeholder)
            cursor = replacement.end
        parts.append(text[cursor:])
        return "".join(parts)

    def _placeholder_for(self, entity_type: str, raw_value: str) -> str:
        if self.mode == AnonymizationMode.ANONYMIZE:
            return self.placeholder_config.placeholder_for(entity_type)

        key = (entity_type, self._normalize_for_mapping(raw_value))
        if key not in self._value_to_placeholder:
            self._counters[entity_type] += 1
            self._value_to_placeholder[key] = self.placeholder_config.placeholder_for(
                entity_type, self._counters[entity_type]
            )
        return self._value_to_placeholder[key]

    @staticmethod
    def _normalize_for_mapping(value: str) -> str:
        return re.sub(r"\s+", " ", value.strip()).casefold()
