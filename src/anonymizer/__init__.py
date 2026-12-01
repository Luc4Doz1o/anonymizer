"""Document anonymization toolkit focused on Italian documents."""

from anonymizer.config import AnonymizationMode, AppConfig
from anonymizer.csv_processor import CsvAnonymizer
from anonymizer.docx_processor import DocxAnonymizer
from anonymizer.pptx_processor import PptxAnonymizer
from anonymizer.text_processor import TextAnonymizer
from anonymizer.xlsx_processor import XlsxAnonymizer

__all__ = [
    "AnonymizationMode",
    "AppConfig",
    "CsvAnonymizer",
    "DocxAnonymizer",
    "PptxAnonymizer",
    "TextAnonymizer",
    "XlsxAnonymizer",
]
