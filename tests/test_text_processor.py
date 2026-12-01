import shutil
import uuid
from pathlib import Path

from anonymizer.config import AnonymizationMode, AppConfig
from anonymizer.text_processor import TextAnonymizer


def test_text_processor_anonymizes_plain_text() -> None:
    root = Path("test_artifacts")
    root.mkdir(exist_ok=True)
    base = root / f"anonymizer-text-{uuid.uuid4().hex}"
    base.mkdir()
    try:
        source = base / "input.txt"
        output = base / "output.txt"
        report = base / "report.json"
        source.write_text("Contatto mario.rossi@example.com per Mario Rossi", encoding="utf-8")

        processor = TextAnonymizer(AppConfig(mode=AnonymizationMode.PSEUDONYMIZE))
        result = processor.process(source, output, report_path=report)

        assert output.read_text(encoding="utf-8") == "Contatto [EMAIL_1] per [PERSONA_1]"
        assert result.report.counts_by_entity["EMAIL"] == 1
        assert report.exists()
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_text_processor_anonymizes_financial_entities() -> None:
    root = Path("test_artifacts")
    root.mkdir(exist_ok=True)
    base = root / f"anonymizer-text-{uuid.uuid4().hex}"
    base.mkdir()
    try:
        source = base / "input.txt"
        output = base / "output.txt"
        report = base / "report.json"
        source.write_text(
            (
                "Carta 4111 1111 1111 1111, scadenza 05/27, CVV 123, "
                "IBAN DE89370400440532013000, "
                "Riferimento pagamento REF-2026-0001"
            ),
            encoding="utf-8",
        )

        processor = TextAnonymizer(AppConfig(mode=AnonymizationMode.ANONYMIZE))
        result = processor.process(source, output, report_path=report)

        anonymized = output.read_text(encoding="utf-8")
        assert "[CARTA]" in anonymized
        assert "[SCADENZA_CARTA]" in anonymized
        assert "[CVV]" in anonymized
        assert "[IBAN]" in anonymized
        assert "[PAGAMENTO_REF]" in anonymized
        assert result.report.counts_by_entity["CARTA"] == 1
        assert result.report.counts_by_entity["IBAN"] == 1
    finally:
        shutil.rmtree(base, ignore_errors=True)
