import shutil
import uuid
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment

from anonymizer.config import AnonymizationMode, AppConfig
from anonymizer.xlsx_processor import XlsxAnonymizer


def test_xlsx_processor_anonymizes_text_cells_and_comments() -> None:
    root = Path("test_artifacts")
    root.mkdir(exist_ok=True)
    base = root / f"anonymizer-xlsx-{uuid.uuid4().hex}"
    base.mkdir()
    try:
        source = base / "input.xlsx"
        output = base / "output.xlsx"
        report = base / "report.json"

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Rubrica"
        sheet["A1"] = "Mario Rossi"
        sheet["B1"] = "mario.rossi@example.com"
        sheet["C1"] = "=SUM(1,2)"
        sheet["A2"] = "Chiara Sibilia"
        sheet["A2"].comment = Comment("Email: chiara.sibilia@example.com", "tester")
        workbook.save(source)

        processor = XlsxAnonymizer(AppConfig(mode=AnonymizationMode.PSEUDONYMIZE))
        result = processor.process(source, output, report_path=report)

        out_book = load_workbook(output)
        out_sheet = out_book["Rubrica"]

        assert out_sheet["A1"].value == "[PERSONA_1]"
        assert out_sheet["B1"].value == "[EMAIL_1]"
        assert out_sheet["C1"].value == "=SUM(1,2)"
        assert out_sheet["A2"].value == "[PERSONA_2]"
        assert out_sheet["A2"].comment is not None
        assert out_sheet["A2"].comment.text == "Email: [EMAIL_2]"
        assert result.report.counts_by_entity["PERSONA"] == 2
        assert result.report.counts_by_entity["EMAIL"] == 2
        assert report.exists()
    finally:
        shutil.rmtree(base, ignore_errors=True)
