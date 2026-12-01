from __future__ import annotations

from pathlib import Path

from anonymizer.config import AppConfig
from anonymizer.csv_processor import CsvAnonymizer
from anonymizer.docx_processor import DocxAnonymizer
from anonymizer.pptx_processor import PptxAnonymizer
from anonymizer.text_processor import TextAnonymizer
from anonymizer.xlsx_processor import XlsxAnonymizer

SUPPORTED_SUFFIXES = (".docx", ".txt", ".csv", ".xlsx", ".pptx")


def is_supported_suffix(path: Path) -> bool:
    return path.suffix.lower() in SUPPORTED_SUFFIXES


def expected_output_suffix(input_path: Path) -> str:
    return input_path.suffix.lower()


def build_processor(config: AppConfig):
    suffix = (config.input_path or Path("")).suffix.lower()
    if suffix == ".docx":
        return DocxAnonymizer(config)
    if suffix == ".txt":
        return TextAnonymizer(config)
    if suffix == ".csv":
        return CsvAnonymizer(config)
    if suffix == ".xlsx":
        return XlsxAnonymizer(config)
    if suffix == ".pptx":
        return PptxAnonymizer(config)
    raise ValueError(f"Unsupported input format: {suffix or '<none>'}")
