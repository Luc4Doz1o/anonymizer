from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from anonymizer.models import PdfConversionResult, ProcessReport, Replacement
from anonymizer.recognizers import sha256_hex


def build_report(
    input_file: Path,
    output_file: Path,
    mode: str,
    replacements: list[Replacement],
    warnings: list[str],
    pdf_result: PdfConversionResult | None = None,
) -> ProcessReport:
    counts = Counter(item.entity_type for item in replacements)
    report = ProcessReport(
        input_file=str(input_file),
        output_file=str(output_file),
        mode=mode,
        counts_by_entity=dict(sorted(counts.items())),
        warnings=warnings[:],
        pdf_conversion=pdf_result or PdfConversionResult(),
    )
    report.entities_found = [
        {
            "entity_type": item.entity_type,
            "location": item.location,
            "recognizer": item.recognizer,
            "start": item.start,
            "end": item.end,
            "value_hash": sha256_hex(item.original_text),
        }
        for item in replacements
    ]
    report.replacements = [item.to_report_dict(sha256_hex(item.original_text)) for item in replacements]
    return report


def write_report(report: ProcessReport, path: Path) -> None:
    path.write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
