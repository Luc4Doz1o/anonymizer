from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from docx import Document
from docx.document import Document as DocumentType
from docx.section import _Footer, _Header
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph

from anonymizer.config import AppConfig
from anonymizer.detection import HybridDetector
from anonymizer.models import ProcessResult, Replacement
from anonymizer.pdf_converter import PdfConverter
from anonymizer.reporting import build_report, write_report
from anonymizer.replacement import PlaceholderMapper

LOGGER = logging.getLogger(__name__)


@dataclass(slots=True, frozen=True)
class ParagraphTarget:
    paragraph: Paragraph
    location: str


class DocxAnonymizer:
    """Loads a DOCX, anonymizes accessible text nodes, and writes outputs/report."""

    def __init__(
        self,
        config: AppConfig,
        detector: HybridDetector | None = None,
        placeholder_mapper: PlaceholderMapper | None = None,
        pdf_converter: PdfConverter | None = None,
    ) -> None:
        self.config = config
        self.detector = detector or HybridDetector(config.detection)
        self.placeholder_mapper = placeholder_mapper or PlaceholderMapper(
            config.mode, config.placeholder_config
        )
        self.pdf_converter = pdf_converter or PdfConverter(config.pdf)

    def process(
        self,
        input_path: Path,
        output_path: Path,
        report_path: Path | None = None,
        to_pdf: bool = False,
        pdf_output_dir: Path | None = None,
    ) -> ProcessResult:
        document = Document(str(input_path))
        replacements: list[Replacement] = []
        warnings = self._collect_document_warnings(document)

        for target in self._iter_paragraph_targets(document):
            paragraph_text = target.paragraph.text
            if not paragraph_text.strip():
                continue

            matches = self.detector.detect(paragraph_text, target.location)
            paragraph_replacements = self.placeholder_mapper.build_replacements(matches)
            if not paragraph_replacements:
                continue

            LOGGER.debug("Applying %s replacements to %s", len(paragraph_replacements), target.location)
            self._apply_replacements_to_paragraph(target.paragraph, paragraph_replacements)
            replacements.extend(paragraph_replacements)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        document.save(str(output_path))

        pdf_result = self.pdf_converter.convert(output_path, pdf_output_dir) if to_pdf else None
        report = build_report(input_path, output_path, self.config.mode.value, replacements, warnings, pdf_result)

        if report_path is not None:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            write_report(report, report_path)

        return ProcessResult(output_path=output_path, report=report)

    def _apply_replacements_to_paragraph(self, paragraph: Paragraph, replacements: list[Replacement]) -> None:
        if not self.config.preserve_format_best_effort or not paragraph.runs:
            paragraph.text = self.placeholder_mapper.apply_to_text(paragraph.text, replacements)
            return

        # Hyperlinks and some field-like XML nodes contribute to paragraph.text but are not
        # represented in paragraph.runs. In those cases a run-level replacement can append
        # placeholders without removing the original text, so we fall back to plain text rewrite.
        if self._requires_plain_text_fallback(paragraph):
            paragraph.text = self.placeholder_mapper.apply_to_text(paragraph.text, replacements)
            return

        for replacement in sorted(replacements, key=lambda item: item.start, reverse=True):
            self._apply_single_replacement_to_runs(paragraph, replacement)

    @staticmethod
    def _apply_single_replacement_to_runs(paragraph: Paragraph, replacement: Replacement) -> None:
        spans = DocxAnonymizer._compute_run_spans(paragraph)
        affected = [
            (index, start, end)
            for index, (start, end) in enumerate(spans)
            if start < replacement.end and end > replacement.start
        ]
        if not affected:
            paragraph.text = (
                paragraph.text[: replacement.start]
                + replacement.placeholder
                + paragraph.text[replacement.end :]
            )
            return

        first_index, first_start, _ = affected[0]
        last_index, last_start, _ = affected[-1]
        first_run = paragraph.runs[first_index]
        last_run = paragraph.runs[last_index]
        first_local_start = max(0, replacement.start - first_start)
        prefix = first_run.text[:first_local_start]

        if first_index == last_index:
            first_local_end = replacement.end - first_start
            suffix = first_run.text[first_local_end:]
            first_run.text = prefix + replacement.placeholder + suffix
            return

        last_local_end = max(0, replacement.end - last_start)
        suffix = last_run.text[last_local_end:]
        first_run.text = prefix + replacement.placeholder
        for index, _, _ in affected[1:-1]:
            paragraph.runs[index].text = ""
        last_run.text = suffix

    @staticmethod
    def _compute_run_spans(paragraph: Paragraph) -> list[tuple[int, int]]:
        spans: list[tuple[int, int]] = []
        cursor = 0
        for run in paragraph.runs:
            start = cursor
            cursor += len(run.text)
            spans.append((start, cursor))
        return spans

    @staticmethod
    def _requires_plain_text_fallback(paragraph: Paragraph) -> bool:
        runs_text_len = sum(len(run.text) for run in paragraph.runs)
        if runs_text_len != len(paragraph.text):
            return True

        paragraph_xml = paragraph._p.xml
        return "w:hyperlink" in paragraph_xml or "w:fldSimple" in paragraph_xml

    def _iter_paragraph_targets(self, document: DocumentType) -> list[ParagraphTarget]:
        seen_nodes: set[int] = set()
        targets: list[ParagraphTarget] = []

        def add_paragraphs(container: DocumentType | _Header | _Footer | _Cell, prefix: str) -> None:
            for index, paragraph in enumerate(container.paragraphs):
                node_id = id(paragraph._p)
                if node_id in seen_nodes:
                    continue
                seen_nodes.add(node_id)
                targets.append(ParagraphTarget(paragraph=paragraph, location=f"{prefix}.paragraph[{index}]"))
            for index, table in enumerate(container.tables):
                add_table(table, f"{prefix}.table[{index}]")

        def add_table(table: Table, prefix: str) -> None:
            for row_index, row in enumerate(table.rows):
                for cell_index, cell in enumerate(row.cells):
                    add_paragraphs(cell, f"{prefix}.row[{row_index}].cell[{cell_index}]")

        add_paragraphs(document, "body")
        for index, section in enumerate(document.sections):
            add_paragraphs(section.header, f"section[{index}].header")
            add_paragraphs(section.footer, f"section[{index}].footer")
        return targets

    def _collect_document_warnings(self, document: DocumentType) -> list[str]:
        warnings: list[str] = []
        xml_blobs = [document.part.element.xml]
        for section in document.sections:
            xml_blobs.append(section.header.part.element.xml)
            xml_blobs.append(section.footer.part.element.xml)

        if any("txbxContent" in xml or "textbox" in xml for xml in xml_blobs):
            warning = (
                "Il documento contiene probabili textbox o shape testuali: python-docx non le "
                "processa in modo affidabile, quindi potrebbero rimanere non anonimizzate."
            )
            LOGGER.warning(warning)
            warnings.append(warning)

        if any("w:commentRangeStart" in xml for xml in xml_blobs):
            warning = "Sono presenti commenti o revisioni Word che non vengono anonimizzati dal processor."
            LOGGER.warning(warning)
            warnings.append(warning)

        return warnings
