from __future__ import annotations

from pathlib import Path

from anonymizer.config import AppConfig
from anonymizer.detection import HybridDetector
from anonymizer.io import read_text_with_fallback
from anonymizer.models import ProcessResult, Replacement
from anonymizer.reporting import build_report, write_report
from anonymizer.replacement import PlaceholderMapper


class TextAnonymizer:
    """Anonymizes plain text files while reusing the shared detection pipeline."""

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
                f"Il file di input e' stato letto con encoding {encoding} e viene riscritto in UTF-8."
            )

        matches = self.detector.detect(text, "text")
        replacements = self.placeholder_mapper.build_replacements(matches)
        anonymized_text = self.placeholder_mapper.apply_to_text(text, replacements)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(anonymized_text, encoding="utf-8")

        report = build_report(input_path, output_path, self.config.mode.value, replacements, warnings)
        if report_path is not None:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            write_report(report, report_path)

        return ProcessResult(output_path=output_path, report=report)
