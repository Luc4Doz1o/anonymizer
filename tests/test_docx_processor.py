import shutil
import uuid
from pathlib import Path

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from anonymizer.config import AnonymizationMode, AppConfig
from anonymizer.docx_processor import DocxAnonymizer


def _add_hyperlink(paragraph, text: str, url: str) -> None:
    part = paragraph.part
    relation_id = part.relate_to(url, RT.HYPERLINK, is_external=True)

    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), relation_id)

    run = OxmlElement("w:r")
    text_element = OxmlElement("w:t")
    text_element.text = text
    run.append(text_element)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def test_docx_processor_anonymizes_body_table_and_header() -> None:
    root = Path("test_artifacts")
    root.mkdir(exist_ok=True)
    base = root / f"anonymizer-docx-{uuid.uuid4().hex}"
    base.mkdir()
    try:
        source = base / "input.docx"
        output = base / "output.docx"
        report = base / "report.json"

        doc = Document()
        doc.sections[0].header.paragraphs[0].text = "Contatto: mario.rossi@example.com"
        paragraph = doc.add_paragraph()
        paragraph.add_run("Codice fiscale ")
        paragraph.add_run("RSSMRA80A01H501U")
        table = doc.add_table(rows=1, cols=1)
        table.rows[0].cells[0].text = "IBAN IT60X0542811101000000123456"
        doc.save(source)

        processor = DocxAnonymizer(AppConfig(mode=AnonymizationMode.PSEUDONYMIZE))
        result = processor.process(source, output, report_path=report)

        out_doc = Document(output)
        assert "[EMAIL_1]" in out_doc.sections[0].header.paragraphs[0].text
        assert "[CF_1]" in out_doc.paragraphs[0].text
        assert "[IBAN_1]" in out_doc.tables[0].rows[0].cells[0].text
        assert result.report.counts_by_entity["EMAIL"] == 1
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_docx_processor_rewrites_hyperlink_paragraph_without_duplicate_text() -> None:
    root = Path("test_artifacts")
    root.mkdir(exist_ok=True)
    base = root / f"anonymizer-docx-link-{uuid.uuid4().hex}"
    base.mkdir()
    try:
        source = base / "input.docx"
        output = base / "output.docx"

        doc = Document()
        paragraph = doc.add_paragraph()
        paragraph.add_run("E-mail : ")
        _add_hyperlink(paragraph, "luca.dozio@gmail.com", "mailto:luca.dozio@gmail.com")
        doc.save(source)

        processor = DocxAnonymizer(AppConfig(mode=AnonymizationMode.PSEUDONYMIZE))
        processor.process(source, output)

        out_doc = Document(output)
        assert out_doc.paragraphs[0].text == "E-mail : [EMAIL_1]"
    finally:
        shutil.rmtree(base, ignore_errors=True)
