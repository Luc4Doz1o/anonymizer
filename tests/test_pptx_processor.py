import shutil
import uuid
from pathlib import Path

from pptx import Presentation

from anonymizer.config import AnonymizationMode, AppConfig
from anonymizer.pptx_processor import PptxAnonymizer


def test_pptx_processor_anonymizes_textbox_and_table_cells() -> None:
    root = Path("test_artifacts")
    root.mkdir(exist_ok=True)
    base = root / f"anonymizer-pptx-{uuid.uuid4().hex}"
    base.mkdir()
    try:
        source = base / "input.pptx"
        output = base / "output.pptx"
        report = base / "report.json"

        presentation = Presentation()
        slide = presentation.slides.add_slide(presentation.slide_layouts[5])

        text_box = slide.shapes.add_textbox(left=0, top=0, width=3_000_000, height=800_000)
        paragraph = text_box.text_frame.paragraphs[0]
        paragraph.text = "Mario Rossi"

        table_shape = slide.shapes.add_table(1, 1, left=0, top=1_000_000, width=3_000_000, height=800_000)
        table_shape.table.cell(0, 0).text = "mario.rossi@example.com"
        presentation.save(source)

        processor = PptxAnonymizer(AppConfig(mode=AnonymizationMode.PSEUDONYMIZE))
        result = processor.process(source, output, report_path=report)

        out_presentation = Presentation(str(output))
        out_slide = out_presentation.slides[0]
        textbox_paragraphs = [
            paragraph.text
            for shape in out_slide.shapes
            if getattr(shape, "has_text_frame", False)
            for paragraph in shape.text_frame.paragraphs
            if paragraph.text.strip()
        ]

        assert "[PERSONA_1]" in textbox_paragraphs
        assert out_slide.shapes[2].table.cell(0, 0).text == "[EMAIL_1]"
        assert result.report.counts_by_entity["PERSONA"] == 1
        assert result.report.counts_by_entity["EMAIL"] == 1
        assert report.exists()
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_pptx_processor_preserves_hidden_prefix_and_replaces_full_name() -> None:
    root = Path("test_artifacts")
    root.mkdir(exist_ok=True)
    base = root / f"anonymizer-pptx-{uuid.uuid4().hex}"
    base.mkdir()
    try:
        source = base / "input.pptx"
        output = base / "output.pptx"

        presentation = Presentation()
        slide = presentation.slides.add_slide(presentation.slide_layouts[5])
        text_box = slide.shapes.add_textbox(left=0, top=0, width=3_000_000, height=800_000)
        paragraph = text_box.text_frame.paragraphs[0]
        paragraph.text = "\vLuca Dozio (ad interim)"
        presentation.save(source)

        processor = PptxAnonymizer(AppConfig(mode=AnonymizationMode.PSEUDONYMIZE))
        processor.process(source, output)

        out_presentation = Presentation(str(output))
        out_text = out_presentation.slides[0].shapes[1].text_frame.paragraphs[0].text
        assert out_text == "\v[PERSONA_1] (ad interim)"
    finally:
        shutil.rmtree(base, ignore_errors=True)
