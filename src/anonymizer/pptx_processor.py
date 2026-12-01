from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from anonymizer.config import AppConfig
from anonymizer.detection import HybridDetector
from anonymizer.models import ProcessResult, Replacement
from anonymizer.reporting import build_report, write_report
from anonymizer.replacement import PlaceholderMapper

try:
    from pptx import Presentation
    from pptx.shapes.group import GroupShape
    from pptx.shapes.shapetree import SlideShapes
    from pptx.table import _Cell as PptxCell
    from pptx.text.text import _Paragraph as PptxParagraph

    PPTX_AVAILABLE = True
except ImportError:  # pragma: no cover
    Presentation = None
    GroupShape = None
    SlideShapes = None
    PptxCell = None
    PptxParagraph = None
    PPTX_AVAILABLE = False


@dataclass(slots=True, frozen=True)
class ParagraphTarget:
    paragraph: PptxParagraph
    location: str


class PptxAnonymizer:
    """Anonymizes accessible text in PowerPoint slides."""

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

        if not PPTX_AVAILABLE or Presentation is None:
            raise RuntimeError(
                "Il supporto PPTX richiede python-pptx. Installa la dipendenza e riprova."
            )

        presentation = Presentation(str(input_path))
        replacements: list[Replacement] = []
        warnings = [
            "In PPTX vengono anonimizzati textbox, placeholder testuali e celle tabellari; note relatore, SmartArt, grafici e contenuti embedded non sono coperti in questa versione.",
        ]

        for target in self._iter_paragraph_targets(presentation):
            paragraph_text = target.paragraph.text
            if not paragraph_text.strip():
                continue

            matches = self.detector.detect(paragraph_text, target.location)
            paragraph_replacements = self.placeholder_mapper.build_replacements(matches)
            if not paragraph_replacements:
                continue

            self._apply_replacements_to_paragraph(target.paragraph, paragraph_replacements)
            replacements.extend(paragraph_replacements)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        presentation.save(str(output_path))

        report = build_report(input_path, output_path, self.config.mode.value, replacements, warnings)
        if report_path is not None:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            write_report(report, report_path)

        return ProcessResult(output_path=output_path, report=report)

    def _apply_replacements_to_paragraph(
        self, paragraph: PptxParagraph, replacements: list[Replacement]
    ) -> None:
        if not self.config.preserve_format_best_effort or not paragraph.runs:
            paragraph.text = self.placeholder_mapper.apply_to_text(paragraph.text, replacements)
            return

        run_offset = self._leading_hidden_offset(paragraph)
        for replacement in sorted(replacements, key=lambda item: item.start, reverse=True):
            self._apply_single_replacement_to_runs(paragraph, replacement, run_offset)

    @staticmethod
    def _apply_single_replacement_to_runs(
        paragraph: PptxParagraph, replacement: Replacement, run_offset: int = 0
    ) -> None:
        spans = PptxAnonymizer._compute_run_spans(paragraph)
        adjusted_start = max(0, replacement.start - run_offset)
        adjusted_end = max(adjusted_start, replacement.end - run_offset)
        affected = [
            (index, start, end)
            for index, (start, end) in enumerate(spans)
            if start < adjusted_end and end > adjusted_start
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
        first_local_start = max(0, adjusted_start - first_start)
        prefix = first_run.text[:first_local_start]

        if first_index == last_index:
            first_local_end = adjusted_end - first_start
            suffix = first_run.text[first_local_end:]
            first_run.text = prefix + replacement.placeholder + suffix
            return

        last_local_end = max(0, adjusted_end - last_start)
        suffix = last_run.text[last_local_end:]
        first_run.text = prefix + replacement.placeholder
        for index, _, _ in affected[1:-1]:
            paragraph.runs[index].text = ""
        last_run.text = suffix

    @staticmethod
    def _compute_run_spans(paragraph: PptxParagraph) -> list[tuple[int, int]]:
        spans: list[tuple[int, int]] = []
        cursor = 0
        for run in paragraph.runs:
            start = cursor
            cursor += len(run.text)
            spans.append((start, cursor))
        return spans

    @staticmethod
    def _leading_hidden_offset(paragraph: PptxParagraph) -> int:
        runs_text = "".join(run.text for run in paragraph.runs)
        if not runs_text:
            return 0
        if paragraph.text == runs_text:
            return 0
        if paragraph.text.endswith(runs_text):
            prefix = paragraph.text[: len(paragraph.text) - len(runs_text)]
            if prefix and all(char in "\v\r\n" for char in prefix):
                return len(prefix)
        return 0

    def _iter_paragraph_targets(self, presentation: Presentation) -> list[ParagraphTarget]:
        targets: list[ParagraphTarget] = []
        for slide_index, slide in enumerate(presentation.slides):
            self._collect_shape_paragraphs(slide.shapes, f"slide[{slide_index}]", targets)
        return targets

    def _collect_shape_paragraphs(
        self, shapes: SlideShapes, prefix: str, targets: list[ParagraphTarget]
    ) -> None:
        for shape_index, shape in enumerate(shapes):
            location_prefix = f"{prefix}.shape[{shape_index}]"
            if GroupShape is not None and isinstance(shape, GroupShape):
                self._collect_shape_paragraphs(shape.shapes, location_prefix, targets)
                continue
            if getattr(shape, "has_text_frame", False):
                for paragraph_index, paragraph in enumerate(shape.text_frame.paragraphs):
                    targets.append(
                        ParagraphTarget(
                            paragraph=paragraph,
                            location=f"{location_prefix}.paragraph[{paragraph_index}]",
                        )
                    )
            if getattr(shape, "has_table", False):
                for row_index, row in enumerate(shape.table.rows):
                    for cell_index, cell in enumerate(row.cells):
                        self._collect_cell_paragraphs(
                            cell,
                            f"{location_prefix}.table.row[{row_index}].cell[{cell_index}]",
                            targets,
                        )

    @staticmethod
    def _collect_cell_paragraphs(
        cell: PptxCell, prefix: str, targets: list[ParagraphTarget]
    ) -> None:
        for paragraph_index, paragraph in enumerate(cell.text_frame.paragraphs):
            targets.append(
                ParagraphTarget(paragraph=paragraph, location=f"{prefix}.paragraph[{paragraph_index}]")
            )
