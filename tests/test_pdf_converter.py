import shutil
import uuid
from pathlib import Path

from anonymizer.pdf_converter import PdfConverter


def test_pdf_converter_uses_docx2pdf_backend(monkeypatch) -> None:
    root = Path("test_artifacts")
    root.mkdir(exist_ok=True)
    base = root / f"anonymizer-pdf-{uuid.uuid4().hex}"
    base.mkdir()
    input_docx = base / "input.docx"
    output_dir = base / "pdf"
    input_docx.write_text("stub", encoding="utf-8")

    called: dict[str, str] = {}

    def fake_convert(src: str, dst: str) -> None:
        called["src"] = src
        called["dst"] = dst
        Path(dst).write_text("pdf", encoding="utf-8")

    monkeypatch.setattr("anonymizer.pdf_converter.DOCX2PDF_AVAILABLE", True)
    monkeypatch.setattr("anonymizer.pdf_converter.docx2pdf_convert", fake_convert)

    try:
        result = PdfConverter().convert(input_docx, output_dir)

        assert result.success is True
        assert Path(result.output_pdf).exists()
        assert called["src"] == str(input_docx)
        assert called["dst"] == str(output_dir / "input.pdf")
    finally:
        shutil.rmtree(base, ignore_errors=True)
