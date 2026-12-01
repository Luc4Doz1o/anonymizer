from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path


@dataclass(slots=True, frozen=True)
class EntityMatch:
    entity_type: str
    start: int
    end: int
    text: str
    score: float
    recognizer: str
    location: str


@dataclass(slots=True, frozen=True)
class Replacement:
    entity_type: str
    start: int
    end: int
    original_text: str
    placeholder: str
    recognizer: str
    location: str

    def to_report_dict(self, value_hash: str) -> dict[str, object]:
        return {
            "entity_type": self.entity_type,
            "start": self.start,
            "end": self.end,
            "placeholder": self.placeholder,
            "recognizer": self.recognizer,
            "location": self.location,
            "value_hash": value_hash,
        }


@dataclass(slots=True)
class PdfConversionResult:
    attempted: bool = False
    success: bool = False
    output_pdf: str | None = None
    message: str | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(slots=True)
class ProcessReport:
    input_file: str
    output_file: str
    mode: str
    started_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    )
    counts_by_entity: dict[str, int] = field(default_factory=dict)
    entities_found: list[dict[str, object]] = field(default_factory=list)
    replacements: list[dict[str, object]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    pdf_conversion: PdfConversionResult = field(default_factory=PdfConversionResult)

    def to_dict(self) -> dict[str, object]:
        return {
            "input_file": self.input_file,
            "output_file": self.output_file,
            "started_at": self.started_at,
            "mode": self.mode,
            "counts_by_entity": self.counts_by_entity,
            "entities_found": self.entities_found,
            "replacements": self.replacements,
            "warnings": self.warnings,
            "pdf_conversion": self.pdf_conversion.to_dict(),
        }


@dataclass(slots=True, frozen=True)
class ProcessResult:
    output_path: Path
    report: ProcessReport
