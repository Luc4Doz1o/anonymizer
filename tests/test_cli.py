import shutil
import uuid
from pathlib import Path

from docx import Document
import pytest

from anonymizer.cli import main


def test_cli_processes_docx_and_writes_report() -> None:
    root = Path("test_artifacts")
    root.mkdir(exist_ok=True)
    base = root / f"anonymizer-cli-{uuid.uuid4().hex}"
    base.mkdir()
    try:
        input_path = base / "input.docx"
        output_path = base / "output.docx"
        report_path = base / "report.json"

        doc = Document()
        doc.add_paragraph("Email: mario.rossi@example.com")
        doc.save(input_path)

        exit_code = main(
            [
                str(input_path),
                "--output",
                str(output_path),
                "--report",
                str(report_path),
                "--mode",
                "pseudonymize",
            ]
        )

        assert exit_code == 0
        assert output_path.exists()
        assert report_path.exists()
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_cli_processes_txt_and_writes_report() -> None:
    root = Path("test_artifacts")
    root.mkdir(exist_ok=True)
    base = root / f"anonymizer-cli-{uuid.uuid4().hex}"
    base.mkdir()
    try:
        input_path = base / "input.txt"
        output_path = base / "output.txt"
        report_path = base / "report.json"

        input_path.write_text("Email: mario.rossi@example.com", encoding="utf-8")

        exit_code = main(
            [
                str(input_path),
                "--output",
                str(output_path),
                "--report",
                str(report_path),
                "--mode",
                "pseudonymize",
            ]
        )

        assert exit_code == 0
        assert "[EMAIL_1]" in output_path.read_text(encoding="utf-8")
        assert report_path.exists()
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_cli_rejects_pdf_conversion_for_non_docx() -> None:
    root = Path("test_artifacts")
    root.mkdir(exist_ok=True)
    base = root / f"anonymizer-cli-{uuid.uuid4().hex}"
    base.mkdir()
    try:
        input_path = base / "input.txt"
        output_path = base / "output.txt"
        input_path.write_text("ciao", encoding="utf-8")

        with pytest.raises(SystemExit):
            main([str(input_path), "--output", str(output_path), "--to-pdf"])
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_cli_processes_xlsx_and_writes_report() -> None:
    from openpyxl import Workbook, load_workbook

    root = Path("test_artifacts")
    root.mkdir(exist_ok=True)
    base = root / f"anonymizer-cli-{uuid.uuid4().hex}"
    base.mkdir()
    try:
        input_path = base / "input.xlsx"
        output_path = base / "output.xlsx"
        report_path = base / "report.json"

        workbook = Workbook()
        sheet = workbook.active
        sheet["A1"] = "Mario Rossi"
        workbook.save(input_path)

        exit_code = main(
            [
                str(input_path),
                "--output",
                str(output_path),
                "--report",
                str(report_path),
                "--mode",
                "pseudonymize",
            ]
        )

        assert exit_code == 0
        assert load_workbook(output_path).active["A1"].value == "[PERSONA_1]"
        assert report_path.exists()
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_cli_processes_pptx_and_writes_report() -> None:
    from pptx import Presentation

    root = Path("test_artifacts")
    root.mkdir(exist_ok=True)
    base = root / f"anonymizer-cli-{uuid.uuid4().hex}"
    base.mkdir()
    try:
        input_path = base / "input.pptx"
        output_path = base / "output.pptx"
        report_path = base / "report.json"

        presentation = Presentation()
        slide = presentation.slides.add_slide(presentation.slide_layouts[5])
        text_box = slide.shapes.add_textbox(left=0, top=0, width=3_000_000, height=800_000)
        text_box.text_frame.paragraphs[0].text = "Mario Rossi"
        presentation.save(input_path)

        exit_code = main(
            [
                str(input_path),
                "--output",
                str(output_path),
                "--report",
                str(report_path),
                "--mode",
                "pseudonymize",
            ]
        )

        assert exit_code == 0
        out_presentation = Presentation(str(output_path))
        texts = [
            paragraph.text
            for shape in out_presentation.slides[0].shapes
            if getattr(shape, "has_text_frame", False)
            for paragraph in shape.text_frame.paragraphs
            if paragraph.text.strip()
        ]
        assert "[PERSONA_1]" in texts
        assert report_path.exists()
    finally:
        shutil.rmtree(base, ignore_errors=True)
