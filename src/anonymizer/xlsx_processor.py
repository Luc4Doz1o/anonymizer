from __future__ import annotations

from pathlib import Path

from anonymizer.config import AppConfig
from anonymizer.detection import HybridDetector
from anonymizer.models import ProcessResult, Replacement
from anonymizer.reporting import build_report, write_report
from anonymizer.replacement import PlaceholderMapper

try:
    from openpyxl import load_workbook
    from openpyxl.comments import Comment

    OPENPYXL_AVAILABLE = True
except ImportError:  # pragma: no cover
    load_workbook = None
    Comment = None
    OPENPYXL_AVAILABLE = False


class XlsxAnonymizer:
    """Anonymizes textual spreadsheet content while preserving workbook structure."""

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

        if not OPENPYXL_AVAILABLE or load_workbook is None:
            raise RuntimeError(
                "Il supporto XLSX richiede openpyxl. Installa la dipendenza e riprova."
            )

        workbook = load_workbook(filename=input_path)
        replacements: list[Replacement] = []
        warnings = [
            "Le formule Excel non vengono modificate: vengono anonimizzate solo celle testuali e commenti.",
        ]

        for sheet in workbook.worksheets:
            for row in sheet.iter_rows():
                for cell in row:
                    if isinstance(cell.value, str):
                        cell_replacements = self._build_replacements(
                            cell.value, f"sheet[{sheet.title}].cell[{cell.coordinate}]"
                        )
                        if cell_replacements:
                            cell.value = self.placeholder_mapper.apply_to_text(cell.value, cell_replacements)
                            replacements.extend(cell_replacements)

                    if cell.comment is not None and isinstance(cell.comment.text, str):
                        comment_text = cell.comment.text
                        comment_replacements = self._build_replacements(
                            comment_text, f"sheet[{sheet.title}].comment[{cell.coordinate}]"
                        )
                        if comment_replacements:
                            anonymized_comment = self.placeholder_mapper.apply_to_text(
                                comment_text, comment_replacements
                            )
                            cell.comment = Comment(anonymized_comment, cell.comment.author)
                            replacements.extend(comment_replacements)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        workbook.save(output_path)

        report = build_report(input_path, output_path, self.config.mode.value, replacements, warnings)
        if report_path is not None:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            write_report(report, report_path)

        return ProcessResult(output_path=output_path, report=report)

    def _build_replacements(self, text: str, location: str) -> list[Replacement]:
        matches = self.detector.detect(text, location)
        return self.placeholder_mapper.build_replacements(matches)
