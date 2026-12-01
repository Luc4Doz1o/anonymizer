import io

import pytest
from docx import Document
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches

from anonymizer.config import DetectionConfig
from anonymizer.file_scanner import OLE_MAGIC, UnreadableFileError, extract_texts, scan_bytes
from anonymizer.detection import HybridDetector
from anonymizer.text_service import TextAnonymizerService

CF = "RSSMRA80A01H501U"
IBAN = "IT60X0542811101000000123456"
SECRET = f"Sono Mario Rossi, CF {CF}, IBAN {IBAN}, soffro di diabete."
CLEAN = "Domani ho una riunione alle 10 per il progetto di migrazione."


@pytest.fixture(scope="module")
def detector():
    return HybridDetector(DetectionConfig(prefer_spacy_person_recognizer=False))


def _docx(*paragraphs, header=None, table=None) -> bytes:
    doc = Document()
    for text in paragraphs:
        doc.add_paragraph(text)
    if header:
        doc.sections[0].header.paragraphs[0].text = header
    if table:
        t = doc.add_table(rows=1, cols=2)
        t.rows[0].cells[0].text, t.rows[0].cells[1].text = table
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _pptx(slide_text, notes=None) -> bytes:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    box.text_frame.text = slide_text
    if notes:
        slide.notes_slide.notes_text_frame.text = notes
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _xlsx(cells, sheet_name="Foglio1", comment=None) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name
    for i, value in enumerate(cells, start=1):
        ws.cell(row=1, column=i, value=value)
    if comment:
        from openpyxl.comments import Comment

        ws["A1"].comment = Comment(comment, "autore")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _types(result):
    return set(result["counts_by_entity"])


def test_docx_body_header_and_table(detector):
    assert not scan_bytes(detector, "a.docx", _docx(CLEAN))["sensitive"]
    assert "CF" in _types(scan_bytes(detector, "a.docx", _docx(CLEAN, f"CF {CF}")))
    assert "IBAN" in _types(scan_bytes(detector, "a.docx", _docx(CLEAN, header=f"IBAN {IBAN}")))
    assert "CF" in _types(scan_bytes(detector, "a.docx", _docx(CLEAN, table=("Codice fiscale", CF))))


def test_pptx_slide_and_notes(detector):
    assert not scan_bytes(detector, "a.pptx", _pptx(CLEAN))["sensitive"]
    assert "CF" in _types(scan_bytes(detector, "a.pptx", _pptx(f"CF {CF}")))
    assert "IBAN" in _types(scan_bytes(detector, "a.pptx", _pptx(CLEAN, notes=f"IBAN {IBAN}")))


def test_xlsx_cells_numbers_and_comments(detector):
    assert not scan_bytes(detector, "a.xlsx", _xlsx([CLEAN, "ok"]))["sensitive"]
    assert "CF" in _types(scan_bytes(detector, "a.xlsx", _xlsx(["Codice fiscale", CF])))
    assert "IBAN" in _types(scan_bytes(detector, "a.xlsx", _xlsx([CLEAN], comment=f"IBAN {IBAN}")))


@pytest.mark.parametrize("name", ["a.txt", "a.md", "a.csv", "a.tsv"])
def test_plain_text_formats(detector, name):
    secret = f"nome;codice\nMario;{CF}\n".encode()
    assert "CF" in _types(scan_bytes(detector, name, secret))
    assert not scan_bytes(detector, name, CLEAN.encode())["sensitive"]


def test_plain_text_legacy_encoding(detector):
    data = f"IBAN {IBAN} — città".encode("cp1252")
    assert "IBAN" in _types(scan_bytes(detector, "a.txt", data))


@pytest.mark.parametrize("name", ["a.doc", "a.ppt", "a.xls"])
@pytest.mark.parametrize("encoding", ["utf-16-le", "cp1252"])
def test_legacy_binary_formats(detector, name, encoding):
    blob = OLE_MAGIC + b"\x00" * 600 + f"  Codice fiscale {CF} IBAN {IBAN}  ".encode(encoding) + b"\x00" * 600
    assert {"CF", "IBAN"} <= _types(scan_bytes(detector, name, blob))
    clean = OLE_MAGIC + b"\x00" * 600 + CLEAN.encode(encoding) + b"\x00" * 600
    assert not scan_bytes(detector, name, clean)["sensitive"]


def test_result_never_contains_the_values(detector):
    result = scan_bytes(detector, "a.txt", SECRET.encode())
    blob = str(result)
    assert CF not in blob and IBAN not in blob and "Rossi" not in blob
    assert result["sensitive"] and result["total"] >= 2


def test_unreadable_files():
    with pytest.raises(UnreadableFileError):
        extract_texts("x.docx", b"not a zip")
    with pytest.raises(UnreadableFileError):
        extract_texts("x.docx", OLE_MAGIC + b"\x00" * 100)  # encrypted OOXML is an OLE container
    with pytest.raises(UnreadableFileError):
        extract_texts("x.exe", b"MZ")
    with pytest.raises(UnreadableFileError):
        extract_texts("x.txt", b"a" * (26 * 1024 * 1024))


def test_service_scan_file_statuses():
    service = TextAnonymizerService(DetectionConfig(prefer_spacy_person_recognizer=False))
    hit = service.scan_file("a.docx", _docx(f"CF {CF}"))
    assert hit["status"] == "ok" and hit["sensitive"] and "CF" in hit["counts_by_entity"]
    assert service.scan_file("a.docx", b"garbage")["status"] == "unreadable"
