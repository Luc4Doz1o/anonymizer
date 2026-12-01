from __future__ import annotations

import csv
from io import StringIO
from pathlib import Path

from anonymizer.config import AppConfig
from anonymizer.detection import HybridDetector
from anonymizer.io import read_text_with_fallback
from anonymizer.models import ProcessResult, Replacement
from anonymizer.reporting import build_report, write_report
from anonymizer.replacement import PlaceholderMapper


class CsvAnonymizer:
    """Anonymizes textual CSV cells while preserving the original dialect when possible."""

    def __init__(
        self,
        config: AppConfig,
        detector: HybridDetector | None = None,
        placeholder_mapper: PlaceholderMapper | None = None,
    ) -> None:
        self.config = config
        self.detector = detector or HybridDetector(config.detection)
        self.placeholder_mapper = placeholder_mapper or PlaceholderMapper(
            config.mode, config.placeholder_config
        )

    def process(
        self,
        input_path: Path,
        output_path: Path,
        report_path: Path | None = None,
        to_pdf: bool = False,
        pdf_output_dir: Path | None = None,
    ) -> ProcessResult:
        del to_pdf, pdf_output_dir

        text, encoding = read_text_with_fallback(input_path)
        warnings: list[str] = []
        if encoding != "utf-8":
            warnings.append(
                f"Il file CSV di input e' stato letto con encoding {encoding} e viene riscritto in UTF-8."
            )

        dialect = self._sniff_dialect(text)
        reader = csv.reader(StringIO(text), dialect=dialect)

        rows: list[list[str]] = []
        replacements: list[Replacement] = []
        for row_index, row in enumerate(reader):
            output_row: list[str] = []
            for column_index, cell in enumerate(row):
                location = f"row[{row_index}].col[{column_index}]"
                matches = self.detector.detect(cell, location)
                cell_replacements = self.placeholder_mapper.build_replacements(matches)
                replacements.extend(cell_replacements)
                output_row.append(self.placeholder_mapper.apply_to_text(cell, cell_replacements))
            rows.append(output_row)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, dialect=dialect)
            writer.writerows(rows)

        report = build_report(input_path, output_path, self.config.mode.value, replacements, warnings)
        if report_path is not None:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            write_report(report, report_path)

        return ProcessResult(output_path=output_path, report=report)

    @staticmethod
    def _sniff_dialect(text: str) -> csv.Dialect:
        sample = text[:4096]
        if not sample.strip():
            return csv.excel
        try:
            return csv.Sniffer().sniff(sample)
        except csv.Error:
            return csv.excel
