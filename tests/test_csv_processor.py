import shutil
import uuid
from pathlib import Path

from anonymizer.config import AnonymizationMode, AppConfig
from anonymizer.csv_processor import CsvAnonymizer


def test_csv_processor_anonymizes_cells_preserving_delimiter() -> None:
    root = Path("test_artifacts")
    root.mkdir(exist_ok=True)
    base = root / f"anonymizer-csv-{uuid.uuid4().hex}"
    base.mkdir()
    try:
        source = base / "input.csv"
        output = base / "output.csv"
        source.write_text(
            "nome;email\nMario Rossi;mario.rossi@example.com\nMario Rossi;contatto@example.com\n",
            encoding="utf-8",
        )

        processor = CsvAnonymizer(AppConfig(mode=AnonymizationMode.PSEUDONYMIZE))
        result = processor.process(source, output)

        assert output.read_text(encoding="utf-8").splitlines() == [
            "nome;email",
            "[PERSONA_1];[EMAIL_1]",
            "[PERSONA_1];[EMAIL_2]",
        ]
        assert result.report.counts_by_entity["PERSONA"] == 2
        assert result.report.counts_by_entity["EMAIL"] == 2
    finally:
        shutil.rmtree(base, ignore_errors=True)
